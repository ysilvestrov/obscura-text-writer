import os
from pathlib import Path

import pytest


@pytest.mark.req('DOCS-STATUS')
def test_basetemp_is_short_and_outside_checkout(tmp_path_factory):
    base = tmp_path_factory.getbasetemp().resolve()
    repo = Path(__file__).resolve().parents[1]
    assert not base.is_relative_to(repo)
    if os.name == 'nt' and os.environ.get('PYTEST_DEBUG_TEMPROOT') == r'C:\tmp\pt':
        assert base.is_relative_to(Path(r'C:\tmp\pt'))
    assert len(str(base)) <= 60   # тести додають до 173 символів; межа 259


@pytest.mark.req('PUB-001')
def test_pyproject_does_not_pin_basetemp():
    text = (Path(__file__).resolve().parents[1] / 'pyproject.toml').read_text(encoding='utf-8')
    assert '--basetemp' not in text
