"""FACT-CHECK-S05: the preview of the check — scope, bound, prices, fingerprint (neutral texts)."""
import json
import re
from datetime import timedelta

import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.billing.models import Tariff
from storygen.billing.service import save_tariff, set_limit
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.domain import ContentRating, SceneCreate
from storygen.factcheck.models import Tag
from storygen.factcheck.prompts import prompt_id
from storygen.generation import fact_check_context, fact_check_plan as fp
from storygen.generation.facts_context import NO_AUDITOR
from storygen.generation.fact_check_plan import fact_check_plan, readiness
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.run_models import RunRequest
from storygen.storage import fact_check as rows
from tests.generation.test_fact_check_view import checked
from tests.generation.test_facts_plan import book as plain_book
from tests.generation.test_memory_build import OPENROUTER, utcnow
from tests.storage.test_memory_facts_store import layer, set_prose

BIG = dict(context_tokens=262144, max_input_chars=400000)


def role(provider='local', model='memory', **update):
    return RoleSettings(provider=ProviderSettings(provider=provider, model=model, response_mode='json_schema'),
                        **{**BIG, 'max_output_tokens': 32000, **update})


def set_roles(repo, story, **roles):
    for name, item in roles.items():
        save_role_settings(repo, story, name, item, repo.get_story(story).revision)


def tariff(repo, model='cloud-model', price='1'):
    save_tariff(repo, Tariff(provider='openrouter', model=model, base_url=OPENROUTER, input_per_million=price, output_per_million='2',
                             source='test tariff', kind='manual', expires_at=(utcnow() + timedelta(days=1)).isoformat()))


def book(tmp_path, count=3, facts=True, memory=None, auditor=None, **kwargs):
    """`count` scenes, each with one stable fact of its own layer."""
    repo, story, scenes = plain_book(tmp_path, count, **kwargs)
    set_roles(repo, story, memory=memory or role(), auditor=auditor or role())
    if facts:
        for n, id in enumerate(scenes):
            layer(repo, repo.get_scene(id), rows=[(f'Факт {n}', 'Том — брат Анни.')])
    return repo, story, scenes


def cloud_book(tmp_path, **kwargs):
    repo, story, scenes = book(tmp_path, memory=role('openrouter', 'cloud-model'), auditor=role('openrouter', 'judge-model'), **kwargs)
    tariff(repo)
    tariff(repo, 'judge-model')
    set_limit(repo, 'story:' + story, '10', 0)
    return repo, story, scenes


@pytest.mark.req('FACT-CHECK')
def test_preview_of_the_whole_book(tmp_path):
    repo, story, scenes = book(tmp_path)
    plan = fact_check_plan(repo, story)
    assert plan['ready'], plan['reason']
    assert (plan['scenes'], plan['skipped'], plan['untagged'], plan['prompt_json'], plan['experimental']) == (scenes, [], 3, False, True)
    assert plan['models']['arbiter'] == {'provider': 'local', 'model': 'memory', 'effort': None} and set(plan['models']) == {
        'tags', 'canon', 'arbiter', 'judge'}
    assert re.fullmatch('[0-9a-f]{64}', plan['plan_fingerprint']) and plan['limits_hint'] == []
    shape = readiness(repo, RunRequest(story_id=story, mode='fact_check'))
    assert shape['calls'] == plan['calls_bound'] and set(shape['roles']) == {'memory', 'auditor'}


@pytest.mark.parametrize('untagged, tagging', [(0, 0), (1, 6), (100, 6), (101, 10)])
@pytest.mark.req('FACT-CHECK')
def test_bound_is_exact(tmp_path, untagged, tagging, monkeypatch):
    repo, story, scenes = book(tmp_path)
    monkeypatch.setattr(fp, 'untagged_keys', lambda *_: ['k'] * untagged)
    plan = fact_check_plan(repo, story)
    assert plan['calls_bound'] == tagging + 2 + 42 and plan['untagged'] == untagged


@pytest.mark.req('FACT-CHECK')
def test_tagged_records_are_not_counted(tmp_path):
    repo, story, scenes = book(tmp_path)
    view = repo.context_view(story)
    from storygen.generation.fact_check_input import story_inputs
    keys = list(fp.story_records(story_inputs(view)))
    rows.save_tags(repo, story, {keys[0]: Tag((), 'other')}, 'memory', prompt_id('fact_tags', 'uk'))
    assert fact_check_plan(repo, story)['untagged'] == 2
    rows.save_tags(repo, story, {keys[1]: Tag((), 'other')}, 'another', prompt_id('fact_tags', 'uk'))
    assert fact_check_plan(repo, story)['untagged'] == 2


