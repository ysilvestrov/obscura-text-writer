import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.req('UI-002')
def test_scene_form_keeps_unsaved_units_across_refresh():
    node=shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run([node,str(root/'tests/web/js/scene_form_pending.mjs'),str(root)],
        capture_output=True,encoding='utf-8',errors='replace',timeout=15)
    assert result.returncode==0,result.stderr
