"""MEMORY-FACTS-S05: the preview of the pass — scope, bound, prices, fingerprint (neutral texts)."""
import re
from datetime import timedelta
from decimal import Decimal

import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.billing.models import Tariff
from storygen.billing.service import save_tariff, set_limit
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.generation import facts_context as fc
from storygen.generation import facts_plan as fp
from storygen.generation.facts_plan import facts_plan, readiness
from storygen.memory.journal import MemoryJournal
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.run_models import RunRequest
from storygen.storage.repository import Repository
from tests.characters.test_extract_plan import cloud_role, local_role
from tests.generation.test_memory_build import OPENROUTER, tariff, utcnow
from tests.link_helpers import approve_links
from tests.storage.test_memory_facts_store import layer, set_memory, set_prose

TEXT = 'Сцена {n}. Том — брат Анни.'


def set_role(repo, story, role, name='auditor'):
    save_role_settings(repo, story, name, role, repo.get_story(story).revision)


def book(tmp_path, count=3, role=None, repo=None, **story):
    """`count` scenes with prose and empty memory journals; the Auditor is `role`, a local model by default."""
    repo = repo or Repository(tmp_path)
    item = repo.create_story(StoryCreate(title='Книга', **story))
    scenes, ids = [], []
    for n in range(count):
        scene = repo.create_scene(item.id, SceneCreate(title=str(n + 1), beats='Вдома'))
        ids.append(set_prose(repo, scene, TEXT.format(n=n + 1)).id)
        set_memory(repo, scene, MemoryJournal(schema_version=3, source_prose_ids=list(ids)), list(ids))
        scenes.append(scene.id)
    approve_links(repo, item.id)
    set_role(repo, item.id, role or local_role())
    return repo, item.id, scenes


def cloud_book(tmp_path, **kwargs):
    repo, story, scenes = book(tmp_path, role=cloud_role(max_input_chars=80000), **kwargs)
    tariff(repo)
    set_limit(repo, 'story:' + story, '10', 0)
    return repo, story, scenes


@pytest.mark.req('MEMORY-FACTS')
def test_preview_of_the_whole_book(tmp_path):
    repo, story, scenes = book(tmp_path)
    plan = facts_plan(repo, story)
    assert plan['ready'], plan['reason']
    assert (plan['scenes'], plan['skipped'], plan['calls_bound']) == (scenes, [], 6)
    assert plan['model'] == {'provider': 'local', 'model': 'memory', 'effort': None}
    assert plan['measured'] == {'provider': 'anthropic', 'model': 'claude-sonnet-5-5', 'effort': 'medium'}
    assert plan['experimental'] is True and re.fullmatch('[0-9a-f]{64}', plan['plan_fingerprint'])
    shape = readiness(repo, RunRequest(story_id=story, mode='memory_facts'))
    assert shape['calls'] == 6 and shape['roles'] == {'auditor': {'provider': 'local', 'model': 'memory'}}
    assert shape['evaluator'] is None and shape['warnings'] == []


@pytest.mark.req('MEMORY-FACTS')
def test_english_book_is_not_experimental(tmp_path):
    repo, story, _ = book(tmp_path, language='en')
    assert facts_plan(repo, story)['experimental'] is False


@pytest.mark.req('MEMORY-FACTS')
def test_scope_skips_fresh_flashback_and_missing_prose(tmp_path):
    repo, story, scenes = book(tmp_path, 4)
    layer(repo, repo.get_scene(scenes[0]), rows=(('Том — брат', 'Том — брат Анни.'),))
    repo.update_scene_metadata(scenes[2], {'flashback': True}, repo.get_scene(scenes[2]).revision)
    repo.create_scene(story, SceneCreate(title='Без прози'))
    plan = facts_plan(repo, story)
    assert (plan['scenes'], plan['skipped']) == ([scenes[1], scenes[3]], [])


