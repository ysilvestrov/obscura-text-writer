import gc
import os
import socket
import sys
import threading
from pathlib import Path

import pytest

from storygen.evaluation.models import EvaluationCase, JudgeReport, ScoringProfile

# The shared .venv may hold an editable install pointing at another worktree. pytest's `pythonpath`
# only affects this process, so child Python processes get this checkout's src first explicitly.
_SRC=str(Path(__file__).resolve().parents[1]/'src')
os.environ['PYTHONPATH']=os.pathsep.join([_SRC,*[p for p in os.environ.get('PYTHONPATH','').split(os.pathsep) if p and p!=_SRC]])

# Short temp root for pytest's own basetemp rotation: nested test paths stay under Windows MAX_PATH even from
# deep worktrees. Set before the first tmp_path; an explicit PYTEST_DEBUG_TEMPROOT wins.
SHORT_TEMPROOT=Path(r'C:\tmp\pt')
def _short_temproot(env,is_windows,mkdir):
    """Value for PYTEST_DEBUG_TEMPROOT, or None to leave it unset (not Windows, explicit value, or unwritable C:\\tmp)."""
    if not is_windows or 'PYTEST_DEBUG_TEMPROOT' in env:
        return None
    try:
        mkdir(SHORT_TEMPROOT)
    except OSError:
        return None
    return str(SHORT_TEMPROOT)


_temproot=_short_temproot(os.environ,sys.platform=='win32',lambda p:p.mkdir(parents=True,exist_ok=True))
if _temproot is not None:
    os.environ['PYTEST_DEBUG_TEMPROOT']=_temproot


@pytest.fixture(autouse=True)
def restore_environ():
    """Direct os.environ writes (load_dotenv, code under test) do not leak into later tests; monkeypatch undoes only its own.
    Spec 2026-12/2026-12-18-parallel-tests-design.md, key decision 4."""
    saved=dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)


@pytest.fixture(autouse=True)
def no_network(request,monkeypatch):
    # Tests marked `loopback` start a real local server (the desktop launcher); only 127.0.0.1 is opened for them.
    loopback=request.node.get_closest_marker("loopback") is not None
    local=threading.local()
    socketpair=socket.socketpair
    def internal_pair(*args,**kwargs):
        local.in_pair=True
        try:
            return socketpair(*args,**kwargs)
        finally:
            local.in_pair=False
    def guard(original):
        def checked(*args,**kwargs):
            if getattr(local,"in_pair",False):
                return original(*args,**kwargs)
            address=args[1] if len(args)>1 else None
            if loopback and isinstance(address,tuple) and address[0]=="127.0.0.1":
                return original(*args,**kwargs)
            raise AssertionError("Тест не повинен звертатися до мережі")
        return checked
    monkeypatch.setattr(socket,"socketpair",internal_pair)
    monkeypatch.setattr(socket.socket,"connect",guard(socket.socket.connect))
    monkeypatch.setattr(socket.socket,"connect_ex",guard(socket.socket.connect_ex))


def pytest_runtest_setup(item):
    # A `serial` test measures wall-clock time of the code under test. With the whole suite collected, cyclic GC
    # passes over every collected object add ~0.2 s to a 1 s budget; the app has no such heap. Freeze it for the test.
    if item.get_closest_marker("serial") is not None:
        gc.collect()
        gc.freeze()


def pytest_runtest_teardown(item):
    if item.get_closest_marker("serial") is not None:
        gc.unfreeze()


def pytest_configure(config):
    config.addinivalue_line("markers","loopback: тест відкриває з’єднання лише з 127.0.0.1 (локальний сервер запуску)")
    config.addinivalue_line("markers","serial: тест міряє настінний час; повний запуск (verify.py, гейт) виконує його окремим послідовним проходом")
    config.addinivalue_line("markers","unrated_stories: нові твори в тесті створюються без вікового рейтингу (як у застосунку)")


