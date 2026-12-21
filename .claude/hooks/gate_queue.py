"""Хук Claude Code (PreToolUse, Bash|PowerShell): один повний прогін тестів на машину.

Команда з повним прогоном (гейт, `verify.py`, увесь pytest чи Playwright) чекає тут,
доки закінчиться інший повний прогін і підійде її черга (DEV-GATE-QUEUE). Решта команд
проходить одразу. Вихід 0 пропускає команду, вихід 2 блокує її, а stderr повертається
моделі. Збій самого хука команди не блокує. Лише стандартна бібліотека.
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator

SUPPORTED = os.name == "nt"
POLL_S = 10
QUIET_S = 30  # без повного прогону після останнього баченого: довше за проміжок між проходами гейта
GRANT_S = 60  # від дозволу хука до появи процесу прогону
LIMIT_S = 2700  # менше за timeout хука в settings.json: прострочений хук команди не блокує
LISTING_TIMEOUT_S = 30
LISTING_TRIES = 3
LOCK_TIMEOUT_S = 10

# --- Що є повним прогоном -------------------------------------------------------------------

HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?^[ \t]*\2[ \t]*$", re.S | re.M)
PS_HERE_STRING = re.compile(r"@(['\"])[ \t]*\r?\n.*?\r?\n\1@", re.S)
ASSIGNMENT = re.compile(r"^\w+\+?=")
SKIPPED_WORDS = {"do", "then", "else", "elif", "if", "while", "until", "{", "!", "time", "nohup", "env",
                 "exec", "command", "winpty"}
PYTHON = re.compile(r"^(python[\d.]*w?|pyw?|\$.+)$")
PYTHON_VALUE_OPTIONS = {"-X", "-W"}
PYTEST_VALUE_OPTIONS = {
    "--anyio-mode", "--assert", "--basetemp", "--capture", "--code-highlight", "--color", "--confcutdir",
    "--config-file", "--cov", "--cov-report", "--deselect", "--dist", "--doctest-glob", "--doctest-report",
    "--durations", "--durations-min", "--ignore", "--ignore-glob", "--import-mode", "--junit-prefix",
    "--junit-xml", "--junitprefix", "--junitxml", "--last-failed-no-failures", "--lfnf", "--log-auto-indent",
    "--log-cli-date-format", "--log-cli-format", "--log-cli-level", "--log-date-format", "--log-disable",
    "--log-file", "--log-file-date-format", "--log-file-format", "--log-file-level", "--log-file-mode",
    "--log-format", "--log-level", "--max-warnings", "--max-worker-restart", "--maxfail", "--maxprocesses",
    "--maxschedchunk", "--numprocesses", "--override-ini", "--pastebin", "--pdbcls", "--px",
    "--pythonwarnings", "--ramp", "--report-chars", "--rootdir", "--rsyncdir", "--rsyncignore",
    "--show-capture", "--tb", "--testrunuid", "--timeout", "--tx", "--verbosity", "-W", "-c", "-m", "-n",
    "-o", "-p", "-r",
}
PYTEST_PARTIAL = {"--lf", "--last-failed", "--co", "--collect-only", "--version", "-V", "-h", "--help",
                  "--fixtures", "--markers"}
PLAYWRIGHT_VALUE_OPTIONS = {
    "-c", "--config", "-G", "--grep-invert", "--global-timeout", "-j", "--workers", "--max-failures", "--name",
    "--output", "--project", "--repeat-each", "--reporter", "--retries", "--shard", "--timeout", "--trace",
    "--tsconfig",
}
PLAYWRIGHT_PARTIAL = {"-g", "--grep", "--list", "--last-failed", "--only-changed", "--ui", "--debug", "-h", "--help"}


def base_name(token: str) -> str:
    name = re.split(r"[\\/]", token)[-1].lower()
    return re.sub(r"\.(exe|cmd|bat|ps1)$", "", name)


def split_command(command: str) -> list[list[str]]:
    """Прості команди рядка оболонки (слова без лапок і перенаправлень). ValueError — незакриті лапки."""
    text = HEREDOC.sub(r" \3\n", command.replace("\r\n", "\n"))
    text = PS_HERE_STRING.sub(" HERE_STRING ", text)
    text = re.sub(r"[\\`]\n", " ", text)
    parts: list[list[str]] = [[]]
    word: list[str] | None = None
    skip_next = False  # наступне слово — ціль перенаправлення
    i = 0

    def end_word() -> None:
        nonlocal word, skip_next
        if word is not None:
            if skip_next:
                skip_next = False
            else:
                parts[-1].append("".join(word))
        word = None

    while i < len(text):
        char = text[i]
        if char in "'\"":
            word = word if word is not None else []
            i += 1
            while i < len(text) and text[i] != char:
                if char == '"' and text[i] == "\\" and text[i + 1:i + 2] == '"':
                    i += 1
                word.append(text[i])
                i += 1
            if i >= len(text):
                raise ValueError("незакриті лапки")
        elif char == "\\" and text[i + 1:i + 2] in (" ", "'", '"'):
            word = word if word is not None else []
            i += 1
            word.append(text[i])
        elif char in "<>" or (char in "&*" and text[i + 1:i + 2] == ">" and word is None):
            if word is not None and "".join(word).isdigit():
                word = None
            end_word()
            while text[i + 1:i + 2] in ("<", ">", "&"):
                i += 1
            skip_next = True
        elif char in ";|&\n()":
            end_word()
            skip_next = False
            parts.append([])
        elif char.isspace():
            end_word()
        elif char == "#" and word is None:
            while i + 1 < len(text) and text[i + 1] != "\n":
                i += 1
        else:
            word = word if word is not None else []
            word.append(char)
        i += 1
    end_word()
    return [part for part in parts if part]


def split_windows(line: str) -> list[str]:
    """Командний рядок процесу Windows на аргументи (правила CommandLineToArgvW)."""
    argv: list[str] = []
    word: list[str] | None = None
    quoted = False
    i = 0
    while i < len(line):
        char = line[i]
        if char == "\\":
            count = len(line) - i - len(line[i:].lstrip("\\"))
            i += count
            word = word if word is not None else []
            if line[i:i + 1] == '"':
                word.append("\\" * (count // 2))
                if count % 2:
                    word.append('"')
                    i += 1
            else:
                word.append("\\" * count)
            continue
        if char == '"':
            word = word if word is not None else []
            quoted = not quoted
        elif char in " \t" and not quoted:
            if word is not None:
                argv.append("".join(word))
            word = None
        else:
            word = word if word is not None else []
            word.append(char)
        i += 1
    if word is not None:
        argv.append("".join(word))
    return argv


def without_prefix(argv: list[str]) -> list[str]:
    """Прибирає з початку присвоєння, слова керування й обгортки (`do`, `env`, `timeout 900`)."""
    rest = list(argv)
    while rest:
        if ASSIGNMENT.match(rest[0]) or rest[0] in SKIPPED_WORDS:
            rest.pop(0)
        elif rest[0] == "timeout":
            rest.pop(0)
            while rest and rest[0].startswith("-"):
                option = rest.pop(0)
                if option in ("-k", "-s") and rest:
                    rest.pop(0)
            rest = rest[1:]
        else:
            break
    return rest


def positionals(args: list[str], value_options: set[str]) -> list[str]:
    found: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg.startswith("-") and arg != "-":
            skip = arg in value_options
        else:
            found.append(arg)
    return found


def has_option(args: list[str], options: set[str]) -> bool:
    return any(arg.split("=", 1)[0] in options for arg in args)


def pytest_is_full(args: list[str]) -> bool:
    if has_option(args, PYTEST_PARTIAL) or any(re.match(r"-k", arg) for arg in args):
        return False
    paths = [posixpath.normpath(path.replace("\\", "/")) for path in positionals(args, PYTEST_VALUE_OPTIONS)]
    return all(path == "." or posixpath.basename(path) == "tests" for path in paths)


def playwright_is_full(args: list[str]) -> bool:
    if args[:1] != ["test"] or has_option(args, PLAYWRIGHT_PARTIAL):
        return False
    return not positionals(args[1:], PLAYWRIGHT_VALUE_OPTIONS)


def is_full_run(argv: list[str]) -> bool:
    argv = without_prefix(argv)
    if not argv:
        return False
    head, args = base_name(argv[0]), argv[1:]
    if head in ("pytest", "py.test"):
        return pytest_is_full(args)
    if head == "playwright":
        return playwright_is_full(args)
    if head in ("npx", "bunx", "pnpm", "yarn", "npm"):
        rest = [arg for arg in args if arg != "exec" and not arg.startswith("-")][:1]
        return rest == ["playwright"] and playwright_is_full(args[args.index("playwright") + 1:])
    if head == "node":
        return bool(args) and base_name(args[0]) == "cli.js" and "playwright" in args[0] and playwright_is_full(args[1:])
    if PYTHON.match(head):
        while args and args[0].startswith("-") and args[0] not in ("-m", "-c", "-"):
            args = args[2:] if args[0] in PYTHON_VALUE_OPTIONS else args[1:]
        if args[:2] == ["-m", "pytest"]:
            return pytest_is_full(args[2:])
        # verify.py передає свої аргументи в pytest, тож `verify.py -q` — теж увесь набір.
        return bool(args) and base_name(args[0]) == "verify.py" and pytest_is_full([arg for arg in args[1:] if arg != "--"])
    return False


def command_has_full_run(command: str) -> bool:
    try:
        return any(is_full_run(part) for part in split_command(command))
    except ValueError:
        return False


# --- Живі процеси ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Process:
    pid: int
    created: float  # секунди epoch
    command: str  # лише для можливих прогонів, інакше порожній
    ppid: int = 0
    name: str = ""


SHELLS = {"bash", "sh", "cmd", "powershell", "pwsh"}
LISTING_SCRIPT = r"""
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding $false
$rows=Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object { $_.CreationDate } | ForEach-Object {
  $line=''
  if ($_.Name -match '^(python[\d.]*w?|pyw?|pytest|node)\.exe$') { $line=[string]$_.CommandLine }
  ,@([int64]$_.ProcessId, $_.CreationDate.ToFileTimeUtc(), $line, [int64]$_.ParentProcessId, [string]$_.Name)
}
ConvertTo-Json -InputObject @($rows) -Compress -Depth 3
"""


def list_processes() -> list[Process] | None:
    """Усі процеси машини або None, якщо перелік не вдався."""
    encoded = base64.b64encode(LISTING_SCRIPT.encode("utf-16-le")).decode("ascii")
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            capture_output=True, timeout=LISTING_TIMEOUT_S, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if done.returncode != 0:
            return None
        rows = json.loads(done.stdout.decode("utf-8", errors="replace"))
        return [Process(int(pid), (int(ticks) - 116444736000000000) / 1e7, line or "", int(ppid), name or "")
                for pid, ticks, line, ppid, name in rows] or None
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
        return None


def session_process(processes: list[Process], pid: int) -> Process | None:
    """Процес сесії, що запустила хук: найближчий предок, який не є оболонкою. Оболонка може пережити сесію."""
    by_pid = {process.pid: process for process in processes}
    child = by_pid.get(pid)
    while child is not None:
        parent = by_pid.get(child.ppid)
        if parent is None or parent.created > child.created:  # PID батька вже чужий
            return None
        if base_name(parent.name) not in SHELLS:
            return parent
        child = parent
    return None


# --- Черга ----------------------------------------------------------------------------------

class QueueBroken(Exception):
    """Чергу не вдалося перевірити жодного разу: прогін іде без неї."""


@dataclass(frozen=True)
class Outcome:
    kind: str  # pass | timeout | orphan
    detail: str = ""


TICKET_FIELDS = {"id", "number", "session_id", "cwd", "pid", "issued", "granted_at"}


class Store:
    """`queue.json` під ексклюзивним блокуванням `queue.lock`; непридатний файл вважається порожнім."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.path = folder / "queue.json"

    def _read(self) -> dict:
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(state["last"], int) and all(TICKET_FIELDS <= set(item) for item in state["tickets"]):
                return state
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            pass
        return {"last": 0, "tickets": []}

    @contextlib.contextmanager
    def locked(self) -> Iterator[dict]:
        self.folder.mkdir(parents=True, exist_ok=True)
        with (self.folder / "queue.lock").open("a+b") as handle:
            self._lock(handle)
            try:
                state = self._read()
                yield state
                temporary = self.path.with_suffix(f".{os.getpid()}.tmp")
                temporary.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
                os.replace(temporary, self.path)
            finally:
                self._unlock(handle)

    @staticmethod
    def _lock(handle) -> None:
        deadline = time.monotonic() + LOCK_TIMEOUT_S
        while True:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)

    @staticmethod
    def _unlock(handle) -> None:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_UN)

    def remove(self, ticket_id: str) -> None:
        with self.locked() as state:
            state["tickets"] = [item for item in state["tickets"] if item["id"] != ticket_id]


