"""ONBOARDING-WIZARD-S14 (spec 2026-12-05 part 2 §4): the wizard state on the Claude route — steps without a key, the chat
executor and the progress of the chat search and memory, all from facts."""
import pytest

from storygen.application.chat_extract import open_session
from storygen.application.chat_memory import note_memory_answer, set_limit
from storygen.characters.extract_plan import DEFAULT_GROUP_WORDS, extract_plan
from storygen.onboarding.wizard import wizard_state
from storygen.storage.scene_cast import apply_cast
from tests.onboarding.helpers import current_memory, imported_book
from tests.onboarding.test_route_apply import client, with_route  # noqa: F401 (fixture)
from tests.onboarding.test_wizard_state import put, stopped_run
from tests.series.helpers import card, publish_cards

BOOK = [('Пірс', 'Олена стояла на пірсі. Марко махнув їй з човна.', 5000),
        ('Шторм', 'Уночі Марко запалив маяк, і той світив до ранку.', 4000),
        ('Ранок', 'Зранку човен повернувся до пірса.', 10)]


def claude_route(client, mode='chat', revision=None):
    saved = client.put('/api/onboarding/route', json={'kind': 'claude_chat', 'writing_mode': mode, 'expected_revision': revision})
    assert saved.status_code == 200, saved.text
    return saved.json()


def claude_book(client):
    claude_route(client)
    repo = client.app.state.repo
    story, scenes = imported_book(repo, BOOK)
    put(client, story_id=story.id, route_kind='claude_chat')
    return repo, story, scenes


def open_search(repo, story, from_id, until_id):
    plan = extract_plan(repo, story.id, DEFAULT_GROUP_WORDS, repo.context_view(story.id), (from_id, until_id), executor='chat')
    return open_session(repo, story.id, from_scene_id=from_id, until_scene_id=until_id, plan_fingerprint=plan['plan_fingerprint'])


@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_steps_skip_key(client, monkeypatch):
    monkeypatch.delenv('OPENROUTER_API_KEY')
    repo = client.app.state.repo
    assert put(client, step='claude', route_kind='claude_chat').status_code == 200
    state = wizard_state(repo)
    assert state['step'] == 'claude' and state['kind'] == 'claude_chat'
    claude_route(client)
    assert wizard_state(repo)['step'] == 'manuscript'
    story, _ = imported_book(repo, BOOK, rating=1)
    put(client, story_id=story.id)
    state = wizard_state(repo)
    assert state['step'] == 'first' and state['first']['executor'] == 'chat'
    assert state['first']['consent_missing'] == [] and state['first']['consent_models'] == []


@pytest.mark.req('ONBOARDING-WIZARD')
def test_switching_back_to_openrouter(client, monkeypatch):
    repo = client.app.state.repo
    claude_route(client)
    put(client, step='claude', route_kind='claude_chat')
    assert wizard_state(repo)['step'] == 'manuscript'
    monkeypatch.delenv('OPENROUTER_API_KEY')
    put(client, step='key', route_kind='openrouter')
    assert wizard_state(repo)['step'] == 'key'
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-v1-synthetic')
    state = wizard_state(repo)
    assert state['step'] == 'bundle' and state['kind'] == 'openrouter'


@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_first_progress_and_next(client):
    repo, story, scenes = claude_book(client)
    first = wizard_state(repo)['first']
    assert first['scene_ids'] == [scenes[0].id, scenes[1].id]
    assert first['next'] == 'extract' and first['chat']['extract'] is None
    assert first['chat']['memory'] == {'done': 0, 'total': 2} and first['chat']['rejected'] == 0
    opened = open_search(repo, story, scenes[0].id, scenes[1].id)
    first = wizard_state(repo)['first']
    assert first['next'] == 'chat' and first['chat']['extract'] == {'done': 0, 'total': opened['groups_total'], 'stale': False}
    publish_cards(repo, story, [card('A', 'Олена', [])])  # as accepting the proposal: cards and the casts
    apply_cast(repo, story.id, {scene.id: ['A'] for scene in scenes}, repo.get_story(story.id).revision)
    assert wizard_state(repo)['first']['next'] == 'build'
    set_limit(repo, story.id, scenes[1].id, 0)
    first = wizard_state(repo)['first']
    assert first['next'] == 'chat' and first['chat']['memory'] == {'done': 0, 'total': 2}
    current_memory(repo, scenes[0])
    assert wizard_state(repo)['first']['chat']['memory'] == {'done': 1, 'total': 2}
    from tests.generation.test_memory_build import give_memory
    give_memory(repo, story, scenes[1])
    state = wizard_state(repo)
    assert state['step'] == 'result' and state['first']['next'] == 'done'


@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_rest_progress(client):
    repo, story, scenes = claude_book(client)
    assert wizard_state(repo)['rest']['chat'] == {'extract': None, 'memory': {'done': 0, 'total': 1}, 'memory_writable': True, 'rejected': 0}
    opened = open_search(repo, story, scenes[2].id, scenes[2].id)
    state = wizard_state(repo)
    assert state['rest']['chat']['extract'] == {'done': 0, 'total': opened['groups_total'], 'stale': False}
    assert state['first']['chat']['extract'] is None and state['first']['next'] == 'extract'  # the session is the rest's


