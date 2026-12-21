"""The editor behind a stopped memory carry in the app: the consent dialog (`static/run-readiness.js`) and the start request
(`static/runs.js`), tests/web/js/editor_consent.mjs. Without Node these fail rather than skip."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('scenario', ['text_uk', 'text_en', 'text_memory', 'same_dialog', 'prose_button', 'refusal_en',
                                      'decline', 'shown_fingerprint', 'no_review', 'other_modes'])
def test_editor_consent(scenario):
    result = subprocess.run([shutil.which('node') or 'node', str(ROOT / 'tests/web/js/editor_consent.mjs'), scenario],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=30)
    assert (result.returncode, result.stdout.strip()) == (0, f'editor consent passed ({scenario})'), result.stderr
