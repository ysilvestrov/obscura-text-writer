"""Хук Claude Code `.claude/hooks/gate_queue.py`: один повний прогін тестів на машину (DEV-GATE-QUEUE)."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "gate_queue.py"
GATE = json.loads((ROOT / "detent.json").read_text(encoding="utf-8"))["gate"]
HOOK_PID, SHELL_PID, CLAUDE_PID, OTHER_PID = 100, 60, 50, 200
T0 = 1_000_000.0


def load_hook():
    spec = importlib.util.spec_from_file_location("gate_queue_hook", HOOK)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


hook = load_hook()


def proc(pid: int, command: str = "", created: float = T0 - 100, ppid: int = 0, name: str = "python.exe"):
    return hook.Process(pid=pid, created=created, command=command, ppid=ppid, name=name)


HOOK_PROC, SHELL = proc(HOOK_PID, ppid=SHELL_PID), proc(SHELL_PID, ppid=CLAUDE_PID, name="bash.exe")
BASE = [HOOK_PROC, SHELL, proc(CLAUDE_PID, name="claude.exe")]
RUN = proc(900, r"C:\repo\.venv\Scripts\python.exe -m pytest -q -n auto -m " + '"not serial"')


class World:
    """Fake clock and process list: `listings` is a script, one entry per listing; the last one repeats."""

    def __init__(self, listings, listing_s: float = 0.0):
        self.now, self.listings, self.listing_s, self.sleeps = T0, listings, listing_s, []
        self.count = 0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def list(self):
        entry = self.listings[min(self.count, len(self.listings) - 1)]
        self.count += 1
        self.now += self.listing_s
        return entry


def wait(world: World, state_dir: Path, pid: int = HOOK_PID, session: str = "s1"):
    return hook.wait_turn(
        hook.Store(state_dir), session_id=session, cwd="C:/repo", pid=pid,
        listing=world.list, wall=world.clock, mono=world.clock, sleep=world.sleep,
    )


def tickets(state_dir: Path) -> list[dict]:
    return json.loads((state_dir / "queue.json").read_text(encoding="utf-8"))["tickets"]


def seed(state_dir: Path, *items: dict, last: int = 0) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "queue.json").write_text(json.dumps({"last": last, "tickets": list(items)}), encoding="utf-8")


def ticket(number: int, pid: int = OTHER_PID, issued: float = T0 - 5, granted_at: float | None = None) -> dict:
    return dict(id=f"t{number}", number=number, session_id="s1", cwd="C:/other", pid=pid, issued=issued,
                granted_at=granted_at)


@pytest.mark.parametrize("command", [
    GATE,
    "python scripts/verify.py",
    "python scripts/verify.py -- -q",
    'cd "C:/a b" && PYTHONUTF8=1 /c/repo/.venv/Scripts/python.exe scripts/verify.py > log.txt 2>&1; echo $?',
    'PY=/c/python; $PY -m pytest -q -n auto -m "not serial" 2>&1 | tail -3 && $PY -m pytest -q -m serial',
    "python -m pytest -q --basetemp=C:/tmp/x -p no:cacheprovider -x",
    "python -u -X utf8 -m pytest tests/",
    "pytest --ff -n 8",
    "python -m pytest --junit-xml results.xml --log-file pytest.log",
    "pytest .",
    "pytest --sw",
    "timeout 900 python -m pytest",
    "for i in 1 2; do python -m pytest -q; done",
    "npx playwright test",
    "cd frontend && npx --yes playwright test -c playwright.config.mjs --project=desktop --reporter line | tail -5",
    "node frontend/node_modules/@playwright/test/cli.js test -c tmp/repo.config.mjs --output=tmp/out",
    "./node_modules/.bin/playwright test --workers 2",
    r'& "C:\repo\.venv\Scripts\python.exe" scripts\verify.py',
    r"$env:PYTHONUTF8='1'; & $py scripts/verify.py *> out.log",
    "cat <<'EOF' > note.md\ntext\nEOF\npython scripts/verify.py",
])
def test_full_run_command_is_recognised(command: str) -> None:
    assert hook.command_has_full_run(command) is True


@pytest.mark.parametrize("command", [
    "",
    "git status",
    'grep -n "python scripts/verify.py" docs/STATUS.md',
    "sed -n 1,40p scripts/verify.py",
    "cat > body.md <<'EOF'\npython scripts/verify.py\npython -m pytest\nEOF",
    'git commit -m "run python -m pytest; python scripts/verify.py"',
    "git commit -m @'\npython scripts/verify.py\nit's fine\n'@",
    "echo ok # python scripts/verify.py",
    "python scripts/verify.py tests/web/test_runs.py",
    "python scripts/verify.py -k gate",
    "python -m pytest tests/web -q",
    "python -m pytest -q -n auto -m 'not serial' tests/generation tests/mcp",
    "python -m pytest tests/web/.",
    "pytest -k gate",
    "pytest -kgate",
    "pytest --lf",
    "pytest --co -q",
    "pytest --version",
    "npx playwright test welcome.spec.mjs",
    "npx playwright test --grep full",
    "npx playwright test -g full",
    "npx playwright test --ui",
    "npx playwright install",
    "python scripts/check_docs.py",
    "python -c 'import pytest'",
    "echo 'unclosed ; python -m pytest",
])
def test_other_command_is_not_a_full_run(command: str) -> None:
    assert hook.command_has_full_run(command) is False


@pytest.mark.parametrize(("line", "argv"), [
    (r'"C:\Program Files\nodejs\node.exe" cli.js test', [r"C:\Program Files\nodejs\node.exe", "cli.js", "test"]),
    (r'python.exe -m pytest -m "not serial"', ["python.exe", "-m", "pytest", "-m", "not serial"]),
    (r'a "C:\dir\\" b\"c ""', ["a", "C:\\dir\\", 'b"c', ""]),
    ("", []),
])
def test_windows_command_line_is_split(line: str, argv: list[str]) -> None:
    assert hook.split_windows(line) == argv


def test_worker_processes_are_not_full_runs() -> None:
    worker = r'python.exe -u -c "import sys;exec(eval(sys.stdin.readline()))"'
    node = r"node.exe C:\repo\node_modules\playwright\lib\worker\workerProcessEntry.js"
    assert [hook.is_full_run(hook.split_windows(line)) for line in (worker, node, RUN.command)] == [False, False, True]


def test_free_machine_passes_after_second_clean_listing(tmp_path: Path) -> None:
    world = World([BASE])
    assert wait(world, tmp_path).kind == "pass"
    assert (world.count, world.sleeps) == (2, [10])
    assert [t["granted_at"] for t in tickets(tmp_path)] == [T0 + 10]


def test_run_in_second_listing_holds_a_newcomer_from_the_gap(tmp_path: Path) -> None:
    world = World([BASE, [*BASE, RUN], BASE])
    assert wait(world, tmp_path).kind == "pass"
    assert world.sleeps == [10, 10, 10, 10]


def test_waits_for_other_run_across_the_gap_between_passes(tmp_path: Path) -> None:
    busy = [*BASE, RUN]
    world = World([busy, BASE, BASE, busy, BASE])
    assert wait(world, tmp_path).kind == "pass"
    assert world.now == T0 + 30 + 30


def test_smaller_number_goes_first(tmp_path: Path) -> None:
    seed(tmp_path, ticket(1), last=1)
    ahead = [*BASE, proc(OTHER_PID)]
    world = World([ahead, ahead, ahead, BASE])
    assert wait(world, tmp_path).kind == "pass"
    assert world.now == T0 + 30


def test_grant_of_the_same_session_holds_for_a_minute(tmp_path: Path) -> None:
    seed(tmp_path, ticket(1, granted_at=T0), last=1)
    world = World([BASE])
    assert wait(world, tmp_path, session="s1").kind == "pass"
    assert world.now == T0 + 60


def test_grant_that_expired_during_the_listing_still_holds(tmp_path: Path) -> None:
    seed(tmp_path, ticket(1, granted_at=T0 - 45), last=1)
    world = World([BASE], listing_s=6)
    assert wait(world, tmp_path).kind == "pass"
    # Listings start at 0, 16, 32 s; the grant expires at 15 s, inside none of the later ones.
    assert world.now == T0 + 22


def test_grant_is_compared_with_the_listing_start(tmp_path: Path) -> None:
    seed(tmp_path, ticket(1, granted_at=T0 - 42), last=1)
    world = World([BASE], listing_s=6)
    assert wait(world, tmp_path).kind == "pass"
    # The grant expires at 18 s: inside the second listing (16–22 s), so only the third one passes.
    assert world.now == T0 + 38


@pytest.mark.parametrize("others", [[], [proc(OTHER_PID, created=T0 - 1)]], ids=["dead", "pid-reused"])
def test_ticket_of_a_dead_hook_does_not_hold(tmp_path: Path, others: list) -> None:
    seed(tmp_path, ticket(1), last=1)
    world = World([[*BASE, *others]])
    assert wait(world, tmp_path).kind == "pass"
    assert world.now == T0 + 10
    assert [t["number"] for t in tickets(tmp_path)] == [2]


@pytest.mark.parametrize("content", ["{broken", "[]", '{"last": 9, "tickets": [{"id": "x"}]}'])
def test_unreadable_state_is_empty(tmp_path: Path, content: str) -> None:
    (tmp_path / "queue.json").write_text(content, encoding="utf-8")
    assert wait(World([BASE]), tmp_path).kind == "pass"
    assert [t["number"] for t in tickets(tmp_path)] == [1]


def test_lost_own_ticket_returns_with_its_number(tmp_path: Path) -> None:
    seed(tmp_path, last=4)

    class Wiped(World):
        def list(self):
            (tmp_path / "queue.json").unlink()
            return super().list()

    assert wait(Wiped([BASE]), tmp_path).kind == "pass"
    assert [t["number"] for t in tickets(tmp_path)] == [5]


def test_limit_refuses_and_names_the_holder(tmp_path: Path) -> None:
    world = World([[*BASE, RUN]])
    outcome = wait(world, tmp_path)
    assert (outcome.kind, world.now) == ("timeout", T0 + 2700)
    assert "PID 900" in outcome.detail and "-m pytest -q -n auto" in outcome.detail
    assert tickets(tmp_path) == []


def test_listing_that_never_worked_breaks_the_queue(tmp_path: Path) -> None:
    world = World([None])
    with pytest.raises(hook.QueueBroken):
        wait(world, tmp_path)
    assert world.count == 3
    assert tickets(tmp_path) == []


def test_failed_listing_after_a_good_one_means_busy(tmp_path: Path) -> None:
    world = World([[*BASE, RUN], None, None, None, None, BASE])
    assert wait(world, tmp_path).kind == "pass"
    assert world.now == T0 + 50


@pytest.mark.parametrize("claude", [[], [proc(CLAUDE_PID, created=T0 + 1)]], ids=["gone", "pid-reused"])
def test_ended_session_drops_the_ticket_even_if_its_shell_lives(tmp_path: Path, claude: list) -> None:
    world = World([[*BASE, RUN], [HOOK_PROC, SHELL, *claude]])
    assert wait(world, tmp_path).kind == "orphan"
    assert tickets(tmp_path) == []


def run_main(monkeypatch: pytest.MonkeyPatch, command: str, wait_turn) -> int:
    payload = {"session_id": "s1", "cwd": "C:/repo", "tool_input": {"command": command}}
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(payload).encode())))
    monkeypatch.setattr(hook, "SUPPORTED", True)
    monkeypatch.setattr(hook, "wait_turn", wait_turn)
    return hook.main()


@pytest.mark.parametrize(("kind", "code"), [("pass", 0), ("timeout", 2), ("orphan", 2)])
def test_exit_code_of_each_outcome(monkeypatch: pytest.MonkeyPatch, capsys, kind: str, code: int) -> None:
    assert run_main(monkeypatch, "pytest", lambda *a, **k: hook.Outcome(kind, "PID 900")) == code
    assert ("PID 900" in capsys.readouterr().err) is (kind == "timeout")


def test_broken_queue_lets_the_run_through_with_a_warning(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    def broken(*args, **kwargs):
        raise OSError("немає доступу")

    assert run_main(monkeypatch, "pytest", broken) == 0
    assert json.loads(capsys.readouterr().out) == {
        "systemMessage": "Черга гейта не спрацювала: немає доступу; прогін іде без черги."}


def test_other_command_does_not_touch_the_queue(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    calls: list[int] = []
    assert run_main(monkeypatch, "git status", lambda *a, **k: calls.append(1)) == 0
    assert (calls, capsys.readouterr().out) == ([], "")


def test_settings_run_the_hook_with_a_longer_timeout_than_its_own_limit() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    entries = [(group["matcher"], item) for group in settings["hooks"]["PreToolUse"] for item in group["hooks"]
               if "gate_queue.py" in item["command"]]
    assert [(matcher, item["timeout"]) for matcher, item in entries] == [("Bash|PowerShell", 2820)]
    assert hook.LIMIT_S == 2700