@pytest.mark.req('MEMORY-FACTS')
def test_stale_layer_is_in_scope(tmp_path):
    repo, story, scenes = book(tmp_path)
    for scene in scenes:
        layer(repo, repo.get_scene(scene), rows=(('Том — брат', 'Том — брат Анни.'),))
    assert facts_plan(repo, story)['reason'] == fp.NOTHING_TO_DO
    set_prose(repo, repo.get_scene(scenes[2]), 'Інша проза.')
    assert facts_plan(repo, story)['scenes'] == [scenes[2]]


@pytest.mark.req('MEMORY-FACTS')
def test_explicit_scene_runs_again_when_fresh(tmp_path):
    repo, story, scenes = book(tmp_path)
    layer(repo, repo.get_scene(scenes[1]), rows=(('Том — брат', 'Том — брат Анни.'),))
    plan = facts_plan(repo, story, scenes[1])
    assert plan['ready'] and plan['scenes'] == [scenes[1]]


@pytest.mark.req('MEMORY-FACTS')
def test_explicit_scene_that_cannot_be_read_names_the_reason(tmp_path):
    repo, story, scenes = book(tmp_path)
    repo.update_scene_metadata(scenes[2], {'flashback': True}, repo.get_scene(scenes[2]).revision)
    plan = facts_plan(repo, story, scenes[2])
    assert (plan['ready'], plan['reason'], plan['calls_bound']) == (False, fc.NOT_FOR_SCENE, 0)
    with pytest.raises(KeyError):
        facts_plan(repo, story, 'none')


@pytest.mark.req('MEMORY-FACTS')
def test_scenes_without_past_memory_are_skipped_with_the_reason(tmp_path):
    repo, story, scenes = book(tmp_path)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        scene = repo.get_scene(scenes[1])
        repo._save_scene(db, scene.model_copy(update={'heads': {'prose': scene.heads['prose']}}))
    plan = facts_plan(repo, story)
    assert plan['ready'] and plan['scenes'] == scenes[:2]
    assert plan['skipped'] == [{'scene_id': scenes[2], 'reason': fc.NO_PAST}]


@pytest.mark.req('MEMORY-FACTS')
def test_bible_and_missing_role(tmp_path):
    repo, story, scenes = book(tmp_path)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story).model_copy(update={'series_id': story, 'series_bible': True}))
    assert (facts_plan(repo, story)['ready'], facts_plan(repo, story)['reason']) == (False, fc.NOT_FOR_SCENE)
    plain = repo.create_story(StoryCreate(title='Без ролей'))
    plan = facts_plan(repo, plain.id)
    assert (plan['ready'], plan['reason'], plan['plan_fingerprint']) == (False, fc.NO_AUDITOR, None)


@pytest.mark.req('MEMORY-FACTS')
def test_bound_and_prices(tmp_path):
    repo, story, scenes = cloud_book(tmp_path)
    plan = facts_plan(repo, story)
    assert plan['ready'], plan['reason']
    # 1 $/M in and 2 $/M out: 40 000 tokens of input and the role's 1 000 of output.
    assert plan['cost']['per_call_usd'] == '0.0420' and plan['cost']['total_usd'] == '0.2520' and plan['calls_bound'] == 6
    assert Decimal('0') < Decimal(plan['cost']['typical_usd']) < Decimal(plan['cost']['total_usd'])


@pytest.mark.req('MEMORY-FACTS')
def test_typical_price_follows_the_size_of_the_requests(tmp_path):
    repo, story, scenes = cloud_book(tmp_path)
    settings = fc.resolve_facts_model({'auditor': cloud_role()})
    cost = fp._cost(repo, settings, [2_400_000], 2)
    assert cost['typical_usd'] == '1.0020'  # 1 000 000 tokens in, 1 000 of 1 200 out: the role's own limit wins


@pytest.mark.req('MEMORY-FACTS')
def test_no_tariff_is_a_reason_not_a_refusal(tmp_path):
    repo, story, scenes = book(tmp_path, role=cloud_role(max_input_chars=80000))
    set_limit(repo, 'story:' + story, '10', 0)
    plan = facts_plan(repo, story)
    assert plan['ready'] and plan['cost']['total_usd'] is None and plan['cost']['reason']


