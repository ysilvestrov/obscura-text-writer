"""LOCATION-ENTRIES-S16: `place_compare` from the chat (task, answer, the scenes that have none), the preview route, the
count on the «Локації» page and the translations of the refusals."""
import json
from pathlib import Path

import pytest

from storygen import run_models
from storygen.application import chat_stages
from storygen.generation import compare_context, setting_plan
from storygen.generation.context import build_context
from storygen.place_compare import COMPARE_SCHEMA
from storygen.storage.locations import locations_view
from storygen.web import bridge_marker
from tests.storage.test_place_compare_store import card_of, file_text, fill, prose_text, records, written
from tests.web.test_chat_stage_routes import STALE, place_app, save, task

CATALOG = json.loads((Path(__file__).parents[2] / 'src/storygen/web/static/i18n.json').read_text(encoding='utf-8'))


def compared(tmp_path, texts=1):
    """`place_app` with the setting of «Ранок» written and `texts` new texts of its prose next to one of a file."""
    _, repo, story, living, kitchen, client = place_app(tmp_path)
    fill(repo, story, [file_text('old', 'круглий стіл'), *[prose_text(f'n{n}', f'річ {n}', living) for n in range(texts)]])
    written(repo, living)
    return repo, story, living, kitchen, client


def answer(*relations):
    return json.dumps({'items': [{'n': n, 'reason': 'різна форма', 'relation': relation, 'targets': [1]}
                                 for n, relation in enumerate(relations, 1)]})


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_task_is_the_request_of_the_stage(tmp_path):
    repo, story, living, _, client = compared(tmp_path)
    data = task(client, living.id, 'place_compare')
    bundle = build_context(repo, living.id, 'place_compare', chat_stages.chat_role_settings(repo, story.id, 'place_compare'))
    assert (data['material'], data['instructions'], data['result_format']) == (bundle.user_text, bundle.system_text, 'json')


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_answer_is_written_and_says_what_is_left(tmp_path):
    repo, story, living, _, client = compared(tmp_path, 9)
    first = task(client, living.id, 'place_compare')
    response = save(client, living.id, 'place_compare', first['task_fingerprint'], answer(*['adds'] * 8))
    assert (response.status_code, response.json()) == (200, {
        'state': 'completed', 'revision': repo.get_scene(living.id).revision, 'contradictions': 0, 'compared': 8,
        'dependent_scene_ids': [], 'left': 1, 'warnings': []})
    second = task(client, living.id, 'place_compare')
    body = save(client, living.id, 'place_compare', second['task_fingerprint'], answer('contradicts')).json()
    assert (body['contradictions'], body['left']) == (1, 0)
    assert records(card_of(repo, story)) == [('furniture', ['old', 'n8'], 'model', 'різна форма', 'open')]
    assert task(client, living.id, 'place_compare') == {
        'scene_id': living.id, 'stage': 'place_compare', 'skipped': 'nothing', 'message': 'Усі відомості місць цієї сцени вже звірено'}


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_whose_setting_waits_is_sent_to_it_first(tmp_path):
    _, _, _, living, _, client = place_app(tmp_path)
    assert task(client, living.id, 'place_compare') == {
        'scene_id': living.id, 'stage': 'place_compare', 'skipped': 'setting',
        'message': "Спершу запишіть обстановку місць цієї сцени (stage='place_setting'), тоді звіряйте"}
    refused = save(client, living.id, 'place_compare', 'a' * 64, answer('adds'))
    assert (refused.status_code, refused.json()['detail_original']) == (409, STALE)


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_answer_to_another_task_is_409(tmp_path):
    repo, story, living, _, client = compared(tmp_path)
    data = task(client, living.id, 'place_compare')
    fill(repo, story, [file_text('old', 'овальний стіл'), prose_text('n0', 'річ 0', living)])
    response = save(client, living.id, 'place_compare', data['task_fingerprint'], answer('contradicts'))
    assert (response.status_code, response.json()['detail_original'], card_of(repo, story).contradictions) == (409, STALE, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_texts_changed_during_the_answer_are_409(tmp_path, monkeypatch):
    repo, story, living, _, client = compared(tmp_path)

    class Moving(chat_stages.ExternalTextGateway):
        def stream(self, context, cancel):
            fill(repo, story, [file_text('old', 'овальний стіл'), prose_text('n0', 'річ 0', living)])
            yield from super().stream(context, cancel)
    monkeypatch.setattr(chat_stages, 'ExternalTextGateway', Moving)
    data = task(client, living.id, 'place_compare')
    response = save(client, living.id, 'place_compare', data['task_fingerprint'], answer('contradicts'))
    assert (response.status_code, response.json()['detail_original'], card_of(repo, story).contradictions) == (409, STALE, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_wrong_answer_is_422_with_the_violation(tmp_path):
    repo, story, living, _, client = compared(tmp_path)
    data = task(client, living.id, 'place_compare')
    response = save(client, living.id, 'place_compare', data['task_fingerprint'], answer())
    assert (response.status_code, response.json()['violations'], card_of(repo, story).contradictions) == (422, [COMPARE_SCHEMA], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_preview_route_and_the_count_of_the_page(tmp_path):
    repo, story, living, kitchen, client = compared(tmp_path)
    revision = repo.get_story(story.id).revision
    body = client.post(f'/api/stories/{story.id}/place-compare/preview').json()
    assert (body['scene_ids'], body['calls'], body['reason']) == ([living.id], 1, setting_plan.NO_COMPARE_ROLE)
    assert body['plan_fingerprint'] == setting_plan.compare_plan(repo, story.id)['plan_fingerprint']
    other = client.post(f'/api/stories/{story.id}/place-compare/preview', json={'scene_id': kitchen.id}).json()
    assert (other['scene_ids'], other['calls']) == ([], 0)
    assert (locations_view(repo, story.id)['waiting_compare_scene_ids'], repo.get_story(story.id).revision) == ([living.id], revision)
    assert client.post('/api/stories/absent/place-compare/preview').status_code == 404


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_marks_are_not_shown_to_the_page(tmp_path):
    repo, story, living, _, client = compared(tmp_path)
    data = task(client, living.id, 'place_compare')
    save(client, living.id, 'place_compare', data['task_fingerprint'], answer('adds'))
    assert len(card_of(repo, story).entries[1].compared) == 1
    assert 'compared' not in client.get(f'/api/stories/{story.id}/locations').text


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_messages_are_translated():
    uk, en = CATALOG['uk'], CATALOG['en']
    messages = {'no_waiting': setting_plan.NO_COMPARE, 'plan_changed': setting_plan.COMPARE_PLAN_CHANGED,
                'running': setting_plan.COMPARE_RUNNING, 'no_memory_role': setting_plan.NO_COMPARE_ROLE,
                'fingerprint_only': run_models.COMPARE_FINGERPRINT_ONLY, 'bridge_plan_required': bridge_marker.COMPARE_PLAN_REQUIRED,
                'schema': COMPARE_SCHEMA, 'nothing': compare_context.NOTHING, 'scene_gone': compare_context.COMPARE_GONE,
                'not_recorded': compare_context.COMPARE_NOT_RECORDED, 'failed': compare_context.COMPARE_FAILED,
                'refused': compare_context.COMPARE_REFUSED}
    assert {name: uk[f'place_compare.server.{name}'] for name in messages} == messages
    assert {name: en[f'place_compare.server.{name}'] for name in messages} == {
        'no_waiting': 'No scenes are waiting for the comparison', 'plan_changed': 'The comparison plan changed; preview it again',
        'running': 'The place setting comparison is already running',
        'no_memory_role': 'Set up the Archivist: its model compares the setting',
        'fingerprint_only': 'A comparison plan fingerprint is allowed only for the place setting comparison',
        'bridge_plan_required': 'The place setting comparison from the chat is started with the plan fingerprint the author saw: '
                                'show the preview first',
        'schema': 'The place setting comparison answer does not match the schema',
        'nothing': 'No entries are waiting for the comparison', 'scene_gone': 'The scene was deleted; its place entries are not compared',
        'not_recorded': 'Place entries not compared',
        'failed': 'Place entries not compared: the result does not follow the saving rules',
        'refused': 'The Archivist model refused to answer because of the content; the place entries of this scene are not compared'}
