import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.req('CALLS-AND-COSTS')
@pytest.mark.parametrize('script', ['amounts.mjs', 'amounts_panels.mjs', 'amounts_spent.mjs'])
def test_shown_calls_and_costs(script):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    result = subprocess.run([node, str(ROOT / 'tests/web/js' / script)], capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
