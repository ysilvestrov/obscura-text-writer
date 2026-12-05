"""ONBOARDING-WIZARD (steps 2–4): the page's pure functions (static/welcome-state.js), run in node."""
import shutil
import subprocess
from pathlib import Path

import pytest


def test_welcome_state_functions():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run([node, str(root / 'tests/web/js/welcome_state.mjs'), str(root)],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    assert result.returncode == 0, result.stderr
