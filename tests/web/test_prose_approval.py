"""VALID-LINKS-S16/S17: agreeing to build the scene memory, or to keep the previous one, also confirms the prose the author saw."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.generation.dependencies import save_manual_prose
from storygen.run_models import RunRequest
from storygen.storage.link_decisions import LINK_CHANGED, PROSE_WITH_MEMORY, decide_link, invalidate_links, write_auditor_verdict
from storygen.storage.links import link_state
from storygen.web.app import create_app
from storygen.web.bridge_marker import BRIDGE_HEADER, PROSE_OWNER_ONLY
from tests.storage.test_links import book, roles
from tests.link_helpers import marker_of

MCP = {BRIDGE_HEADER: 'mcp'}


@pytest.fixture
def api(tmp_path):
    """A generated scene whose prose the author then rewrote by hand: Z2 and Z3 are unchecked."""
    repo, story, (scene,) = book(tmp_path)
    for role, settings in roles().items():
        save_role_settings(repo, story.id, role, settings, repo.get_story(story.id).revision)
    write_prose(repo, scene, 'Інша проза.')
    app = create_app(AppSettings(data_dir=tmp_path, env_file=tmp_path / 'absent.env'))
    # Without `with`: the worker of the queue does not run, so a run stays as it was queued.
    return TestClient(app, base_url='http://127.0.0.1'), app.state.repo, scene


def write_prose(repo, scene, text):
    save_manual_prose(repo, scene.id, text, repo.get_scene(scene.id).revision)


def state_of(repo, scene, link='prose'):
    return link_state(repo.context_view(scene.story_id), scene.id, link)


def operations(client, scene, **params):
    return client.get(f'/api/stories/{scene.story_id}/readiness', params={'scene_id': scene.id, **params}).json()['operations']


def shown(client, scene):
    """The agreement the page sends: the fingerprint and the marker of the story view on the screen."""
    link = client.get(f'/api/stories/{scene.story_id}').json()['material_status'][scene.id]['links']['prose']
    return {name: link[name] for name in ('fingerprint', 'invalidation_marker')}


def launch(client, scene, approval=None, request_id='one', headers=None, **request):
    body = {'request_id': request_id, 'request': {'story_id': scene.story_id, 'scene_id': scene.id, 'mode': 'stage', 'stage': 'memory', **request}}
    if approval is not None:
        body['prose_approval'] = approval
    return client.post('/api/runs', json=body, headers=headers)


def keep(client, scene, fingerprint, approval=None, link='memory', headers=None, marker='none'):
    return client.post(f'/api/scenes/{scene.id}/links/{link}/decision', headers=headers,
                       json={'action': 'approve', 'fingerprint': fingerprint, 'decision_marker': marker, 'prose_approval': approval})


def verdicts(repo, scene):
    return [(record.link, record.source, record.outcome) for record in repo.context_view(scene.story_id).link_verdicts.values()]


def queued(repo, scene):
    return [run.request.stage for run in repo.list_runs(scene.story_id) if run.state == 'queued']


def discrepancy(repo, scene):
    write_auditor_verdict(repo, scene.story_id, scene.id, 'prose', fingerprint=state_of(repo, scene).fingerprint, marker=None,
                          outcome='discrepancy', confidence=70, discrepancies=[{'text': 'Інший порт', 'quote': None}], reason='Розбіжність')


def change_card(repo, scene):
    invalidate_links(repo, scene.story_id, [scene.id], {'kind': 'character', 'ids': ['c1']})


@pytest.mark.req('VALID-LINKS')
def test_readiness_names_the_unchecked_prose(api):
    client, repo, scene = api
    found = operations(client, scene)
    assert found['memory']['prose_approval'] == {'fingerprint': state_of(repo, scene).fingerprint,
                                                 'prose_version_id': repo.get_scene(scene.id).heads['prose']}
    assert [name for name, operation in found.items() if 'prose_approval' in operation] == ['memory']


@pytest.mark.req('VALID-LINKS')
def test_readiness_asks_nothing_for_a_decided_prose(api):
    client, repo, scene = api
    decide_link(repo, scene.id, 'prose', 'approve', state_of(repo, scene).fingerprint, marker_of(repo, scene.id, 'prose'))
    assert 'prose_approval' not in operations(client, scene, operation='memory')['memory']


@pytest.mark.req('VALID-LINKS')
def test_readiness_asks_nothing_for_a_discrepancy(api):
    client, repo, scene = api
    discrepancy(repo, scene)
    assert 'prose_approval' not in operations(client, scene, operation='memory')['memory']


@pytest.mark.req('VALID-LINKS')
def test_readiness_without_a_scene_asks_nothing(api):
    client, repo, scene = api
    found = client.get(f'/api/stories/{scene.story_id}/readiness', params={'operation': 'memory'}).json()['operations']['memory']
    assert 'prose_approval' not in found


@pytest.mark.req('VALID-LINKS')
def test_the_run_and_the_verdict_are_written_together(api):
    client, repo, scene = api
    answer = launch(client, scene, shown(client, scene))
    assert answer.status_code == 200, answer.text
    assert queued(repo, scene) == ['memory']
    assert verdicts(repo, scene) == [('prose', 'author', 'valid')]
    assert (state_of(repo, scene).status, state_of(repo, scene).source) == ('valid', 'author')
    assert 'prose_approval' not in answer.json()['request']


@pytest.mark.req('VALID-LINKS')
def test_a_repeated_request_writes_nothing_more(api):
    client, repo, scene = api
    approval = shown(client, scene)
    first = launch(client, scene, approval)
    change_card(repo, scene)  # even a later card change does not turn the replay into a refusal
    assert launch(client, scene, approval).json()['id'] == first.json()['id']
    assert verdicts(repo, scene) == [('prose', 'author', 'valid')]
    assert queued(repo, scene) == ['memory']


@pytest.mark.req('VALID-LINKS')
def test_a_prose_confirmed_meanwhile_needs_no_second_verdict(api):
    client, repo, scene = api
    approval = shown(client, scene)
    decide_link(repo, scene.id, 'prose', 'approve', approval['fingerprint'], marker_of(repo, scene.id, 'prose'))
    before = [record.id for record in repo.context_view(scene.story_id).link_verdicts.values()]
    assert launch(client, scene, approval).status_code == 200
    assert [record.id for record in repo.context_view(scene.story_id).link_verdicts.values()] == before
    assert queued(repo, scene) == ['memory']


@pytest.mark.req('VALID-LINKS')
@pytest.mark.parametrize('change, left', [
    (lambda repo, scene: write_prose(repo, scene, 'Третя проза.'), []),
    (discrepancy, [('prose', 'auditor', 'discrepancy')]),
    (change_card, []),
], ids=['new prose', 'discrepancy', 'card change'])
def test_what_the_author_did_not_see_refuses_the_run(api, change, left):
    client, repo, scene = api
    approval = shown(client, scene)
    change(repo, scene)
    answer = launch(client, scene, approval)
    assert (answer.status_code, answer.json()['detail']) == (409, LINK_CHANGED)
    assert (queued(repo, scene), verdicts(repo, scene)) == ([], left)


@pytest.mark.req('VALID-LINKS')
def test_the_card_change_the_dialog_knew_of_is_confirmed(api):
    client, repo, scene = api
    change_card(repo, scene)
    assert launch(client, scene, shown(client, scene)).status_code == 200
    assert state_of(repo, scene).status == 'valid'


@pytest.mark.req('VALID-LINKS')
def test_a_refused_run_leaves_no_verdict(api):
    client, repo, scene = api
    approval = shown(client, scene)
    memory = roles()['memory']
    unset = memory.model_copy(update={'provider': memory.provider.model_copy(update={'model': ' '})})
    save_role_settings(repo, scene.story_id, 'memory', unset, repo.get_story(scene.story_id).revision)
    assert launch(client, scene, approval).status_code == 400
    assert (queued(repo, scene), verdicts(repo, scene)) == ([], [])


@pytest.mark.req('VALID-LINKS')
@pytest.mark.parametrize('request_fields', [{'stage': 'brief'}, {'mode': 'rebuild_memory', 'stage': None}])
def test_only_the_memory_stage_takes_the_agreement(api, request_fields):
    client, repo, scene = api
    answer = launch(client, scene, shown(client, scene), **request_fields)
    assert (answer.status_code, answer.json()['detail']) == (422, PROSE_WITH_MEMORY)
    assert (queued(repo, scene), verdicts(repo, scene)) == ([], [])


@pytest.mark.req('VALID-LINKS')
def test_the_bridge_never_confirms_the_prose(api):
    client, repo, scene = api
    approval = shown(client, scene)
    run = launch(client, scene, approval, headers=MCP)
    kept = keep(client, scene, state_of(repo, scene, 'memory').fingerprint, approval, headers=MCP)
    assert [(answer.status_code, answer.json()['detail']) for answer in (run, kept)] == [(403, PROSE_OWNER_ONLY)] * 2
    assert (queued(repo, scene), verdicts(repo, scene)) == ([], [])


@pytest.mark.req('VALID-LINKS')
def test_a_run_without_the_agreement_leaves_the_prose_unchecked(api):
    client, repo, scene = api
    assert launch(client, scene).status_code == 200
    assert (queued(repo, scene), verdicts(repo, scene)) == (['memory'], [])


@pytest.mark.req('VALID-LINKS')
def test_a_request_cancelled_before_the_queue_confirms_nothing(api):
    client, repo, scene = api
    approval = shown(client, scene)
    request = {'story_id': scene.story_id, 'scene_id': scene.id, 'mode': 'stage', 'stage': 'memory'}
    assert client.post('/api/runs/cancel-request', json={'request_id': 'one', 'request': request}).json()['state'] == 'cancelled'
    assert launch(client, scene, approval).json()['state'] == 'cancelled'
    assert verdicts(repo, scene) == []


@pytest.mark.req('VALID-LINKS')
def test_a_resume_preview_asks_nothing(api):
    client, repo, scene = api
    run = client.app.state.coordinator.enqueue(RunRequest(story_id=scene.story_id, scene_id=scene.id, mode='stage', stage='memory'), 'one')
    repo.save_run(run.model_copy(update={'state': 'interrupted'}))
    found = client.app.state.coordinator.run_readiness(run.id)
    assert (found['ready'], 'prose_approval' in found) == (True, False)


@pytest.mark.req('VALID-LINKS')
def test_the_story_view_carries_the_marker_of_an_unchecked_prose(api):
    client, repo, scene = api
    def link():
        return client.get(f'/api/stories/{scene.story_id}').json()['material_status'][scene.id]['links']['prose']
    assert link()['invalidation_marker'] == 0
    change_card(repo, scene)
    changed = link()
    view = repo.context_view(scene.story_id)
    assert changed['invalidation_marker'] == view.link_order[view.link_invalidations[0].id]
    decide_link(repo, scene.id, 'prose', 'approve', changed['fingerprint'], marker_of(repo, scene.id, 'prose'))
    assert 'invalidation_marker' not in link()


@pytest.mark.req('VALID-LINKS')
def test_keeping_the_memory_confirms_the_prose_too(api):
    client, repo, scene = api
    answer = keep(client, scene, state_of(repo, scene, 'memory').fingerprint, shown(client, scene))
    assert (answer.status_code, answer.json()['link']['status'], answer.json()['validity']) == (200, 'valid', 'valid')
    assert sorted(verdicts(repo, scene)) == [('memory', 'author', 'valid'), ('prose', 'author', 'valid')]
    assert [record.new_prose_id for record in repo.context_view(scene.story_id).prose_equivalences] == [repo.get_scene(scene.id).heads['prose']]


@pytest.mark.req('VALID-LINKS')
def test_keeping_the_memory_alone_leaves_the_prose(api):
    client, repo, scene = api
    assert keep(client, scene, state_of(repo, scene, 'memory').fingerprint).status_code == 200
    assert verdicts(repo, scene) == [('memory', 'author', 'valid')]


@pytest.mark.req('VALID-LINKS')
def test_neither_is_written_when_either_changed(api):
    client, repo, scene = api
    approval, memory = shown(client, scene), state_of(repo, scene, 'memory').fingerprint
    stale_memory = keep(client, scene, '0' * 64, approval)
    change_card(repo, scene)  # Z2 only: the memory fingerprint is still the shown one
    stale_prose = keep(client, scene, memory, approval)
    assert [(answer.status_code, answer.json()['detail']) for answer in (stale_memory, stale_prose)] == [(409, LINK_CHANGED)] * 2
    assert (verdicts(repo, scene), repo.context_view(scene.story_id).prose_equivalences) == ([], [])


@pytest.mark.req('VALID-LINKS')
def test_an_older_memory_state_refuses_the_agreement_on_the_prose_too(api):
    # #666: the auditor reported the memory after the page was opened; the prose itself has not changed.
    client, repo, scene = api
    approval, memory = shown(client, scene), state_of(repo, scene, 'memory').fingerprint
    write_auditor_verdict(repo, scene.story_id, scene.id, 'memory', fingerprint=memory, marker=None, outcome='discrepancy', confidence=70)
    answer = keep(client, scene, memory, approval)
    assert (answer.status_code, answer.json()['detail']) == (409, LINK_CHANGED)
    assert verdicts(repo, scene) == [('memory', 'auditor', 'discrepancy')]
    assert repo.context_view(scene.story_id).prose_equivalences == []


@pytest.mark.req('VALID-LINKS')
def test_the_agreement_on_the_prose_counts_when_the_memory_is_already_valid(api):
    client, repo, scene = api
    approval, memory = shown(client, scene), state_of(repo, scene, 'memory').fingerprint
    assert keep(client, scene, memory).status_code == 200
    assert keep(client, scene, memory, approval).status_code == 200
    assert verdicts(repo, scene) == [('memory', 'author', 'valid'), ('prose', 'author', 'valid')]


@pytest.mark.req('VALID-LINKS')
def test_only_the_memory_decision_takes_the_agreement(api):
    client, repo, scene = api
    approval = shown(client, scene)
    answer = keep(client, scene, approval['fingerprint'], approval, link='prose')
    assert (answer.status_code, answer.json()['detail']) == (422, PROSE_WITH_MEMORY)
    assert verdicts(repo, scene) == []