@pytest.mark.req('FACT-CHECK')
def test_bound_price_sums_stages_and_role_limits_win(tmp_path):
    repo, story, scenes = cloud_book(tmp_path)
    # tokens: tags 6 x (12000, 20000), canon 2 x (16000, 16000), arbiter 36 x (16000, 8000), judge 6 x (24000, 4000); $1 and $2 per 1M
    assert fact_check_plan(repo, story)['cost']['total_usd'] == '1.7520'
    set_roles(repo, story, auditor=role('openrouter', 'judge-model', max_output_tokens=1000))
    assert fact_check_plan(repo, story)['cost']['total_usd'] == '1.7160'


@pytest.mark.req('FACT-CHECK')
def test_typical_price_uses_measured_medians(tmp_path):
    repo, story, scenes = cloud_book(tmp_path)
    # tags (6750 + 22000) + canon (2600 + 6600) + 9 x (9000 + 2200) + 1.8 x (5600 + 340) = 149 442 millionths
    assert fact_check_plan(repo, story)['cost']['typical_usd'] == '0.1495'


@pytest.mark.req('FACT-CHECK')
def test_two_local_models_have_no_usd(tmp_path):
    repo, story, _ = book(tmp_path)
    assert fact_check_plan(repo, story)['cost'] == {'total_usd': None, 'typical_usd': None, 'reason': None}


@pytest.mark.req('FACT-CHECK')
def test_one_local_model_costs_nothing(tmp_path):
    repo, story, scenes = book(tmp_path, auditor=role('openrouter', 'judge-model'))
    tariff(repo, 'judge-model')
    set_limit(repo, 'story:' + story, '10', 0)
    assert fact_check_plan(repo, story)['cost']['total_usd'] == '0.1920'


@pytest.mark.req('FACT-CHECK')
def test_one_missing_tariff_has_reason(tmp_path):
    repo, story, _ = book(tmp_path, memory=role('openrouter', 'cloud-model'), auditor=role('openrouter', 'judge-model'))
    tariff(repo)
    set_limit(repo, 'story:' + story, '10', 0)
    plan = fact_check_plan(repo, story)
    assert plan['ready'] and plan['cost']['total_usd'] is None and plan['cost']['reason']


@pytest.mark.parametrize('cloud', ['memory', 'auditor'])
@pytest.mark.req('FACT-CHECK')
def test_budget_limit_required_if_any_role_is_cloud(tmp_path, cloud):
    repo, story, _ = book(tmp_path, **{cloud: role('openrouter', 'cloud-model')})
    plan = fact_check_plan(repo, story)
    assert (plan['ready'], plan['reason']) == (False, NO_BUDGET_LIMIT)


@pytest.mark.parametrize('cloud, name', [('memory', 'Архіваріус'), ('auditor', 'Ревізор')])
@pytest.mark.req('FACT-CHECK')
def test_consent_and_refusal_checked_for_both_roles(tmp_path, cloud, name):
    repo, story, scenes = book(tmp_path, content_rating=ContentRating(sexual=0, violence=2, themes=0), **{cloud: role('openrouter', 'cloud-model')})
    set_limit(repo, 'story:' + story, '10', 0)
    plan = fact_check_plan(repo, story)
    assert plan['ready'] is False and name in plan['reason']


@pytest.mark.req('FACT-CHECK')
def test_missing_roles(tmp_path):
    repo, story, _ = plain_book(tmp_path)
    assert fact_check_plan(repo, story)['reason'] == fp.NO_MEMORY_ROLE
    set_roles(repo, story, memory=role(), auditor=role(model=' '))
    assert fact_check_plan(repo, story)['reason'] == NO_AUDITOR


@pytest.mark.req('FACT-CHECK')
def test_small_role_window_names_the_limit(tmp_path):
    repo, story, _ = book(tmp_path, memory=role(context_tokens=8192, max_output_tokens=2048, max_input_chars=20000))
    plan = fact_check_plan(repo, story)
    assert plan['ready'] and {(r['role'], r['kind'], r['need'], r['have']) for r in plan['limits_hint']} == {
        ('memory', 'context', 38400 + 2048, 8192), ('memory', 'chars', 38400, 20000), ('memory', 'output', 11000, 2048)}


