import pytest
from fastapi.testclient import TestClient
from storygen.web.app import create_app
from storygen.application.settings import AppSettings
from tests.storage.test_links import book, save_manual_brief
from storygen.generation.dependencies import save_manual_prose
from storygen.storage.link_decisions import LINK_CHANGED, invalidate_links, write_auditor_verdict
from storygen.storage.links import link_state


def client_for(tmp_path):
    return TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765')


def links(client, story_id, scene_id):
    view = client.get(f'/api/stories/{story_id}').json()
    return view['material_status'][scene_id]


def setup(tmp_path):
    repo, story, (scene,) = book(tmp_path)
    return repo, story, scene


def decide(client, scene_id, link, fingerprint, action='approve', marker='none'):
    return client.post(f'/api/scenes/{scene_id}/links/{link}/decision',
                       json={'action': action, 'fingerprint': fingerprint, 'decision_marker': marker})


@pytest.mark.req('VALID-LINKS')
def test_story_view_reports_links_and_validity(tmp_path):
    repo, story, scene = setup(tmp_path)
    with client_for(tmp_path) as client:
        status = links(client, story.id, scene.id)
    assert status['validity'] == 'valid'
    assert {k: v['status'] for k, v in status['links'].items()} == {'brief': 'valid', 'prose': 'valid', 'memory': 'valid'}
    assert status['links']['brief']['source'] == 'construction'


@pytest.mark.req('VALID-LINKS')
def test_author_approves_manual_brief(tmp_path):
    repo, story, scene = setup(tmp_path)
    save_manual_brief(repo, scene)
    with client_for(tmp_path) as client:
        state = links(client, story.id, scene.id)['links']['brief']
        assert state['status'] == 'unchecked'
        response = decide(client, scene.id, 'brief', state['fingerprint'])
        assert response.status_code == 200, response.text
        assert response.json()['link'] == {'status': 'valid', 'source': 'author', 'reason': None, 'fingerprint': state['fingerprint']}
        assert links(client, story.id, scene.id)['links']['brief']['source'] == 'author'


@pytest.mark.req('VALID-LINKS')
def test_author_approves_prose_without_accepting_it(tmp_path):
    repo, story, scene = setup(tmp_path)
    save_manual_prose(repo, scene.id, 'Олена увійшла до старої бібліотеки.', repo.get_scene(scene.id).revision)
    with client_for(tmp_path) as client:
        state = links(client, story.id, scene.id)['links']['prose']
        response = decide(client, scene.id, 'prose', state['fingerprint'])
        assert response.status_code == 200 and response.json()['link']['status'] == 'valid'
    assert repo.list_acceptances(story.id) == []  # DATA-010 is not called


@pytest.mark.req('VALID-LINKS')
def test_stale_fingerprint_is_409_and_writes_nothing(tmp_path):
    repo, story, scene = setup(tmp_path)
    save_manual_brief(repo, scene)
    with client_for(tmp_path) as client:
        old = links(client, story.id, scene.id)['links']['brief']['fingerprint']
        save_manual_brief(repo, scene)
        assert decide(client, scene.id, 'brief', old).status_code == 409
        assert repo.context_view(story.id).link_verdicts == {}


@pytest.mark.req('VALID-LINKS')
@pytest.mark.req('VALID-MEMORY')
def test_author_keeps_memory_through_the_api(tmp_path):
    repo, story, scene = setup(tmp_path)
    save_manual_prose(repo, scene.id, 'Інша проза.', repo.get_scene(scene.id).revision)
    with client_for(tmp_path) as client:
        state = links(client, story.id, scene.id)['links']['memory']
        assert state['status'] == 'unchecked'
        response = decide(client, scene.id, 'memory', state['fingerprint'])
        assert response.status_code == 200, response.text
        assert response.json()['link'] == {'status': 'valid', 'source': 'author', 'reason': None, 'fingerprint': state['fingerprint']}
    assert len(repo.context_view(story.id).prose_equivalences) == 1


