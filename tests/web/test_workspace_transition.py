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


def test_draft_caret_claim_of_an_opening():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    result = subprocess.run([node, str(ROOT / 'tests/web/js/draft_caret.mjs'), str(ROOT)],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr


def test_resume_after_consent_does_not_read_the_buffer():
    """Claim → evidence (spec «Заявка → доказ»): the request of «Продовжити»/«Повторити» after «Підтвердити» does not
    depend on the buffer, so `resumeRunHeld` reads neither the editor nor the buffer epoch nor the open tab."""
    source = (ROOT / 'src/storygen/web/static/runs.js').read_text(encoding='utf-8')
    start = source.index('async function resumeRunHeld(')
    body = source[start:source.index('\n', start)]
    assert body.endswith("json('POST',{repeat_interrupted:repeat})),{reveal:true})}")
    assert [body.count(name) for name in ('textEditor', 'bufferEpoch', 'state.mode')] == [0, 0, 0]