@pytest.mark.req('FACT-CHECK')
def test_prompt_json_role_is_told(tmp_path):
    repo, story, _ = book(tmp_path, auditor=RoleSettings(provider=ProviderSettings(model='m'), **BIG))
    assert fact_check_plan(repo, story)['prompt_json'] is True


@pytest.mark.req('FACT-CHECK')
def test_named_scene_and_scope(tmp_path):
    repo, story, scenes = book(tmp_path)
    repo.update_scene_metadata(scenes[2], {'flashback': True}, repo.get_scene(scenes[2]).revision)
    bare = repo.create_scene(story, SceneCreate(title='Без прози'))
    assert fact_check_plan(repo, story)['scenes'] == scenes[:2]
    assert fact_check_plan(repo, story, scenes[1])['calls_bound'] == 6 + 2 + 14
    for id, reason in ((scenes[2], fp.NOT_FOR_SCENE), (bare.id, fp.NO_PROSE)):
        plan = fact_check_plan(repo, story, id)
        assert (plan['ready'], plan['reason'], plan['skipped'], plan['calls_bound']) == (False, reason, [{'scene_id': id, 'reason': reason}], 0)
    with pytest.raises(KeyError):
        fact_check_plan(repo, story, 'none')


@pytest.mark.req('FACT-CHECK')
def test_book_without_prose(tmp_path):
    repo, story, _ = book(tmp_path, count=0)
    assert fact_check_plan(repo, story)['reason'] == fp.NO_SCENES


def change_prose(repo, story, scenes):
    set_prose(repo, repo.get_scene(scenes[2]), 'Інша проза.')


def change_memory(repo, story, scenes):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        scene = repo.get_scene(scenes[2])
        repo._save_scene(db, scene.model_copy(update={'heads': {'prose': scene.heads['prose']}}))


def change_layer(repo, story, scenes):
    layer(repo, repo.get_scene(scenes[0]), rows=[('Факт 0', 'Том — брат Анни.')])


def change_removed(repo, story, scenes):
    from storygen.storage.memory_facts import scene_facts, set_fact_removed
    view = repo.context_view(story)
    event = scene_facts(view, view.peek_scene(scenes[0])).events[0]
    set_fact_removed(repo, story, scenes[0], event.claim_id, True, repo.get_story(story).revision)


def change_model(repo, story, scenes):
    set_roles(repo, story, auditor=role('openrouter', 'other'))


def change_effort(repo, story, scenes):
    provider = ProviderSettings(provider='openrouter', model='cloud-model', response_mode='json_schema', openrouter_reasoning_effort='high')
    set_roles(repo, story, memory=role().model_copy(update={'provider': provider}))


def change_limit(repo, story, scenes):
    set_roles(repo, story, memory=role('openrouter', 'cloud-model', max_input_chars=390000))


def change_tariff(repo, story, scenes):
    tariff(repo, 'judge-model', '5')


def change_budget(repo, story, scenes):
    set_limit(repo, 'story:' + story, '20', 1)


CHANGES = [change_prose, change_memory, change_layer, change_removed, change_model, change_effort, change_limit, change_tariff, change_budget]


@pytest.mark.parametrize('change', CHANGES)
@pytest.mark.req('FACT-CHECK')
def test_fingerprint_changes_with(tmp_path, change):
    repo, story, scenes = cloud_book(tmp_path)
    before = fact_check_plan(repo, story)['plan_fingerprint']
    assert fact_check_plan(repo, story)['plan_fingerprint'] == before
    change(repo, story, scenes)
    assert fact_check_plan(repo, story)['plan_fingerprint'] != before


@pytest.mark.req('FACT-CHECK')
def test_fingerprint_changes_with_again(tmp_path):
    repo, story, _ = book(tmp_path)
    assert fact_check_plan(repo, story, again=True)['plan_fingerprint'] != fact_check_plan(repo, story)['plan_fingerprint']


@pytest.mark.req('FACT-CHECK')
def test_fingerprint_ignores_threshold_and_dismissals(tmp_path):
    repo, story, s1, s2, (key,) = checked(tmp_path, 90)
    set_roles(repo, story, memory=role(), auditor=role())
    before = fact_check_plan(repo, story)['plan_fingerprint']
    repo.update_fact_threshold(story, 50, repo.get_story(story).revision)
    rows.set_dismissed(repo, story, key, True)
    assert fact_check_plan(repo, story)['plan_fingerprint'] == before


