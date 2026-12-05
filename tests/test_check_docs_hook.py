"""Хук Claude Code `.claude/hooks/check_docs_before_commit.py`: розпізнавання
`git commit` у команді та зв’язок у `.claude/settings.json`."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "check_docs_before_commit.py"


def load_hook():
    spec = importlib.util.spec_from_file_location("check_docs_hook", HOOK)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m x",
        "git add -A && git commit -m x",
        'git -c core.hooksPath=/dev/null commit -F msg.txt',
        "git --no-pager commit --amend --no-edit",
        "if true; then git commit -m x; fi",
    ],
)
def test_detects_commit(tmp_path: Path, command: str) -> None:
    assert load_hook().commit_dirs(command, tmp_path) == [tmp_path]


@pytest.mark.parametrize(
    "command",
    ["git status", "git commit-tree abc", "git log --grep commit", "echo commit", "gitcommit"],
)
def test_ignores_other_commands(tmp_path: Path, command: str) -> None:
    assert load_hook().commit_dirs(command, tmp_path) == []


def test_resolves_cd_and_dash_c(tmp_path: Path) -> None:
    hook = load_hook()
    (tmp_path / "a" / "b").mkdir(parents=True)
    assert hook.commit_dirs('cd "a" && git commit -m x', tmp_path) == [(tmp_path / "a").resolve()]
    assert hook.commit_dirs("git -C a/b commit -m x", tmp_path) == [(tmp_path / "a" / "b").resolve()]


def test_non_commit_payload_passes(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import io
    import sys

    stdin = io.TextIOWrapper(io.BytesIO(json.dumps({"tool_input": {"command": "ls"}}).encode()))
    monkeypatch.setattr(sys, "stdin", stdin)
    assert load_hook().main() == 0


def test_settings_wire_hook() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    entries = settings["hooks"]["PreToolUse"]
    commands = [h["command"] for e in entries if e["matcher"] == "Bash|PowerShell" for h in e["hooks"]]
    assert any("check_docs_before_commit.py" in c for c in commands)
