import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.req('TYPICAL-COST')
def test_the_usual_price_beside_the_bound():
    result = subprocess.run(['node', str(ROOT / 'tests/web/js/typical_cost.mjs')], capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    assert (result.returncode, result.stderr) == (0, '')
