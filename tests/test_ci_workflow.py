"""The basic CI workflow (CI-SMOKE): text checks, no PyYAML (it reads `on:` as True)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github' / 'workflows' / 'ci.yml'


def _smoke_test_paths(text):
    lines = text.splitlines()
    start = lines.index('      - name: Smoke tests')
    return [line.strip() for line in lines[start:] if line.strip().startswith('tests/')]


def test_ci_runs_on_a_code_push_to_any_branch():
    text = WORKFLOW.read_text(encoding='utf-8')
    assert "  push:\n    branches: ['**']\n    paths:\n" in text
    for path in ('src/**', 'tests/**', 'scripts/**', 'pyproject.toml', 'requirements-lock.txt', 'SPEC.MD', 'docs/spec-sections/**',
                 '.github/workflows/ci.yml'):
        assert f"      - '{path}'\n" in text, path
    assert 'pull_request' not in text  # one run per push, not a second one for the same commits
    assert 'cancel-in-progress: true' in text


def test_ci_installs_as_contributing_says_on_windows():
    text = WORKFLOW.read_text(encoding='utf-8')
    assert 'runs-on: windows-latest' in text
    assert "python-version: '3.12'" in text
    contributing = (ROOT / 'CONTRIBUTING.md').read_text(encoding='utf-8')
    for command in ('pip install -r requirements-lock.txt', 'pip install --no-deps -e ".[web,dev]"'):
        assert command in contributing and f'python -m {command}' in text, command
    assert 'if ($LASTEXITCODE) { exit $LASTEXITCODE }' in text  # a failed install must not fall through
    assert 'python -m pip check' in text


def test_ci_checks_docs_bundle_and_server_start():
    text = WORKFLOW.read_text(encoding='utf-8')
    assert 'python scripts/check_docs.py' in text
    assert 'python scripts/check_editor_bundle.py' in text
    assert "PYTHONUTF8: '1'" in text
    assert 'python -m storygen.server --port 8760 --data-dir "$RUNNER_TEMP/data"' in text
    assert 'curl --fail --silent --show-error --location' in text
    assert '::error::server exited before answering' in text


def test_ci_smoke_set_is_short_and_exists():
    text = WORKFLOW.read_text(encoding='utf-8')
    paths = _smoke_test_paths(text)
    assert 1 <= len(paths) <= 10, paths
    for path in paths:
        assert (ROOT / path).is_file(), path
    assert 'python scripts/verify.py' not in text  # it runs the full suite and writes docs/STATUS.md
    assert 'python -m pytest -q -p no:cacheprovider\n' in text
    assert '-m pytest -q\n' not in text and 'pytest tests\n' not in text  # never the whole suite


def test_ci_has_no_secrets_and_reads_only():
    text = WORKFLOW.read_text(encoding='utf-8')
    assert 'permissions:\n  contents: read\n' in text
    assert 'secrets.' not in text
    assert 'write' not in text.split('permissions:', 1)[1].split('concurrency:', 1)[0]