@pytest.mark.req('VALID-LINKS')
def test_missing_link_cannot_be_approved(tmp_path):
    from storygen.domain import StoryCreate, SceneCreate
    from storygen.storage.repository import Repository
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Твір'))
    scene = repo.create_scene(story.id, SceneCreate(title='Порожня', beats='x'))
    with client_for(tmp_path) as client:
        assert decide(client, scene.id, 'brief', '0' * 64).status_code == 409


@pytest.mark.req('VALID-LINKS')
def test_unknown_action_or_link_is_422(tmp_path):
    repo, story, scene = setup(tmp_path)
    with client_for(tmp_path) as client:
        assert decide(client, scene.id, 'plan', '0' * 64).status_code == 422
        assert decide(client, scene.id, 'brief', '0' * 64, action='reject').status_code == 422


@pytest.mark.req('VALID-LINKS')
def test_approving_a_valid_link_writes_nothing(tmp_path):
    repo, story, scene = setup(tmp_path)
    with client_for(tmp_path) as client:
        state = links(client, story.id, scene.id)['links']['brief']
        response = decide(client, scene.id, 'brief', state['fingerprint'])
        assert response.status_code == 200 and response.json()['link']['source'] == 'construction'
    assert repo.context_view(story.id).link_verdicts == {}


@pytest.mark.req('VALID-LINKS')
@pytest.mark.req('VALID-MEMORY')
def test_story_view_names_the_previous_scene_without_memory(tmp_path):
    from storygen.domain import StoryCreate, SceneCreate
    from storygen.storage.repository import Repository
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Твір'))
    first = repo.create_scene(story.id, SceneCreate(title='Ранок', beats='Студія'))
    second = repo.create_scene(story.id, SceneCreate(title='Вечір', beats='Студія'))
    save_manual_prose(repo, first.id, 'Ранок у студії.', 0)
    save_manual_brief(repo, repo.get_scene(second.id))
    with client_for(tmp_path) as client:
        rows = client.get(f'/api/stories/{story.id}').json()['material_status']
    assert rows[second.id]['links']['brief']['reason'] == 'no_previous_memory'
    assert rows[second.id]['previous_scene_id'] == first.id
    assert 'previous_scene_id' not in rows[first.id]


def discrepancy(repo, scene, link, text):
    view = repo.context_view(scene.story_id)
    assert write_auditor_verdict(repo, scene.story_id, scene.id, link, fingerprint=link_state(view, scene.id, link).fingerprint, marker=None,
                                 outcome='discrepancy', confidence=70, discrepancies=[{'text': text, 'quote': None}])[0] == 'written'


def change_card(repo, scene, link):
    assert invalidate_links(repo, scene.story_id, [scene.id], {'kind': 'character', 'ids': ['c1']}) == [scene.id]


def new_discrepancy(repo, scene, link):
    discrepancy(repo, scene, link, 'Друга розбіжність')


def records(repo):
    with repo.db.connection() as db:
        return [key for key, in db.execute("SELECT key FROM app_settings WHERE key LIKE 'link_%' OR key LIKE 'prose_equivalence:%' ORDER BY rowid")]


REPORTED = {'unchecked': (), 'discrepancy': ('brief', 'prose', 'memory')}


def undecided(tmp_path, seen):
    """A scene whose three links are the author's to decide; with `seen` the auditor has already reported each of them."""
    repo, story, scene = setup(tmp_path)
    save_manual_brief(repo, scene)
    save_manual_prose(repo, scene.id, 'Інша проза.', repo.get_scene(scene.id).revision)
    for link in REPORTED[seen]:
        discrepancy(repo, scene, link, 'Перша розбіжність')
    return repo, story, scene


@pytest.mark.req('VALID-LINKS')
@pytest.mark.parametrize('seen', ['unchecked', 'discrepancy'])
@pytest.mark.parametrize('link,event', [('brief', change_card), ('prose', change_card), ('brief', new_discrepancy),
                                        ('prose', new_discrepancy), ('memory', new_discrepancy)])
