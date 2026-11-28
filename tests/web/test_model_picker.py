import pytest
import subprocess
from pathlib import Path


@pytest.mark.req('MODEL-005')
def test_model_picker_badges_filters_and_selectability():
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run(['node',str(root/'tests/web/js/model_picker.mjs'),str(root)],capture_output=True,encoding='utf-8',timeout=20)
    assert result.returncode==0,result.stderr


@pytest.mark.req('MODEL-RETIREMENT')
def test_model_picker_marks_a_retiring_model():
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run(['node',str(root/'tests/web/js/model_retirement.mjs'),str(root)],capture_output=True,encoding='utf-8',timeout=20)
    assert result.returncode==0,result.stderr


@pytest.mark.req('OPENROUTER-REASONING')
def test_openrouter_reasoning_choices_follow_the_model():
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run(['node',str(root/'tests/web/js/openrouter_reasoning.mjs'),str(root)],capture_output=True,encoding='utf-8',timeout=20)
    assert result.returncode==0,result.stderr


@pytest.mark.req('DIRECT-PROVIDERS')
def test_direct_provider_forms_send_own_endpoint_key_and_effort():
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run(['node',str(root/'tests/web/js/direct_providers.mjs'),str(root)],capture_output=True,encoding='utf-8',timeout=20)
    assert result.returncode==0,result.stderr