@pytest.mark.req('FACT-CHECK')
def test_warning_counts(tmp_path):
    repo, story, scenes = book(tmp_path, facts=False)
    layer(repo, repo.get_scene(scenes[0]), rows=[('Факт', 'Том — брат Анни.')])
    assert fact_check_plan(repo, story)['warning'] == {'scenes': 3, 'scenes_without_facts': 2, 'stale_facts': 0, 'series_start': False}
    assert fact_check_plan(repo, story, scenes[1])['warning']['scenes_without_facts'] == 1


@pytest.mark.req('FACT-CHECK')
def test_preview_builds_no_request_and_writes_nothing(tmp_path, monkeypatch):
    repo, story, _ = book(tmp_path)

    def dump():
        with repo.db.connection() as db:
            return list(db.iterdump())
    before = dump()
    monkeypatch.setattr(fact_check_context, 'build_fact_context', None)
    fact_check_plan(repo, story)
    assert dump() == before


@pytest.mark.req('FACT-CHECK')
def test_queue_preview_is_the_plan(tmp_path):
    from storygen.generation.readiness import preview
    repo, story, _ = book(tmp_path)
    assert preview(repo, RunRequest(story_id=story, mode='fact_check'))['plan_fingerprint'] == fact_check_plan(repo, story)['plan_fingerprint']


@pytest.mark.req('FACT-CHECK')
def test_resume_prices_what_is_left(tmp_path):
    repo, story, scenes = cloud_book(tmp_path)
    request = RunRequest(story_id=story, mode='fact_check')
    prices = {'fact_tags': 9, 'fact_canon': 8, 'fact_arbiter': 50_000_000, 'fact_judge': 60_000_000}
    checkpoint = {'phase': 'arbiter', 'pending': scenes[2:], 'calls': 30, 'calls_bound': 50, 'per_call_nanos': prices}
    found = readiness(repo, request, checkpoint=checkpoint)
    assert (found['calls'], found['scenes'], found['cost']['total_usd']) == (20, scenes[2:], '1.2000')


@pytest.mark.req('FACT-CHECK')
def test_other_runs_payload_has_no_new_keys():
    dump = json.loads(RunRequest(story_id='s', mode='prepare').model_dump_json())
    assert not {'fact_check_plan_fingerprint', 'fact_check_again'} & dump.keys()
    for bad in ({'fact_check_plan_fingerprint': 'a' * 64}, {'fact_check_again': True}):
        with pytest.raises(ValueError):
            RunRequest(story_id='s', mode='prepare', **bad)
    request = RunRequest(story_id='s', mode='fact_check', fact_check_plan_fingerprint='a' * 64, fact_check_again=True)
    assert RunRequest.model_validate_json(request.model_dump_json()) == request


@pytest.mark.req('FACT-CHECK')
def test_small_role_output_names_the_limit(tmp_path):
    repo, story, _ = book(tmp_path, memory=role(max_output_tokens=2048))
    assert fact_check_plan(repo, story)['limits_hint'] == [{'role': 'memory', 'kind': 'output', 'need': 11000, 'have': 2048}]


@pytest.mark.req('FACT-CHECK')
def test_resume_prices_the_dearer_of_the_old_and_the_new_model(tmp_path):
    repo, story, scenes = cloud_book(tmp_path)
    request = RunRequest(story_id=story, mode='fact_check')
    prices = dict.fromkeys(('fact_tags', 'fact_canon', 'fact_arbiter', 'fact_judge'), 1)
    checkpoint = {'phase': 'arbiter', 'pending': scenes[2:], 'calls': 30, 'calls_bound': 50, 'per_call_nanos': prices}
    tariff(repo, 'cloud-model', '50')
    assert readiness(repo, request, checkpoint=checkpoint)['cost']['total_usd'] == '16.3200'  # 20 x (16000 x 50 + 8000 x 2)
    checkpoint['per_call_nanos'] = dict.fromkeys(prices)  # local models at start, a cloud model without a price now
    set_roles(repo, story, memory=role('openrouter', 'unpriced'))
    cost = readiness(repo, request, checkpoint=checkpoint)['cost']
    assert cost['total_usd'] is None and cost['reason']
