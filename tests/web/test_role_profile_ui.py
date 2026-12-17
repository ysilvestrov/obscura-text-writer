import shutil
import subprocess
from pathlib import Path

import pytest


def test_role_profiles_preview_dirty_conflict_and_apply():
    node=shutil.which('node')
    if not node:pytest.skip('Node потрібен для перевірки ES module')
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run([node,str(root/'tests/web/js/role_profiles.mjs'),str(root)],capture_output=True,encoding='utf-8',errors='replace',timeout=15)
    assert result.returncode==0,result.stderr


@pytest.mark.req('BUILD-EDITION-001')
@pytest.mark.skipif(shutil.which('node') is None,reason='Node потрібен для перевірки ES module')
def test_store_preset_preview_and_capture_without_evaluator():
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run([shutil.which('node'),str(root/'tests/web/js/role_profiles_store.mjs'),str(root)],capture_output=True,encoding='utf-8',errors='replace',timeout=15)
    assert result.returncode==0,result.stderr