@pytest.mark.req('MEMORY-FACTS')
def test_local_has_no_usd(tmp_path):
    repo, story, _ = book(tmp_path)
    assert facts_plan(repo, story)['cost'] == {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}


@pytest.mark.req('MEMORY-FACTS')
def test_cloud_without_limit_is_refused(tmp_path):
    repo, story, _ = book(tmp_path, role=cloud_role(max_input_chars=80000))
    tariff(repo)
    plan = facts_plan(repo, story)
    assert (plan['ready'], plan['reason']) == (False, NO_BUDGET_LIMIT) and plan['scenes']


@pytest.mark.req('MEMORY-FACTS')
def test_policy_block_names_the_auditor(tmp_path):
    repo, story, _ = cloud_book(tmp_path, content_rating=ContentRating(sexual=0, violence=2, themes=0))
    plan = facts_plan(repo, story)
    assert plan['ready'] is False and 'Ревізор' in plan['reason'] and plan['scenes']


def change_prose(repo, story, scenes):
    set_prose(repo, repo.get_scene(scenes[2]), 'Інша проза.')


def change_model(repo, story, scenes):
    role = cloud_role(max_input_chars=80000)
    set_role(repo, story, role.model_copy(update={'provider': ProviderSettings(provider='openrouter', model='other')}))


def change_limits(repo, story, scenes):
    set_role(repo, story, cloud_role(max_input_chars=90000))


def change_effort(repo, story, scenes):
    fp.pass_effort = lambda settings: 'high'


def change_tariff(repo, story, scenes):
    save_tariff(repo, Tariff(provider='openrouter', model='cloud-model', base_url=OPENROUTER, input_per_million='5',
                             output_per_million='2', source='test tariff', kind='manual',
                             expires_at=(utcnow() + timedelta(days=1)).isoformat()))


def change_budget(repo, story, scenes):
    set_limit(repo, 'story:' + story, '20', 1)


@pytest.mark.parametrize('change', [change_prose, change_model, change_limits, change_effort, change_tariff, change_budget])
@pytest.mark.req('MEMORY-FACTS')
def test_fingerprint_changes_with_its_inputs(tmp_path, change, monkeypatch):
    monkeypatch.setattr(fp, 'pass_effort', fp.pass_effort)
    repo, story, scenes = cloud_book(tmp_path)
    before = facts_plan(repo, story)['plan_fingerprint']
    assert facts_plan(repo, story)['plan_fingerprint'] == before
    change(repo, story, scenes)
    assert facts_plan(repo, story)['plan_fingerprint'] != before


@pytest.mark.req('MEMORY-FACTS')
def test_fingerprint_ignores_the_rest_of_the_book(tmp_path):
    repo, story, scenes = book(tmp_path)
    before = facts_plan(repo, story)['plan_fingerprint']
    repo.update_scene_metadata(scenes[1], {'title': 'Нова назва'}, repo.get_scene(scenes[1]).revision)
    assert facts_plan(repo, story)['plan_fingerprint'] == before


@pytest.mark.req('MEMORY-FACTS')
def test_preview_writes_nothing(tmp_path):
    repo, story, _ = book(tmp_path)

    def dump():
        with repo.db.connection() as db:
            return list(db.iterdump())
    before = dump()
    facts_plan(repo, story)
    assert dump() == before


@pytest.mark.req('MEMORY-FACTS')
def test_queue_preview_is_the_plan(tmp_path):
    from storygen.generation.readiness import preview
    repo, story, _ = book(tmp_path)
    assert preview(repo, RunRequest(story_id=story, mode='memory_facts'))['plan_fingerprint'] == facts_plan(repo, story)['plan_fingerprint']


@pytest.mark.req('MEMORY-FACTS')
def test_small_window_names_the_role_limit(tmp_path):
    repo, story, scenes = book(tmp_path, role=RoleSettings(provider=ProviderSettings(model='m'), context_tokens=4096, max_output_tokens=2048))
    plan = facts_plan(repo, story)
    assert plan['ready'] is False and len(plan['skipped']) == 3 and '4096' in plan['reason'] and 'вікно моделі' in plan['reason']
