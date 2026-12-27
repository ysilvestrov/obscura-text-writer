"""MEMORY-ENTITIES-S08: the preview of entity marking — groups, calls bound, cost, fingerprint and the context of a group."""
import re

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.billing.service import set_limit
from storygen.characters.extract import SKIP_INPUT_LIMIT
from storygen.generation.entities_context import NO_MEMORY_ROLE, build_entities_context, resolve_marker
from storygen.generation.entities_plan import NO_CATALOGUE, NO_TARGETS, entities_plan, plan_records, readiness
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.memory.journal import load_memory
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.run_models import RunRequest
from storygen.storage import locations as store
from storygen.storage.memory_entities import entity_catalogue, entity_targets
from storygen.web.app import create_app
from tests.characters.test_extract_plan import cloud_role, local_role
from tests.generation.test_memory_build import tariff
from tests.memory.merge_helpers import arc_book, fact, save_scene_journal
from tests.series.helpers import card, publish_cards

CARDS = [card('c-ola', 'Оля'), card('c-petro', 'Петро')]


def add_location(repo, story_id, *path):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        return store.ensure_locations(db, story_id, [path])[0]


def set_role(repo, story, role):
    save_role_settings(repo, story.id, 'memory', role, repo.get_story(story.id).revision)


def book(tmp_path, role=None, *, cards=True, place=True, events=None, repo=None):
    repo, story, scenes = arc_book(tmp_path, 'A B A B', [['A', 'B']], events, repo=repo)
    if cards:
        publish_cards(repo, repo.get_story(story.id), CARDS)
    loc = add_location(repo, story.id, 'Маяк', 'ліхтарна') if place else None
    if role is not None:
        set_role(repo, story, role)
    return repo, repo.get_story(story.id), scenes, loc


def claims_of(repo, scene):
    return [e.claim_id for e in load_memory(repo.read_text(repo.get_scene(scene.id).heads['memory'])).events]


def prepared(repo, story, role=None):
    """(marker, catalogue, first group, memory heads) with the real calculation of the preview."""
    marker = resolve_marker({'memory': role or local_role()})
    view, current = repo.context_view(story.id), repo.get_story(story.id)
    targets = entity_targets(view, current)
    return marker, entity_catalogue(view, current), targets.records, targets.memory_ids