@pytest.mark.req('ONBOARDING-WIZARD')
def test_stopped_model_run_ignored_on_claude_route(client):
    repo, story, _ = claude_book(client)
    stopped_run(repo, story, 'memory', {'category': 'quota', 'http_status': 402})
    stopped_run(repo, story, 'extract', {'category': 'timeout'})
    assert wizard_state(repo)['first']['next'] == 'extract'
    stopped_run(repo, story, 'extract', state='running')
    assert wizard_state(repo)['first']['next'] == 'wait'


@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_rejections_counted(client):
    repo, story, scenes = claude_book(client)
    set_limit(repo, story.id, scenes[1].id, 0)
    for _ in range(3):
        note_memory_answer(repo, story.id, accepted=False)
    assert wizard_state(repo)['first']['chat']['rejected'] == 3


@pytest.mark.req('ONBOARDING-WIZARD')
def test_openrouter_state_unchanged(client):
    with_route(client)
    repo = client.app.state.repo
    story, _ = imported_book(repo, BOOK)
    put(client, story_id=story.id)
    state = wizard_state(repo)
    assert state['kind'] == 'openrouter' and state['first']['executor'] == 'model'
    assert state['first']['chat'] is None and state['rest']['chat'] is None


@pytest.mark.req('ONBOARDING-WIZARD')
def test_obscura_mode_book_never_shows_chat_memory(client):
    repo, story, scenes = claude_book(client)
    set_limit(repo, story.id, scenes[1].id, 0)  # set while the book was still written in the chat
    changed = client.put(f'/api/stories/{story.id}/writing-mode',
                         json={'writing_mode': 'obscura', 'expected_revision': repo.get_story(story.id).revision})
    assert changed.status_code == 200, changed.text
    publish_cards(repo, story, [card('A', 'Олена', [])])
    apply_cast(repo, story.id, {scene.id: ['A'] for scene in scenes}, repo.get_story(story.id).revision)
    first = wizard_state(repo)['first']
    assert first['chat']['memory_writable'] is False and first['next'] == 'build'


@pytest.mark.req('ONBOARDING-WIZARD')
def test_rejections_scoped_to_range(client):
    repo, story, scenes = claude_book(client)
    set_limit(repo, story.id, None, 0)  # the rest's memory limit
    note_memory_answer(repo, story.id, accepted=False)
    state = wizard_state(repo)
    assert state['rest']['chat']['rejected'] == 1 and state['first']['chat']['rejected'] == 0


@pytest.mark.req('ONBOARDING-WIZARD')
def test_stale_search_session_asks_to_reopen(client):
    """The prose of an unread scene changed: every task of the session is refused, so the wizard offers to open Claude
    again (a new session) instead of «Claude is working» (cross-review #1)."""
    from storygen.generation.dependencies import save_manual_prose
    repo, story, scenes = claude_book(client)
    open_search(repo, story, scenes[0].id, scenes[1].id)
    save_manual_prose(repo, scenes[1].id, 'Зовсім інша проза другого розділу.', repo.get_scene(scenes[1].id).revision)
    first = wizard_state(repo)['first']
    assert first['next'] == 'extract' and first['chat']['extract']['stale'] is True


@pytest.mark.req('ONBOARDING-WIZARD')
def test_rest_memory_progress_counts_only_the_rest(client):
    """A rest scene with current memory counts even while a first chapter has none (cross-review #2)."""
    from tests.generation.test_memory_build import give_memory
    repo, story, scenes = claude_book(client)
    give_memory(repo, story, scenes[2])
    state = wizard_state(repo)
    assert state['rest']['chat']['memory'] == {'done': 1, 'total': 1}
    assert state['first']['chat']['memory'] == {'done': 0, 'total': 2}


def open_places(repo, story, from_id, until_id):
    plan = extract_plan(repo, story.id, DEFAULT_GROUP_WORDS, repo.context_view(story.id), (from_id, until_id), executor='chat',
                        scope='places')
    return open_session(repo, story.id, from_scene_id=from_id, until_scene_id=until_id, plan_fingerprint=plan['plan_fingerprint'],
                        scope='places')


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_chat_pass_over_places_is_not_the_wizards_search(client):
    """LOCATION-ENTRIES §5: a `places` session over the very range of the first chapters or of the rest is not the
    character search of the wizard: its progress and «Claude is working» are not shown."""
    repo, story, scenes = claude_book(client)
    open_places(repo, story, scenes[0].id, scenes[1].id)
    state = wizard_state(repo)
    assert (state['first']['next'], state['first']['chat']['extract']) == ('extract', None)
    open_places(repo, story, scenes[2].id, scenes[2].id)
    assert wizard_state(repo)['rest']['chat']['extract'] is None
