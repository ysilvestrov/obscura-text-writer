import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


@pytest.fixture(autouse=True)
def _isolated_bench_root(tmp_path, monkeypatch):
    """The stand's billing repo defaults to ROOT; tests never touch the real stand folder."""
    try:
        import continuity_bench.transport as transport
    except ImportError:
        return
    monkeypatch.setattr(transport, 'ROOT', tmp_path / 'root')
    try:
        import continuity_bench.inputs as inputs
    except ImportError:
        return
    monkeypatch.setattr(inputs, 'ROOT', tmp_path / 'root')
