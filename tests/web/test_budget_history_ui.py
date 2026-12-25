"""BUDGET-HISTORY: texts of the call history in the browser modules."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from storygen.storage.billing_history import STAGE_ROLES

ROOT = Path(__file__).resolve().parents[2]
STAGES = [*STAGE_ROLES, 'impact_part', 'review_part']


@pytest.mark.parametrize('scenario', ['stages', 'costs', 'copy'])
def test_budget_history_texts(scenario):
    result = subprocess.run([shutil.which('node'), str(ROOT / 'tests/web/js/budget_history.mjs'), str(ROOT), scenario, json.dumps(STAGES)],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    assert result.returncode == 0, result.stderr
