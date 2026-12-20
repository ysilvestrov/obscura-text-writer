"""ONBOARDING-WIZARD (spec 2026-12-05 §6): the wizard's step and the next action of step 6 come from facts, never from a
saved step alone."""
import pytest

from storygen.authoring.trash import trash_story
from storygen.domain import ContentRating, SceneCreate, StageAttempt, StoryCreate, new_id
from storygen.onboarding import wizard
from storygen.onboarding.route import apply_route, load_route
from storygen.onboarding.wizard import WizardRecord, entry, next_action, save_record, wizard_state
from storygen.run_models import Run, RunRequest
from tests.onboarding.helpers import current_memory, dismiss_wizard, imported_book, proposal_run
from storygen.storage.scene_cast import apply_cast
from tests.series.helpers import card, publish_cards
from tests.onboarding.test_route_apply import client, with_route  # noqa: F401 (fixture)


def facts(**changes):
    base = {'consent_missing': [], 'extract': None, 'memory': None, 'cards_count': 0, 'proposal_pending': False,
            'ages': None, 'memory_current': False}
    return {**base, **changes}


def run_fact(state, quota=False):
    return {'run_id': 'r', 'state': state, 'quota': quota}


NO_AGES = {'missing': [], 'minors': [], 'empty_cast': []}


@pytest.mark.parametrize('given,expected', [
    (facts(consent_missing=['memory'], extract=run_fact('running')), 'consent'),
    (facts(extract=run_fact('running')), 'wait'),
    (facts(memory=run_fact('pause_requested'), cards_count=2), 'wait'),
    (facts(memory=run_fact('failed', quota=True), cards_count=2), 'topup'),
    (facts(extract=run_fact('failed', quota=True)), 'topup'),
    (facts(memory_current=True, cards_count=2), 'done'),
    (facts(extract=run_fact('paused')), 'resume'),
    (facts(extract=run_fact('interrupted')), 'resume'),
    (facts(extract=run_fact('completed'), proposal_pending=True), 'review'),
    (facts(), 'extract'),
    (facts(extract=run_fact('cancelled')), 'extract'),
    (facts(extract=run_fact('completed'), cards_count=2, ages={**NO_AGES, 'missing': [{'card_id': 'a', 'name': 'А'}]}), 'ages'),
    (facts(extract=run_fact('completed'), cards_count=2, ages={**NO_AGES, 'empty_cast': ['s']}), 'ages'),
    (facts(extract=run_fact('completed'), cards_count=2, memory=run_fact('failed')), 'resume'),
    # Wizard polish #11: a build stopped for a merge decision resumes, never offers a new paid build.
    (facts(extract=run_fact('completed'), cards_count=2, ages=NO_AGES, memory=run_fact('needs_review')), 'resume'),
    (facts(extract=run_fact('completed'), cards_count=2, ages=NO_AGES, memory=run_fact('alternative')), 'resume'),
    (facts(extract=run_fact('completed'), cards_count=2, ages=NO_AGES), 'build'),
    (facts(extract=run_fact('completed'), cards_count=0), 'build'),  # a search that found nobody still builds memory
])
def test_next_order(given, expected):
    assert next_action(given) == expected


def chapters(repo, count=5, words=3000, rating=0):
    story = repo.create_story(StoryCreate(title='Маяк'))
    story = repo.update_story_rating(story.id, ContentRating(sexual=rating, violence=0, themes=0), story.revision)
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Розділ {n + 1}', target_words=words)) for n in range(count)]
    if load_route(repo) is not None:  # as POST /api/stories: the story receives the route's memory role and budget
        apply_route(repo, story.id)
    return repo.get_story(story.id), scenes


def put(client, **body):
    record = wizard.load_record(client.app.state.repo)
    return client.put('/api/onboarding/state', json={'expected_revision': record.revision, **body})


