"""WORKSPACE-TRANSITION: the scene+tab transition with its loading and failure states (Node test of the factory)."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_workspace_transition_loading_failure_and_latest_wins():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    result = subprocess.run([node, str(ROOT / 'tests/web/js/workspace_transition.mjs'), str(ROOT)],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