def test_decision_about_an_older_state_is_409_and_writes_nothing(tmp_path, seen, link, event):
    # #666: a card change or a new auditor verdict keeps the fingerprint, so only the marker tells that the page is old.
    repo, story, scene = undecided(tmp_path, seen)
    with client_for(tmp_path) as client:
        state = links(client, story.id, scene.id)['links'][link]
        assert state['status'] == seen
        event(repo, scene, link)
        before = records(repo)
        response = decide(client, scene.id, link, state['fingerprint'], marker=state['decision_marker'])
        assert (response.status_code, response.json()['detail']) == (409, LINK_CHANGED)
        assert records(repo) == before
        fresh = links(client, story.id, scene.id)['links'][link]
        assert fresh['fingerprint'] == state['fingerprint']
        response = decide(client, scene.id, link, fresh['fingerprint'], marker=fresh['decision_marker'])
        assert (response.status_code, response.json()['link']['status'], response.json()['link']['source']) == (200, 'valid', 'author')


@pytest.mark.req('VALID-LINKS')
def test_decision_without_a_marker_is_409_and_writes_nothing(tmp_path):
    # A tab opened before the update of the program does not send the field.
    repo, story, scene = undecided(tmp_path, 'unchecked')
    with client_for(tmp_path) as client:
        state = links(client, story.id, scene.id)['links']['brief']
        assert state['decision_marker'] == 'none'
        response = client.post(f'/api/scenes/{scene.id}/links/brief/decision', json={'action': 'approve', 'fingerprint': state['fingerprint']})
        assert (response.status_code, response.json()['detail']) == (409, LINK_CHANGED)
    assert records(repo) == []


@pytest.mark.req('VALID-LINKS')
def test_events_of_other_links_and_scenes_do_not_refuse_the_decision(tmp_path):
    repo, story, (scene, other) = book(tmp_path, 2)
    save_manual_prose(repo, scene.id, 'Інша проза.', repo.get_scene(scene.id).revision)
    with client_for(tmp_path) as client:
        seen = links(client, story.id, scene.id)['links']['memory']
        change_card(repo, scene, 'prose')
        discrepancy(repo, scene, 'prose', 'Розбіжність прози')
        change_card(repo, other, 'prose')
        response = decide(client, scene.id, 'memory', seen['fingerprint'], marker=seen['decision_marker'])
        assert (response.status_code, response.json()['link']['source']) == (200, 'author')


@pytest.mark.req('VALID-LINKS')
def test_a_link_already_valid_accepts_an_older_decision_without_a_record(tmp_path):
    repo, story, scene = undecided(tmp_path, 'unchecked')
    with client_for(tmp_path) as client:
        seen = links(client, story.id, scene.id)['links']['brief']
        assert decide(client, scene.id, 'brief', seen['fingerprint'], marker=seen['decision_marker']).status_code == 200
        before = records(repo)
        assert decide(client, scene.id, 'brief', seen['fingerprint'], marker=seen['decision_marker']).status_code == 200
        assert records(repo) == before


@pytest.mark.req('VALID-LINKS')
def test_only_a_link_the_author_can_decide_has_a_marker(tmp_path):
    repo, story, scene = setup(tmp_path)
    save_manual_prose(repo, scene.id, 'Інша проза.', repo.get_scene(scene.id).revision)
    discrepancy(repo, scene, 'memory', 'Розбіжність')
    with client_for(tmp_path) as client:
        rows = links(client, story.id, scene.id)['links']
    verdict = next(iter(repo.context_view(story.id).link_verdicts.values()))
    assert {name: (row['status'], row.get('decision_marker')) for name, row in rows.items()} == {
        'brief': ('valid', None), 'prose': ('unchecked', 'none'), 'memory': ('discrepancy', verdict.id)}
