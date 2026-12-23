"""VALID-LINKS-S16/S17 on the page: tests/web/js/prose_approval.mjs. Without Node these fail rather than skip."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.req('VALID-LINKS')
@pytest.mark.parametrize('scenario', ['primary_asks', 'english', 'primary_silent', 'decline', 'both_consents', 'other_prose_on_the_server',
                                      'other_brief_on_the_server', 'view_newer_than_the_text', 'refused', 'another_scene', 'open_scene',
                                      'keep_asks', 'keep_english', 'keep_decline', 'keep_unsaved_text', 'keep_decided_prose', 'approve_prose_itself', 'nothing_seen'])
def test_prose_approval_on_the_page(scenario):
    result = subprocess.run([shutil.which('node') or 'node', str(ROOT / 'tests/web/js/prose_approval.mjs'), scenario],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=30)
    assert (result.returncode, result.stdout.strip()) == (0, f'prose approval passed ({scenario})'), result.stderr