def describe(process: Process) -> str:
    started = datetime.fromtimestamp(process.created).strftime("%H:%M:%S")
    return f"PID {process.pid}, старт {started}: {process.command[:200]}"


def wait_turn(
    store: Store, *, session_id: str, cwd: str, pid: int,
    listing: Callable[[], list[Process] | None] = list_processes,
    wall: Callable[[], float] = time.time, mono: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Outcome:
    started = mono()
    own = dict(id=uuid.uuid4().hex, number=0, session_id=session_id, cwd=cwd, pid=pid, issued=wall(), granted_at=None)
    with store.locked() as state:
        own["number"] = max([state["last"], *(item["number"] for item in state["tickets"])]) + 1
        state["last"] = own["number"]
        state["tickets"].append(own)
    granted = False
    try:
        listed, failures = False, 0
        owner: Process | None = None
        last_run: float | None = None  # монотонний час останнього баченого прогону
        clean_since: float | None = None  # перший чистий перелік поспіль
        holder = ""
        while True:
            listing_wall = wall()
            processes = listing()
            now = mono()
            alive: dict[int, float] = {}
            quiet = False
            if processes is None:
                failures += 1
                clean_since = None
                if not listed and failures >= LISTING_TRIES:
                    raise QueueBroken(f"перелік процесів не вдався {LISTING_TRIES} рази поспіль")
            else:
                alive = {process.pid: process.created for process in processes}
                if not listed:
                    owner = session_process(processes, pid)
                listed = True
                if owner is not None and alive.get(owner.pid) != owner.created:
                    return Outcome("orphan")
                run = next((process for process in processes if is_full_run(split_windows(process.command))), None)
                if run is not None:
                    last_run, clean_since, holder = now, None, describe(run)
                elif last_run is not None:
                    quiet = now - last_run >= QUIET_S
                elif clean_since is None:
                    clean_since = now
                else:
                    quiet = now - clean_since >= POLL_S
            with store.locked() as state:
                kept = []
                for item in state["tickets"]:
                    if item["id"] == own["id"]:
                        continue
                    if item["granted_at"] is not None:
                        keep = item["granted_at"] + GRANT_S > listing_wall
                    else:
                        # Квиток, виданий після початку переліку, у ньому ще міг не бути; PID, створений пізніше за квиток, чужий.
                        keep = (processes is None or item["issued"] >= listing_wall
                                or alive.get(item["pid"], float("inf")) <= item["issued"])
                    if keep:
                        kept.append(item)
                state["tickets"] = [*kept, own]
                state["last"] = max(state["last"], own["number"])
                ahead = [item for item in kept if item["granted_at"] is not None or item["number"] < own["number"]]
                if quiet and not ahead:
                    own["granted_at"] = wall()
                    granted = True
                    return Outcome("pass")
                if quiet:
                    holder = f"квиток {ahead[0]['number']} (PID хука {ahead[0]['pid']}, {ahead[0]['cwd']})"
            if mono() - started >= LIMIT_S:
                return Outcome("timeout", holder or "перелік процесів не вдається")
            sleep(POLL_S)
    finally:
        if not granted:
            store.remove(own["id"])


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
        command = (payload.get("tool_input") or {}).get("command")
        if not SUPPORTED or not isinstance(command, str) or not command_has_full_run(command):
            return 0
        outcome = wait_turn(
            Store(Path(tempfile.gettempdir()) / "obscura-gate-queue"), session_id=str(payload.get("session_id") or ""),
            cwd=str(payload.get("cwd") or os.getcwd()), pid=os.getpid(),
        )
    except Exception as exc:  # вада хука не має зупиняти гейти
        message = f"Черга гейта не спрацювала: {exc}; прогін іде без черги."
        print(json.dumps({"systemMessage": message}, ensure_ascii=False))
        return 0
    if outcome.kind == "timeout":
        print(
            f"Черга гейта: за {LIMIT_S // 60} хвилин черга не дійшла, команду не запущено. Чергу тримає {outcome.detail}. "
            "Не запускай прогін в обхід і не зупиняй чужий процес: повідом власника.",
            file=sys.stderr,
        )
    return 0 if outcome.kind == "pass" else 2


if __name__ == "__main__":
    sys.exit(main())
