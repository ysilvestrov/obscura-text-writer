"""TYPICAL-COST: every preview expects its own stages and calls, and no plan the author agreed to depends on the history.

`cent_calls` gives a stage a history of 10 000 tokens in and none out, so at $1/M each expected call is one cent and the
typical sum counts the calls. The bound of a call is $0.0823 at least."""
import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.billing.service import set_limit
from storygen.characters.extract_plan import extract_plan
from storygen.evaluation.models import EvaluatorConfig
from storygen.evaluation.story_adapter import EvaluationSettings, save_evaluation_settings
from storygen.generation.copyedit_review import copyedit_preview
from storygen.generation.draft_chain_plan import chain_plan
from storygen.generation.entities_plan import entities_plan
from storygen.generation.link_fix import fix_plan
from storygen.generation.memory_build import memory_cost
from storygen.generation.readiness import pending_preview, preview
from storygen.generation.setting_plan import compare_plan, setting_plan
from storygen.providers.models import ClassificationSettings, ProviderSettings, RoleSettings
from storygen.run_models import RunRequest
from tests.application import test_link_fix_prose as fix
from tests.billing.paid_calls import cent_calls
from tests.generation import test_edit_classification as classification
from tests.generation import test_entities_plan as entities
from tests.generation import test_outline_batch as outline
from tests.generation import test_place_compare_run as compare
from tests.generation import test_place_setting_run as setting
from tests.generation.draft_chain_fixtures import Book, role as chain_role
from tests.generation.test_audit_cost import auditor, scene_request, tariff, unchecked_scene
from tests.generation.test_location_context import setup as places_book
from tests.generation.test_memory_build import cloud_role, written_book
from tests.generation.test_readiness_resume_cost import big, briefed, drafted, prosed, roles, stored_run, task

CLOUD = ProviderSettings(provider='openrouter', model='cloud-model')
MAIN = ('brief', 'draft', 'edit', 'memory')
WORDS = 'слово ' * 600


def limit(repo, story):
    set_limit(repo, 'story:' + story.id, '100', 0)


def one_scene(tmp_path, count=1):
    repo, story, scenes, _, _ = outline.book(tmp_path, count)
    tariff(repo)
    roles(repo, story)
    limit(repo, story)
    return repo, story, scenes


@pytest.mark.req('TYPICAL-COST')
@pytest.mark.parametrize('stage', MAIN)
def test_a_stage_run_expects_its_one_call_and_no_retry(tmp_path, stage):
    repo, story, (scene,) = one_scene(tmp_path)
    cent_calls(repo, story.id, stage)
    result = preview(repo, RunRequest(story_id=story.id, scene_id=scene.id, mode='stage', stage=stage))
    assert (result['calls'], result['cost']['typical_usd']) == (2, '0.01')


@pytest.mark.req('TYPICAL-COST')
@pytest.mark.parametrize('fields, typical', [
    ({}, '0.04'), ({'edit_workflow': 'loop', 'edit_pass_limit': 5}, '0.06'), ({'edit_workflow': 'loop', 'edit_pass_limit': 2}, '0.05')],
    ids=['single', 'five-passes', 'two-passes'])
def test_a_scene_run_expects_its_stages_and_three_passes_of_the_editor(tmp_path, fields, typical):
    repo, story, (scene,) = one_scene(tmp_path)
    cent_calls(repo, story.id, *MAIN)
    assert preview(repo, RunRequest(story_id=story.id, scene_id=scene.id, mode='scene', **fields))['cost']['typical_usd'] == typical


@pytest.mark.req('TYPICAL-COST')
def test_a_scene_with_places_expects_its_setting_and_the_comparison(tmp_path):
    repo, story, living, _ = places_book(tmp_path)
    tariff(repo)
    roles(repo, story)
    cent_calls(repo, story.id, *MAIN, 'place_setting', 'place_compare')
    assert preview(repo, RunRequest(story_id=story.id, scene_id=living.id, mode='scene'))['cost']['typical_usd'] == '0.06'


@pytest.mark.req('TYPICAL-COST')
def test_a_batch_expects_the_stages_of_every_scene(tmp_path):
    repo, story, scenes = one_scene(tmp_path, 3)
    cent_calls(repo, story.id, *MAIN)
    assert preview(repo, RunRequest(story_id=story.id, scene_id=scenes[1].id, mode='remaining'))['cost']['typical_usd'] == '0.08'


