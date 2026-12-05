"""Хук Claude Code (PreToolUse, Bash|PowerShell): перед `git commit` запускає
`scripts/check_docs.py` і блокує коміт, якщо перевірка не пройшла.

Вхід — JSON хука на stdin. Вихід 0 пропускає команду, вихід 2 блокує її,
а stderr повертається моделі як причина. Лише стандартна бібліотека: хук
запускається будь-яким `python` з PATH, а саму перевірку виконує інтерпретатор
`.venv` основної теки (у worktree власного `.venv` немає).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

# `git [-C dir] [-c k=v] [--opt] commit` як окрема команда (не `git commit-tree`).
GIT_COMMIT = re.compile(
    r"(?:^|[;&|(\n]|\bthen\b|\bdo\b)\s*"
    r"git((?:\s+(?:-C|-c)\s+(?:\"[^\"]*\"|'[^']*'|\S+)|\s+--?[\w-]+(?:=\S+)?)*)"
    r"\s+commit(?![\w-])"
)
GIT_DIR_OPT = re.compile(r"-C\s+(\"[^\"]*\"|'[^']*'|\S+)")
CD_BEFORE = re.compile(
    r"(?:^|[;&|\n])\s*(?:cd|Set-Location|pushd)\s+(?:-Path\s+)?(\"[^\"]*\"|'[^']*'|[^\s;&|]+)"
)
TIMEOUT_S = 110
TAIL_LINES = 40


def unquote(value: str) -> str:
    try:
        parts = shlex.split(value, posix=True)
    except ValueError:
        return value.strip("\"'")
    return parts[0] if parts else value


def git(args: list[str], cwd: Path) -> str | None:
    try:
        done = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def commit_dirs(command: str, base: Path) -> list[Path]:
    """Теки, у яких команда робить `git commit` (з урахуванням `cd` і `-C`)."""
    dirs: list[Path] = []
    for match in GIT_COMMIT.finditer(command):
        where = base
        cds = list(CD_BEFORE.finditer(command, 0, match.start() + 1))
        if cds:
            where = (base / unquote(cds[-1].group(1))).resolve()
        opt = GIT_DIR_OPT.search(match.group(1) or "")
        if opt:
            where = (where / unquote(opt.group(1))).resolve()
        dirs.append(where)
    return dirs


def python_for(top: Path) -> str:
    common = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], top)
    candidates = [top / ".venv" / "Scripts" / "python.exe", top / ".venv" / "bin" / "python"]
    if common:
        main = Path(common).parent
        candidates += [main / ".venv" / "Scripts" / "python.exe", main / ".venv" / "bin" / "python"]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def main() -> int:
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    except json.JSONDecodeError:
        return 0
    command = (payload.get("tool_input") or {}).get("command")
    if not isinstance(command, str) or "commit" not in command:
        return 0
    base = Path(payload.get("cwd") or os.getcwd())
    checked: set[Path] = set()
    for where in commit_dirs(command, base):
        top_text = git(["rev-parse", "--show-toplevel"], where) if where.is_dir() else None
        if not top_text:
            continue
        top = Path(top_text).resolve()
        script = top / "scripts" / "check_docs.py"
        if top in checked or not script.is_file():
            continue
        checked.add(top)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        try:
            done = subprocess.run(
                [python_for(top), str(script)], cwd=top, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=TIMEOUT_S, env=env,
            )
        except subprocess.TimeoutExpired:
            print(f"check_docs.py не завершився за {TIMEOUT_S} с у {top}; коміт заблоковано.", file=sys.stderr)
            return 2
        if done.returncode != 0:
            tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-TAIL_LINES:])
            print(
                f"Коміт заблоковано хуком: `python scripts/check_docs.py` у {top} "
                f"завершився з кодом {done.returncode}. Виправте документацію й повторіть коміт.\n{tail}",
                file=sys.stderr,
            )
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
