"""ONBOARDING-WIZARD step 5 / MANUSCRIPT-IMPORT: the import dialog's `onImported` callback and wizard mode, in node."""
import shutil
import subprocess
from pathlib import Path

import pytest


def test_import_dialog_callback_and_wizard_mode():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run([node, str(root / 'tests/web/js/manuscript_import_callback.mjs'), str(root)],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    assert result.returncode == 0, result.stderr