@pytest.mark.req('TYPICAL-COST')
def test_a_resumed_scene_expects_the_tasks_left(tmp_path):
    repo, story, (scene,) = one_scene(tmp_path)
    prosed(repo, scene)
    briefed(repo, scene)
    drafted(repo, scene)
    cent_calls(repo, story.id, *MAIN)
    single = stored_run(repo, story, RunRequest(story_id=story.id, scene_id=scene.id, mode='scene'),
                        [task(stage, scene) for stage in MAIN], 2)
    assert pending_preview(repo, single)['cost']['typical_usd'] == '0.02'


@pytest.mark.req('TYPICAL-COST')
def test_a_resumed_editor_loop_expects_three_passes(tmp_path):
    repo, story, (scene,) = one_scene(tmp_path)
    prosed(repo, scene)
    briefed(repo, scene)
    drafted(repo, scene)
    cent_calls(repo, story.id, *MAIN)
    loop = stored_run(repo, story, RunRequest(story_id=story.id, scene_id=scene.id, mode='scene', edit_workflow='loop', edit_pass_limit=5),
                      [task('edit', scene, editor_loop=True), task('memory', scene)], 0)
    assert pending_preview(repo, loop)['cost']['typical_usd'] == '0.04'


@pytest.mark.req('TYPICAL-COST')
def test_a_plan_without_a_history_shows_the_table(tmp_path):
    repo, story, (scene,) = one_scene(tmp_path)
    # the role allows 1000 tokens out: brief 16900 + 2 * 750, draft 17600 + 2 * 1000, edit 4400 + 2 * 1000, memory 8500 + 2 * 1000:
    # 18400 + 19600 + 6400 + 10500 = 54900, $0.0549
    assert preview(repo, RunRequest(story_id=story.id, scene_id=scene.id, mode='scene'))['cost']['typical_usd'] == '0.06'


@pytest.mark.req('TYPICAL-COST')
def test_prepare_expects_one_call(tmp_path):
    repo, story, _ = one_scene(tmp_path)
    cent_calls(repo, story.id, 'prepare')
    assert preview(repo, RunRequest(story_id=story.id, mode='prepare'))['cost']['typical_usd'] == '0.01'


@pytest.mark.req('TYPICAL-COST')
def test_a_memory_build_expects_one_call_of_each_kind(tmp_path):
    repo, story, _ = one_scene(tmp_path)
    cent_calls(repo, story.id, 'memory', 'place_setting', 'place_compare')
    cost = memory_cost(repo, big(), [10, 20, 30], 2, 1)
    assert (cost['calls'], cost['typical_usd']) == (9, '0.06')


@pytest.mark.req('TYPICAL-COST')
def test_a_check_of_links_expects_each_link_once(tmp_path):
    repo, story, (scene,) = unchecked_scene(tmp_path)
    auditor(repo, story, provider=CLOUD, max_input_chars=20_000, max_output_tokens=1000)
    tariff(repo)
    # the table: the prose 7300 + 2 * 80 and the memory 6700 + 2 * 130, $0.01442
    result = preview(repo, scene_request(story, scene))
    assert (result['calls'], result['cost']['typical_usd']) == (2, '0.02')
    cent_calls(repo, story.id, *[f'audit_{link["link"]}' for link in result['links']], model='cloud-model')
    assert preview(repo, scene_request(story, scene))['cost']['typical_usd'] == '0.02'


@pytest.mark.req('TYPICAL-COST')
def test_a_rewrite_by_comments_expects_one_call(tmp_path):
    repo, story, scene, _ = fix.story_of(tmp_path)
    save_role_settings(repo, story.id, 'writer', big(), repo.get_story(story.id).revision)
    tariff(repo)
    limit(repo, story)
    run = fix.start(repo, scene)
    cent_calls(repo, story.id, 'rewrite')
    assert preview(repo, run.request)['cost']['typical_usd'] == '0.01'


