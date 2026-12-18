"""Path checks outside storage give the same verdict when realpath's prefix check meets a transient OS error.

#504, RUNTIME-001-S03. Two-sided sites are replayed with the error on each side: `at` is the number of the
realpath prefix check that fails.
"""
import pytest

from storygen import claude_connect as cc
from storygen import paths
from storygen.application import workspace_bench
from storygen.evaluation.inputs import contained_file
from storygen.mcp.bridge import ToolError, local_cover_path
from tests.realpath_replay import transient_once, windows_only


@pytest.fixture
def no_pause(monkeypatch):
    monkeypatch.setattr(paths.time, 'sleep', lambda seconds: None)


@windows_only
@pytest.mark.parametrize('at', [1, 2], ids=['a', 'b'])
def test_the_same_path_is_still_the_same(tmp_path, monkeypatch, no_pause, at):
    transient_once(monkeypatch, at=at)
    assert cc._same_path(str(tmp_path), tmp_path) is True


@windows_only
@pytest.mark.parametrize('at', [1, 2], ids=['executable', 'install'])
def test_claude_desktop_is_still_recognised(tmp_path, monkeypatch, no_pause, at):
    roots = cc.Roots(local_appdata=tmp_path, appdata=tmp_path / 'Roaming', userprofile=tmp_path / 'home')
    executable = tmp_path / 'AnthropicClaude' / 'claude.exe'
    executable.parent.mkdir()
    executable.write_bytes(b'')
    transient_once(monkeypatch, at=at)
    assert cc._is_desktop(executable, roots) is True


@windows_only
@pytest.mark.parametrize('at', [1, 2], ids=['data', 'default'])
def test_the_default_data_dir_still_needs_no_flag(tmp_path, monkeypatch, no_pause, at):
    roots = cc.Roots(local_appdata=tmp_path / 'Local', appdata=tmp_path / 'Roaming', userprofile=tmp_path / 'home')
    (tmp_path / 'data').mkdir()
    executable = tmp_path / 'app' / 'Obscura.exe'
    transient_once(monkeypatch, at=at)
    command = cc.bridge_command(roots, frozen=True, executable=executable, data_dir=tmp_path / 'data',
                                default_data_dir=tmp_path / 'data', desktop_launched=True, base_url='http://127.0.0.1:1')
    assert command == [str(executable.with_name(cc.ALIAS))]


@windows_only
@pytest.mark.parametrize('at', [1, 2], ids=['file', 'root'])
def test_an_example_file_stays_inside_the_example(tmp_path, monkeypatch, no_pause, at):
    (tmp_path / 'a.txt').write_text('x')
    transient_once(monkeypatch, at=at)
    assert str(contained_file(tmp_path, 'a.txt')) == str(tmp_path / 'a.txt')


@windows_only
@pytest.mark.parametrize('at', [1, 2], ids=['given', 'live'])
def test_the_live_data_dir_is_still_refused_to_the_bench(monkeypatch, no_pause, at):
    transient_once(monkeypatch, at=at)
    with pytest.raises(ValueError, match='live_data'):
        workspace_bench._check_data_dir(workspace_bench.REPO_ROOT / 'data', False)


@windows_only
def test_a_local_cover_is_accepted(tmp_path, monkeypatch, no_pause):
    (tmp_path / 'c.png').write_bytes(b'x')
    transient_once(monkeypatch)
    assert local_cover_path(str(tmp_path / 'c.png')) == str(tmp_path / 'c.png')


@windows_only
@pytest.mark.parametrize('results', [
    ['\\\\?\\UNC\\srv\\share\\c.png', '\\\\srv\\share\\c.png'],
    ['\\\\?\\UNC\\srv\\share\\c.png'] * 3,
], ids=['transient', 'outlasting'])
def test_a_cover_on_a_network_share_is_still_refused(monkeypatch, no_pause, results):
    """A mapped drive resolves to its share: with the prefix or without it, the path starts with \\\\."""
    answers = iter(results)
    monkeypatch.setattr(paths.os.path, 'realpath', lambda path: next(answers))
    with pytest.raises(ToolError, match='локальному диску'):
        local_cover_path('Z:\\c.png')
