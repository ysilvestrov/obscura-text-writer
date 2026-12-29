"""DRAFT-CHAIN: the routes of «Чернетка з вичиткою»."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.web.app import create_app
from storygen.web.bridge_marker import BRIDGE_HEADER
from tests.generation.draft_chain_fixtures import FINAL, Book
from tests.generation.test_audit_run import drive


@pytest.fixture
def site(tmp_path):
    book = Book(tmp_path)
    app = create_app(AppSettings(data_dir=tmp_path, env_file=tmp_path / 'absent.env'), gateway_factory=lambda _: book.gateway)
    book.worker, book.repo = app.state.coordinator, app.state.repo
    return TestClient(app, base_url='http://127.0.0.1'), book


def begin(client, book):
    plan = client.get(f'/api/scenes/{book.scene.id}/draft-chain/preview').json()
    return client.post(f'/api/scenes/{book.scene.id}/draft-chain', json={'request_id': 'chain', 'plan_fingerprint': plan['plan_fingerprint']})


@pytest.mark.req('DRAFT-CHAIN')
def test_a_chain_goes_from_its_preview_to_the_end(site):
    client, book = site
    run = book.repo.get_run(begin(client, book).json()['id'])
    for _ in range(4):
        run = book.step(run)
    chain = client.get(f'/api/runs/{run.id}').json()['chain']
    assert (chain['step'], chain['done']['version_id'], book.text('draft')) == (4, book.repo.get_scene(book.scene.id).heads['draft'], FINAL)


@pytest.mark.req('DRAFT-CHAIN')
def test_a_stopped_chain_is_continued_with_its_own_preview(site):
    client, book = site
    run = begin(client, book).json()
    book.worker.pause(run['id'])
    assert client.get(f'/api/runs/{run["id"]}').json()['chain']['can_continue'] is True
    plan = client.get(f'/api/runs/{run["id"]}/draft-chain/preview').json()
    answer = client.post(f'/api/runs/{run["id"]}/draft-chain/continue', json={'plan_fingerprint': plan['plan_fingerprint']})
    assert (answer.status_code, answer.json()['state'], plan['retries_step']) == (200, 'queued', None)


@pytest.mark.req('DRAFT-CHAIN')
def test_another_plan_starts_nothing(site):
    client, book = site
    answer = client.post(f'/api/scenes/{book.scene.id}/draft-chain', json={'request_id': 'chain', 'plan_fingerprint': '0' * 64})
    assert (answer.status_code, book.repo.list_runs(book.story.id)) == (409, [])


@pytest.mark.req('DRAFT-CHAIN')
def test_the_agreed_terms_stay_on_the_server(site):
    client, book = site
    started = begin(client, book)
    id = started.json()['id']
    answers = [started, client.get(f'/api/runs/{id}'), client.get(f'/api/stories/{book.story.id}/runs'), client.post(f'/api/runs/{id}/pause'),
               client.post(f'/api/runs/{id}/cancel')]
    assert ([answer.status_code for answer in answers], ['chain_executors' in answer.text for answer in answers]) == ([200] * 5, [False] * 5)


@pytest.mark.parametrize(('method', 'path'), [('get', 'scenes/{scene}/draft-chain/preview'), ('post', 'scenes/{scene}/draft-chain'),
                                              ('get', 'runs/x/draft-chain/preview'), ('post', 'runs/x/draft-chain/continue')])
@pytest.mark.req('DRAFT-CHAIN')
def test_the_chat_does_not_run_a_chain(site, method, path):
    client, book = site
    fields = {"get": {}, "post": {"json": {"plan_fingerprint": "0" * 64, **({"request_id": "a"} if path.startswith("scenes") else {})}}}
    answer = client.request(method, '/api/' + path.format(scene=book.scene.id), headers={BRIDGE_HEADER: "mcp"}, **fields[method])
    assert answer.status_code == 403


@pytest.mark.req('DRAFT-CHAIN')
def test_a_step_the_author_accepts_shows_no_terms(site):
    client, book = site
    draft = book.repo.get_run(begin(client, book).json()['id'])
    edit = drive(book.worker, book.step(draft).id)
    path = f'/api/scenes/{book.scene.id}/copyedits/{edit.editor_loop["proposal_attempt_id"]}'
    offer = client.get(path).json()
    answer = client.post(path, json={'selected_indices': [0], 'expected_revision': offer['expected_revision'],
                                     'proposal_fingerprint': offer['proposal_fingerprint']})
    assert (answer.json()['run']['state'], 'chain_executors' in answer.text) == ('completed', False)


@pytest.mark.req('DRAFT-CHAIN')
def test_the_history_names_the_versions_the_chain_accepted(site):
    client, book = site
    run = book.repo.get_run(begin(client, book).json()['id'])
    assert client.get(f'/api/scenes/{book.scene.id}/versions').json()['auto_accepted'] == []
    for _ in range(4):
        run = book.step(run)
    heads = book.repo.get_scene(book.scene.id).heads
    assert client.get(f'/api/scenes/{book.scene.id}/versions').json()['auto_accepted'] == [heads['prose'], heads['draft']]


@pytest.mark.req('DRAFT-CHAIN')
def test_the_list_of_runs_shows_no_terms(site):
    client, book = site
    begin(client, book)
    assert 'chain_executors' not in client.get(f'/api/stories/{book.story.id}/runs').text