def test_step_way_then_key_then_bundle(client, monkeypatch):
    monkeypatch.delenv('OPENROUTER_API_KEY')
    repo = client.app.state.repo
    assert wizard_state(repo)['step'] == 'way'
    assert put(client, step='key').status_code == 200
    assert wizard_state(repo)['step'] == 'key'
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-v1-synthetic')
    state = wizard_state(repo)
    assert state['step'] == 'bundle' and state['key'] == {'present': True, 'source': 'env'}
    with_route(client)
    assert wizard_state(repo)['step'] == 'manuscript'


def test_trashed_story_is_absent(client):
    with_route(client)
    repo = client.app.state.repo
    story, _ = chapters(repo)
    assert put(client, story_id=story.id).status_code == 200
    assert wizard_state(repo)['step'] == 'first'
    trash_story(repo, story.id, repo.get_story(story.id).revision)
    state = wizard_state(repo)
    assert state['step'] == 'manuscript' and state['story'] is None and state['first'] is None


def test_first_range_is_first_scenes(client):
    with_route(client)
    repo = client.app.state.repo
    story, scenes = chapters(repo)
    put(client, story_id=story.id)
    first = wizard_state(repo)['first']
    assert first['scene_ids'] == [scene.id for scene in scenes[:3]] and first['until_scene_id'] == scenes[2].id
    assert first['words'] == 9000 and first['titles'] == ['Розділ 1', 'Розділ 2', 'Розділ 3']
    assert first['next'] == 'extract'
    rest = wizard_state(repo)['rest']
    assert rest['from_scene_id'] == scenes[3].id and rest['scene_count'] == 2 and rest['words'] == 6000


def stopped_run(repo, story, mode, failure=None, state='failed'):
    request = (RunRequest(story_id=story.id, mode='character_extract', group_words=5000) if mode == 'extract' else
               RunRequest(story_id=story.id, mode='rebuild_memory', scene_id=repo.list_scenes(story.id)[0].id))
    run, _ = repo.enqueue_run(Run(id=new_id(), story_id=story.id, request_id=new_id(), request=request, state=state, tasks=[]))
    context = {'generation_failure': failure} if failure else {}
    repo.save_attempt(StageAttempt(id=new_id(), run_id=run.id, story_id=story.id, scene_id=repo.list_scenes(story.id)[0].id, stage='memory', state='failed',
                                   context=context, partial_path='partial.txt', error='HTTP 402'))
    return run


# Wizard polish #1: the facts below are built for real (cards, a proposal, a current memory), never patched in.
PIER = [('Пірс', 'Олена стояла на пірсі. Марко махнув їй з човна.', 9), ('Шторм', 'Уночі Марко запалив маяк, і той світив до ранку.', 9)]


def test_quota_stop(client):
    with_route(client)
    repo = client.app.state.repo
    story, _ = chapters(repo)
    publish_cards(repo, story, [card('A', 'Олена', [])])
    quota = stopped_run(repo, story, 'memory', {'category': 'quota', 'http_status': 402})
    put(client, story_id=story.id, memory_run_id=quota.id)
    assert wizard_state(repo)['first']['memory'] == {'run_id': quota.id, 'state': 'failed', 'quota': True}
    assert wizard_state(repo)['first']['proposal_scope'] is None  # no proposal
    assert wizard_state(repo)['first']['next'] == 'topup'
    other = stopped_run(repo, story, 'memory', {'category': 'timeout'})
    put(client, memory_run_id=other.id)
    assert wizard_state(repo)['first']['next'] == 'resume'


def test_reopened_mid_chain(client):
    with_route(client)
    repo = client.app.state.repo
    story, scenes = imported_book(repo, PIER)
    publish_cards(repo, story, [card('A', 'Олена', [])])
    done = proposal_run(repo, repo.get_story(story.id), scenes)
    put(client, story_id=story.id, extract_run_id=done.id, step='result')
    state = wizard_state(repo)
    assert state['step'] == 'first' and state['first']['next'] == 'review'
    assert state['first']['proposal_scope'] == 'all'  # published before the proposal named its scope