@pytest.fixture(autouse=True)
def rated_stories_by_default(request,monkeypatch):
    """Generation is blocked for unrated stories, so test stories start rated R(0,0,0).

    The application itself creates stories unrated; tests of that behaviour opt out with
    ``@pytest.mark.unrated_stories``. The guard is never weakened.
    """
    if request.node.get_closest_marker("unrated_stories"):
        return
    from storygen.domain import ContentRating
    from storygen.storage.repository import Repository
    original=Repository.create_story
    def create_story(self,data):
        story=original(self,data)
        if story.content_rating is None:
            rating=ContentRating(sexual=0,violence=0,themes=0)
            story=story.model_copy(update={"content_rating":rating,"initial_content_rating":rating})
            with self.db.connection() as db:
                db.execute("UPDATE stories SET payload=? WHERE id=?",(story.model_dump_json(),story.id))
        return story
    monkeypatch.setattr(Repository,"create_story",create_story)


@pytest.fixture
def sample_case():
    return EvaluationCase(id="sample", mode="scene", documents=[
        dict(id="canon", version="1", kind="canon", text="Олена має сорок років. Вона бібліотекарка."),
        dict(id="s1", version="1", kind="scene", text="Олена відчинила двері бібліотеки. Їй було сорок років."),
    ], target_ids=["s1"])


@pytest.fixture
def accounted_call(tmp_path):
    """Real isolated ledger for mocked cloud transports; never a budget bypass."""
    from datetime import timedelta
    from uuid import uuid4
    from storygen.storage.repository import Repository
    from storygen.billing.models import Tariff, utcnow
    from storygen.billing.service import set_limit, save_tariff
    from storygen.providers.accounting import CallAccounting
    repo=Repository(tmp_path/'accounting')
    set_limit(repo,'cli:mock','1000',0)
    def create(provider,model):
        endpoint={'venice':'https://api.venice.ai/api/v1','openrouter':'https://openrouter.ai/api/v1'}[provider]
        save_tariff(repo,Tariff(provider=provider,model=model,base_url=endpoint,input_per_million='1',output_per_million='2',
            source='mock provider tariff',kind='manual',expires_at=(utcnow()+timedelta(days=1)).isoformat()))
        return CallAccounting(repo,'cli:mock','mock-run',uuid4().hex)
    return create


@pytest.fixture
def good_report():
    return JudgeReport(assessments=[dict(criterion_id=key, status="assessed", score=4, explanation="Проблем не виявлено.")
        for key in ["ukrainian", "style", "voice", "plan_fidelity"]], findings=[], checked_document_ids=["canon", "s1"], limitations=[])


@pytest.fixture
def calibrated_profile():
    return ScoringProfile(version="test-v1", calibrated=True, evaluator_fingerprint="test", calibration_fingerprint="test")


@pytest.fixture
def rewrite_case(tmp_path):
    from storygen.domain import StoryCreate, SceneCreate
    from storygen.storage.repository import Repository
    from storygen.authoring.comments import CommentPayload, comment_fingerprint
    from storygen.providers.models import ProviderSettings, RoleSettings
    from storygen.authoring.blueprints import save_role_settings
    from storygen.run_models import RunRequest
    repo=Repository(tmp_path)
    story=repo.create_story(StoryCreate(title='Нейтральний тест'))
    scene=repo.create_scene(story.id,SceneCreate(title='Парк',beats='Прогулянка парком.'))
    source=repo.save_version(story.id,scene.id,'draft','Вечір був **тихим**. Вона йшла додому.',[],content_format='markdown')
    repo.set_head(scene.id,'draft',source.id,scene.revision)
    role=RoleSettings(provider=ProviderSettings(model='fake-writer',response_mode='json_schema'),context_tokens=32768,max_output_tokens=4096)
    save_role_settings(repo,story.id,'writer',role,repo.get_story(story.id).revision)
    scene=repo.get_scene(scene.id)
    saved=repo.save_draft_with_comments(scene.id,repo.read_text(source.id),'markdown',scene.revision,0,
        CommentPayload(general='Зробити лаконічніше.',comments=[dict(id='note1',instruction='Додати емоцій.',anchor=dict(start=0,end=5,source_quote='Вечір',display_quote='Вечір'))]),expected_source_version_id=source.id)
    notes=saved['comment_set']
    request=RunRequest(story_id=story.id,scene_id=scene.id,mode='rewrite',source_version_id=source.id,comment_set_id=notes.id,comment_fingerprint=comment_fingerprint(notes,source))
    return repo,scene,source,notes,role,request