@pytest.mark.req('TYPICAL-COST')
def test_a_classification_has_a_typical_sum_only_from_its_history(tmp_path):
    repo, scene, attempt = classification.fixture(tmp_path)
    story = repo.get_story(scene.story_id)
    save_role_settings(repo, story.id, 'editor', RoleSettings(provider=ProviderSettings(model='writer-fake'), edit_mode='diff',
        classification=ClassificationSettings(provider=CLOUD)), story.revision)
    tariff(repo)
    limit(repo, story)
    request = RunRequest(story_id=story.id, scene_id=scene.id, mode='classify', proposal_attempt_id=attempt.id,
                         proposal_fingerprint=copyedit_preview(repo, scene.id, attempt.id)['proposal_fingerprint'])
    before = preview(repo, request)['cost']['typical_usd']
    cent_calls(repo, story.id, 'classify')
    assert (before, preview(repo, request)['cost']['typical_usd']) == (None, '0.01')


@pytest.mark.req('TYPICAL-COST')
def test_a_scene_with_an_evaluator_has_a_typical_sum_only_from_its_history(tmp_path):
    repo, story, (scene,) = one_scene(tmp_path)
    save_evaluation_settings(repo, story.id, EvaluationSettings(config=EvaluatorConfig(
        provider='openrouter', model='cloud-model', max_input_chars=20_000, max_output_tokens=1000)))
    cent_calls(repo, story.id, *MAIN)
    request = RunRequest(story_id=story.id, scene_id=scene.id, mode='scene')
    before = preview(repo, request)['cost']['typical_usd']
    cent_calls(repo, story.id, 'evaluate')
    assert (before, preview(repo, request)['cost']['typical_usd']) == (None, '0.05')


# --- a changed history is not a changed plan

def extract_book(tmp_path):
    repo, story, _ = written_book(tmp_path, [WORDS] * 3, memory_role=cloud_role(20_000))
    tariff(repo)
    limit(repo, story)
    return repo, 'character_extract', lambda: extract_plan(repo, story.id, 1000), '0.03'


def entities_book(tmp_path):
    repo, story, _, _ = entities.book(tmp_path, cloud_role(20_000))
    tariff(repo)
    limit(repo, story)
    return repo, 'memory_entities', lambda: entities_plan(repo, story.id), '0.01'


def setting_book(tmp_path):
    repo, story, _ = setting.three(tmp_path, cloud_role(20_000))
    tariff(repo)
    limit(repo, story)
    return repo, 'place_setting', lambda: setting_plan(repo, story.id), '0.03'  # two cents and two comparisons of the table, $0.00712


def compare_book(tmp_path):
    repo, story, _ = compare.waiting(tmp_path, 1, cloud_role(20_000))
    tariff(repo)
    limit(repo, story)
    return repo, 'place_compare', lambda: compare_plan(repo, story.id), '0.02'


def memory_book(tmp_path):
    repo, story, scenes = written_book(tmp_path, ['Перша.', 'Друга.'], memory_role=cloud_role(20_000))
    tariff(repo)
    limit(repo, story)
    return repo, 'memory', lambda: preview(repo, RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='rebuild_memory')), '0.02'


def chain_book(tmp_path):
    book = Book(tmp_path)
    for name in ('writer', 'editor', 'literary'):
        chain_role(book.repo, book.story.id, name, provider=CLOUD)
    tariff(book.repo)
    limit(book.repo, book.story)
    # the draft 1 cent; three passes 3 * (4400 + 2 * 2200), the review 23300 + 2 * 8000, the rewrite 29000 + 2 * 8000: $0.1207
    return book.repo, 'draft', lambda: chain_plan(book.worker, book.scene.id), '0.13'


def fix_book(tmp_path):
    repo, story, scene, _ = fix.story_of(tmp_path)
    save_role_settings(repo, story.id, 'writer', big(), repo.get_story(story.id).revision)
    tariff(repo)
    limit(repo, story)
    return repo, 'rewrite', lambda: fix_plan(repo, scene.id, 'prose'), '0.01'


@pytest.mark.req('TYPICAL-COST')
@pytest.mark.parametrize('book', [extract_book, entities_book, setting_book, compare_book, memory_book, chain_book, fix_book],
                         ids=['extract', 'entities', 'setting', 'compare', 'memory', 'chain', 'fix'])
def test_new_calls_change_the_typical_sum_and_not_the_plan(tmp_path, book):
    repo, stage, plan, typical = book(tmp_path)
    before = plan()
    cent_calls(repo, repo.list_stories()[0].id, stage)
    after = plan()
    assert after['cost']['typical_usd'] == typical
    assert before['cost']['typical_usd'] != typical
    assert after['plan_fingerprint'] == before['plan_fingerprint']