@pytest.mark.req('MEMORY-ENTITIES')
def test_preview_lists_groups_bound_and_cost(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    plan = entities_plan(repo, story.id)
    assert plan['ready'], plan['reason']
    assert plan['records_count'] == sum(len(g) for g in plan['groups']) == 4
    assert plan['calls_bound'] == 2 * len(plan['groups']) + 2 and re.fullmatch('[0-9a-f]{64}', plan['plan_fingerprint'])
    assert (plan['cards_count'], plan['locations_count'], plan['skipped']) == (2, 2, [])
    assert len(plan['memory_ids']) == 2 and plan['cost']['total_usd'] is None
    groups, catalogue, memory_ids = plan_records(repo, story.id)
    assert [[r.claim_id for r in g] for g in groups] == plan['groups'] and memory_ids == plan['memory_ids']
    assert len(catalogue.cards) == 2
    shape = readiness(repo, RunRequest(story_id=story.id, mode='memory_entities'))
    assert shape['calls'] == plan['calls_bound'] and shape['roles'] == {'memory': {'provider': 'local', 'model': 'memory'}}
    assert shape['evaluator'] is None and shape['warnings'] == [] and shape['plan_fingerprint'] == plan['plan_fingerprint']


@pytest.mark.req('MEMORY-ENTITIES')
def test_cloud_preview_has_cost_when_limit_and_tariff_are_set(tmp_path):
    repo, story, _, _ = book(tmp_path, cloud_role())
    tariff(repo)
    set_limit(repo, 'story:' + story.id, '10', 0)
    plan = entities_plan(repo, story.id)
    assert plan['ready'], plan['reason']
    assert plan['cost']['total_usd'] is not None and plan['cost']['per_call_usd'] is not None


@pytest.mark.req('MEMORY-ENTITIES')
def test_preview_writes_nothing(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    before = repo.get_story(story.id).revision
    entities_plan(repo, story.id)
    assert repo.get_story(story.id).revision == before and repo.list_runs(story.id) == []


def change_new_card(repo, story, scenes, loc):
    publish_cards(repo, repo.get_story(story.id), [*CARDS, card('c-new', 'Новий')])


def change_location_card(repo, story, scenes, loc):
    add_location(repo, story.id, 'Порт')


def change_memory_head(repo, story, scenes, loc):
    last = repo.get_scene(scenes[3].id)  # a new head for the last scene of the B lineage, after the second scene
    previous = load_memory(repo.read_text(repo.get_scene(scenes[1].id).heads['memory']))
    save_scene_journal(repo, last, previous, [fact('Інша подія', last.heads['prose'])])


def change_role_model(repo, story, scenes, loc):
    set_role(repo, story, local_role().model_copy(update={'provider': ProviderSettings(model='other')}))


def change_budget_limit(repo, story, scenes, loc):
    set_limit(repo, 'story:' + story.id, '20', 1)  # the limit row is at revision 1 after the first set


@pytest.mark.req('MEMORY-ENTITIES')
@pytest.mark.parametrize('change', [change_new_card, change_location_card, change_memory_head, change_role_model,
                                    change_budget_limit])
def test_fingerprint_changes_with_its_inputs(tmp_path, change):
    repo, story, scenes, loc = book(tmp_path, cloud_role())
    tariff(repo)
    set_limit(repo, 'story:' + story.id, '10', 0)
    before = entities_plan(repo, story.id)['plan_fingerprint']
    change(repo, story, scenes, loc)
    assert entities_plan(repo, story.id)['plan_fingerprint'] != before


@pytest.mark.req('MEMORY-ENTITIES')
def test_fingerprint_is_stable_without_changes(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    assert entities_plan(repo, story.id)['plan_fingerprint'] == entities_plan(repo, story.id)['plan_fingerprint']


@pytest.mark.req('MEMORY-ENTITIES')
def test_not_ready_without_a_memory_role(tmp_path):
    repo, story, _, _ = book(tmp_path)
    plan = entities_plan(repo, story.id)
    assert (plan['ready'], plan['reason'], plan['plan_fingerprint'], plan['calls_bound']) == (False, NO_MEMORY_ROLE, None, 0)
    set_role(repo, story, RoleSettings(provider=ProviderSettings(model=' '), context_tokens=32768))
    assert entities_plan(repo, story.id)['reason'] == NO_MEMORY_ROLE


@pytest.mark.req('MEMORY-ENTITIES')
def test_not_ready_without_cards_and_locations(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role(), cards=False, place=False)
    plan = entities_plan(repo, story.id)
    assert (plan['ready'], plan['reason'], plan['groups'], plan['records_count']) == (False, NO_CATALOGUE, [], 0)
    assert plan['plan_fingerprint'] is not None


@pytest.mark.req('MEMORY-ENTITIES')
def test_not_ready_when_everything_is_marked(tmp_path):
    repo, story, scenes, loc = book(tmp_path, local_role())
    marks = {claim: (['c-ola'], [loc]) for scene in scenes for claim in claims_of(repo, scene)}
    repo.apply_entity_marks(story.id, marks, repo.get_story(story.id).revision)
    plan = entities_plan(repo, story.id)
    assert (plan['ready'], plan['reason'], plan['groups'], plan['skipped']) == (False, NO_TARGETS, [], [])


@pytest.mark.req('MEMORY-ENTITIES')
def test_not_ready_for_a_cloud_role_without_a_limit(tmp_path):
    repo, story, _, _ = book(tmp_path, cloud_role())
    tariff(repo)
    plan = entities_plan(repo, story.id)
    assert (plan['ready'], plan['reason']) == (False, NO_BUDGET_LIMIT) and plan['groups']


@pytest.mark.req('MEMORY-ENTITIES')
def test_book_with_only_participant_cards_asks_only_for_participants(tmp_path):  # Review Focus 5
    repo, story, _, _ = book(tmp_path, local_role(), place=False)
    marker, catalogue, records, heads = prepared(repo, story)
    built = build_entities_context(repo, story.id, marker, catalogue, records, heads)
    assert not isinstance(built, str) and catalogue.locations == () and 'учасники' in built.user_text
    assert 'локації' not in built.user_text.split('Записи:')[1]
    assert entities_plan(repo, story.id)['ready']


@pytest.mark.req('MEMORY-ENTITIES')
def test_record_too_long_alone_is_skipped_with_the_limit_reason(tmp_path):
    long_text = 'довгий ' * 4000

    def events(n, prose_id, previous):
        return [fact(long_text if n == 2 else f'Подія сцени {n}', prose_id)]
    repo, story, scenes, _ = book(tmp_path, local_role(max_input_chars=20000), events=events)
    long_claim = next(r.claim_id for r in entity_targets(repo.context_view(story.id), repo.get_story(story.id)).records
                      if r.scene_number == 2)
    plan = entities_plan(repo, story.id)
    assert {'claim_id': long_claim, 'reason': SKIP_INPUT_LIMIT} in plan['skipped']
    assert plan['ready'] and plan['records_count'] == 3 and long_claim not in {c for g in plan['groups'] for c in g}


@pytest.mark.req('MEMORY-ENTITIES')
def test_not_ready_names_the_limit_when_no_record_fits(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role(max_input_chars=300))
    plan = entities_plan(repo, story.id)
    assert (plan['ready'], plan['reason'], plan['groups']) == (False, SKIP_INPUT_LIMIT, [])
    assert len(plan['skipped']) == 4


@pytest.mark.req('MEMORY-ENTITIES')
def test_context_carries_source_prose_for_the_rating(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    marker, catalogue, group, heads = prepared(repo, story)
    built = build_entities_context(repo, story.id, marker, catalogue, group, heads)
    assert {r.source_version_id for r in group} <= set(built.input_refs) and set(heads) <= set(built.input_refs)
    assert len(built.input_refs) == len(set(built.input_refs))
    assert built.policy_role == 'memory' and built.stage == 'memory_entities' and built.scene_id == group[0].scene_id
    assert built.settings.temperature == 0.2
    assert built.fragments['entity_claim_ids'] == __import__('json').dumps([r.claim_id for r in group])
    assert built.user_text.index('Записи:') > built.user_text.index('Каталог локацій:')
    assert 'c1: Оля' in built.user_text and 'r1 [' in built.user_text


@pytest.mark.req('MEMORY-ENTITIES')
def test_context_without_a_source_scene_leaves_the_version_out_of_the_refs(tmp_path):  # Р32
    repo, story, _, _ = book(tmp_path, local_role())
    marker, catalogue, group, heads = prepared(repo, story)
    orphan = group[0].__class__(**{**group[0].to_json(), 'scene_number': 0, 'source_version_id': 'gone-version'})
    built = build_entities_context(repo, story.id, marker, catalogue, [orphan], heads)
    assert 'gone-version' not in built.input_refs and built.scene_id == orphan.scene_id


@pytest.mark.req('MEMORY-ENTITIES')
def test_preview_route(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo, story, _, _ = book(tmp_path / 'books', local_role(), repo=app.state.repo)
    client = TestClient(app, base_url='http://127.0.0.1')
    body = client.post(f'/api/stories/{story.id}/memory-entities/preview').json()
    assert body['plan_fingerprint'] and body['ready'] is True and body['calls_bound'] == 2 * len(body['groups']) + 2


@pytest.mark.req('MEMORY-ENTITIES')
def test_unreadable_cards_are_not_an_empty_catalogue(tmp_path, monkeypatch):
    from storygen.generation.entities_plan import CARDS_UNREADABLE
    from storygen.storage import memory_entities
    repo, story, _, _ = book(tmp_path, local_role())

    def broken(view, current):
        raise ValueError('пошкоджений файл')
    monkeypatch.setattr(memory_entities, 'entity_catalogue', broken)
    plan = entities_plan(repo, story.id)
    assert plan['ready'] is False and plan['plan_fingerprint'] is None
    assert plan['reason'] == f'{CARDS_UNREADABLE}: пошкоджений файл' and plan['reason'] != NO_CATALOGUE


@pytest.mark.req('MEMORY-ENTITIES')
def test_constant_field_is_labelled_by_the_card_of_its_hero(tmp_path):
    from storygen.memory.journal import _add_event

    def events(n, prose_id, previous):
        def state(text, character, slot):
            return _add_event('character_states', text, prose_id, 'Анна йде містом.', 0, [character], slot=slot)
        return {1: [state('Маяк', 'c-ola', 'location'), state('Халат', 'c-gone', 'clothing'), state('Оля втомлена', 'c-ola', None)]}.get(n, [])
    repo, story, _, _ = book(tmp_path, local_role(), events=events)
    found = {r.text: (r.slot, r.owner) for r in entity_targets(repo.context_view(story.id), repo.get_story(story.id)).records}
    assert found == {'Маяк': ('location', 'Оля'), 'Халат': ('clothing', None), 'Оля втомлена': (None, None)}