@pytest.fixture
def rewrite_proposal(rewrite_case):
    import threading
    from storygen.generation.assisted_writing import build_rewrite_context
    from storygen.generation.stages import execute_stage
    from storygen.providers.streaming import GenerationEvent
    repo,scene,source,notes,role,request=rewrite_case
    class Gateway:
        def stream(self,*_):
            yield GenerationEvent(type='delta',text='Вечір був **світлим**. Вона поспішала додому.')
            yield GenerationEvent(type='terminal',finish_reason='stop')
    attempt=execute_stage(repo,scene.id,'rewrite',build_rewrite_context(repo,request),Gateway(),threading.Event(),lambda _:None)
    return repo,scene,source,notes,attempt


@pytest.fixture
def store_edition(monkeypatch):
    """Run the test as the Microsoft Store build edition (rating limit: sexual 1)."""
    from storygen import build_edition
    edition=build_edition.BuildEdition(edition='store',report_url='https://example.test/report')
    monkeypatch.setattr(build_edition,'current',lambda:edition)
    return edition


class MemorySecretStore:
    """Stands in for the OS credential store: tests never read or write the real one."""
    def __init__(self):self.items={}
    def get(self,name):return self.items.get(name)
    def set(self,name,value):self.items[name]=value
    def delete(self,name):self.items.pop(name,None)


@pytest.fixture(autouse=True)
def secret_store():
    from storygen.providers import secrets
    store=MemorySecretStore()
    secrets.set_backend(store)
    yield store
    secrets.set_backend(MemorySecretStore())


@pytest.fixture(autouse=True)
def isolated_claude(request, tmp_path_factory, monkeypatch):
    """STORE-MCP-001: no test touches the author's real Claude. Connect routes see temporary folders, find no Claude Code,
    open no Explorer window and never restart Claude Desktop; the module's own tests pass their folders explicitly."""
    if request.node.module.__name__.endswith('test_claude_connect'):
        return
    from storygen import claude_connect
    from storygen.web import routes_connect
    base = tmp_path_factory.mktemp('claude-roots')
    roots = claude_connect.Roots(local_appdata=base / 'Local', appdata=base / 'Roaming', userprofile=base / 'home')
    for folder in (roots.local_appdata, roots.appdata, roots.userprofile):
        folder.mkdir()
    monkeypatch.setattr(routes_connect, '_roots', lambda: roots)
    monkeypatch.setattr(routes_connect, '_open_folder', lambda path: None)
    monkeypatch.setattr(claude_connect, 'find_claude_code', lambda found_roots, which=None: None)

    def refuse(*args, **kwargs):
        raise AssertionError('a test tried to restart the real Claude Desktop')
    monkeypatch.setattr(claude_connect, 'restart_desktop', refuse)

@pytest.fixture(autouse=True)
def isolated_codex(tmp_path_factory, monkeypatch):
    """All Codex/Agents profiles, including child processes, stay in the test root."""
    base = tmp_path_factory.mktemp('codex-roots')
    profile = base / 'home'
    profile.mkdir()
    monkeypatch.setenv('USERPROFILE', str(profile))
    monkeypatch.setenv('HOME', str(profile))
    monkeypatch.setenv('CODEX_HOME', str(base / 'codex'))
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: profile))


class _NoEdgeWindows:
    """DESKTOP-001-S07: tests never look at or start the real Edge; a launch without a stand-in opens nothing."""

    def profile_pids(self, profile):
        return []

    def visible_windows(self, pid):
        return []

    def launch(self, args):
        return None

    def hide_folder(self, path):
        pass


@pytest.fixture(autouse=True)
def _no_real_edge_windows(monkeypatch):
    from storygen import app_window
    monkeypatch.setattr(app_window, 'Win32Windows', _NoEdgeWindows)
