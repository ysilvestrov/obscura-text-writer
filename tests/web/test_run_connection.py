"""R20-WORKSPACE-S12: the page follows a run through drops and error answers (`static/run-connection.js`)."""
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_page_follows_a_run_through_drops_and_error_answers():
    result = subprocess.run([shutil.which('node') or 'node', str(ROOT / 'tests/web/js/run_connection.mjs'), str(ROOT)],
                            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