@pytest.mark.req('LOCATION-ENTRIES')
def test_proposal_scope_of_a_places_pass(client):
    """LOCATION-ENTRIES §5: one proposal per book for both scopes; the wizard names which one is pending and reviews only
    a character proposal: one of places is reviewed on «Локації»."""
    with_route(client)
    repo = client.app.state.repo
    story, scenes = imported_book(repo, PIER)
    publish_cards(repo, story, [card('A', 'Олена', [])])
    done = proposal_run(repo, repo.get_story(story.id), scenes, cards=[], casts=[], scope='places')
    put(client, story_id=story.id, extract_run_id=done.id, step='result')
    first = wizard_state(repo)['first']
    assert (first['proposal_pending'], first['proposal_scope'], first['next']) == (False, 'places', 'build')


def places_run(repo, story, state):
    run = Run(id=new_id(), story_id=story.id, request_id='places-' + new_id(), state=state, tasks=[],
              request=RunRequest(story_id=story.id, mode='character_extract', extract_scope='places'))
    repo.enqueue_run(run)
    return run


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('state', ['completed', 'failed'])
def test_a_places_run_is_not_the_wizards_search(client, state):
    """LOCATION-ENTRIES §5: a finished or stopped pass over places is a `character_extract` run that proposes no cards;
    the wizard does not take it for its finished or stopped search."""
    with_route(client)
    repo = client.app.state.repo
    story, _ = imported_book(repo, PIER)
    places_run(repo, story, state)
    put(client, story_id=story.id)
    first = wizard_state(repo)['first']
    assert (first['extract'], first['next']) == (None, 'extract')


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_wizard_waits_for_an_active_places_run(client):
    """LOCATION-ENTRIES §5: the queue refuses a second `character_extract` while a pass over places runs
    (`EXTRACT_RUNNING`), so the wizard waits for it instead of offering a search."""
    with_route(client)
    repo = client.app.state.repo
    story, _ = imported_book(repo, PIER)
    run = places_run(repo, story, 'running')
    put(client, story_id=story.id)
    first = wizard_state(repo)['first']
    assert (first['extract'], first['next']) == ({'run_id': run.id, 'state': 'running', 'quota': False}, 'wait')


def test_memory_current_is_result(client):
    with_route(client)
    repo = client.app.state.repo
    story, scenes = imported_book(repo, [('Пірс', PIER[0][1], 8000), PIER[1], ('Ранок', 'Зранку човен повернувся до пірса.', 6)])
    publish_cards(repo, story, [card('A', 'Олена', [])])
    apply_cast(repo, story.id, {scene.id: ['A'] for scene in scenes}, repo.get_story(story.id).revision)  # as accepting the proposal
    put(client, story_id=story.id)
    assert wizard_state(repo)['first']['next'] == 'build'  # the first chapter has no memory yet
    current_memory(repo, scenes[0])
    state = wizard_state(repo)
    assert state['step'] == 'result' and state['first']['next'] == 'done' and state['rest']['from_scene_id'] == scenes[1].id


def test_entry(client):
    repo = client.app.state.repo
    assert entry(repo) == 'welcome'
    chapters(repo)
    assert entry(repo) == 'invite'
    dismiss_wizard(repo)
    assert entry(repo) is None
    save_record(repo, WizardRecord(revision=0), wizard.load_record(repo).revision)  # «dismissed» cleared
    with_route(client)
    assert entry(repo) is None


def test_state_put_cas_and_checks(client, tmp_path):
    with_route(client)
    repo = client.app.state.repo
    story, _ = chapters(repo)
    assert put(client, story_id=story.id).status_code == 200
    assert client.put('/api/onboarding/state', json={'expected_revision': 0, 'step': 'key'}).status_code == 409
    other, _ = chapters(repo)
    foreign = stopped_run(repo, other, 'extract')
    assert put(client, extract_run_id=foreign.id).status_code == 400
    assert put(client, story_id='no-such-story').status_code == 400
    trash_story(repo, other.id, repo.get_story(other.id).revision)
    assert put(client, story_id=other.id).status_code == 400


def test_expected_prices_in_state(client, monkeypatch):
    with_route(client)
    repo = client.app.state.repo
    story, _ = chapters(repo)
    seen = []
    monkeypatch.setattr(wizard, 'expected_usd', lambda repo, role, words, calls, language: seen.append((words, calls, language)) or '0.05')
    put(client, story_id=story.id)
    state = wizard_state(repo)
    assert state['first']['expected_usd'] == {'extract': '0.05', 'memory': '0.05'}
    assert (9000, 6, 'uk') in seen and (9000, 3, 'uk') in seen and (6000, 2, 'uk') in seen


def test_put_after_story_trashed(client):
    """Final review I-3: a trashed wizard book does not block a PUT that never names it; the dead ids are dropped."""
    with_route(client)
    repo = client.app.state.repo
    story, _ = chapters(repo)
    run = stopped_run(repo, story, 'extract')
    assert put(client, story_id=story.id, extract_run_id=run.id).status_code == 200
    trash_story(repo, story.id, repo.get_story(story.id).revision)
    answer = put(client, step='manuscript')
    assert answer.status_code == 200, answer.text
    assert answer.json()['story_id'] is None and answer.json()['extract_run_id'] is None
    assert put(client, dismissed=True).status_code == 200


def test_runs_from_facts_not_record(client):
    """Final review I-4: a run the record never stored (window closed before the PUT, started from the workspace) is found."""
    with_route(client)
    repo = client.app.state.repo
    story, _ = chapters(repo)
    put(client, story_id=story.id)
    running = stopped_run(repo, story, 'extract', state='running')
    first = wizard_state(repo)['first']
    assert first['extract'] == {'run_id': running.id, 'state': 'running', 'quota': False} and first['next'] == 'wait'
    quota = stopped_run(repo, story, 'memory', {'category': 'quota', 'http_status': 402})
    assert wizard_state(repo)['first']['memory']['run_id'] == quota.id


def test_consent_models_in_state(client):
    with_route(client)
    repo = client.app.state.repo
    story, _ = chapters(repo, rating=0)
    repo.update_story_rating(story.id, ContentRating(sexual=0, violence=1, themes=0), repo.get_story(story.id).revision)
    put(client, story_id=story.id)
    first = wizard_state(repo)['first']
    assert first['next'] == 'consent' and [item['role'] for item in first['consent_models']] == first['consent_missing']


def test_unresumable_search_offers_a_new_one(client):
    # Wizard polish #23: a failed search whose resume the run refuses (here: already done) offers a new search, not resume.
    with_route(client)
    repo = client.app.state.repo
    story, _ = chapters(repo)
    request = RunRequest(story_id=story.id, mode='character_extract', group_words=5000)
    run, _ = repo.enqueue_run(Run(id=new_id(), story_id=story.id, request_id=new_id(), request=request, state='failed', tasks=[],
                                  checkpoint={'phase': 'done'}))
    put(client, story_id=story.id, extract_run_id=run.id)
    first = wizard_state(repo)['first']
    assert first['extract']['resumable'] is False and first['next'] == 'extract'


def test_story_without_scenes_stays_at_manuscript(client):
    # Wizard polish #22: a book without active scenes never reaches step 6 with a run that refuses.
    with_route(client)
    repo = client.app.state.repo
    story = repo.create_story(StoryCreate(title='Порожня'))
    story = repo.update_story_rating(story.id, ContentRating(sexual=0, violence=0, themes=0), story.revision)
    put(client, story_id=story.id)
    state = wizard_state(repo)
    assert state['step'] == 'manuscript' and state['story']['blocked'] == 'У творі немає сцен для обробки'


def test_rest_names_consent_and_ages_it_will_need(client):
    # Wizard polish #17: the rest of the book tells step 7 what its runs will still ask; the story carries its revision.
    with_route(client)
    repo = client.app.state.repo
    story, scenes = chapters(repo, rating=1)
    put(client, story_id=story.id)
    state = wizard_state(repo)
    assert state['story']['revision'] == repo.get_story(story.id).revision
    rest = state['rest']
    assert rest['consent_missing'] == state['first']['consent_missing'] and rest['consent_missing']
    assert rest['ages'] == {'missing': [], 'minors': [], 'empty_cast': scene_ids(scenes[3:]), 'dangling': []}


def scene_ids(scenes):
    return [scene.id for scene in scenes]
