"""BUDGET-001 (design 2026-12-20 resume-cost, §2): the first preview of a stage, scene or batch run and of the
single-call runs carries the upper bound `cost` of the calls it plans, each at the limits of the model it is sent to, and
of one automatic retry per target at its dearest stage of the main loop (RUN-AUTO-RETRY).

Tariff $1/M input, $2/M output. One call of role limits 1000 chars / N output tokens costs
(1000*4+256) * $1/M + N * $2/M = $0.004256 + N * $0.000002."""
import json
from datetime import timedelta

import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.billing.models import Tariff, utcnow
from storygen.billing.service import save_tariff, set_limit
from storygen.domain import ContentRating
from storygen.evaluation.models import EvaluatorConfig
from storygen.evaluation.story_adapter import EvaluationSettings, save_evaluation_settings
from storygen.generation.audit_cost import NO_PRICE, agreed_cost
from storygen.generation.readiness import preview
from storygen.providers.models import ProviderSettings, RoleSettings, RoleVariant
from storygen.rating.guard import UNSET
from storygen.run_models import RunRequest
from tests.generation import test_outline_batch as outline
from tests.generation.test_location_context import setup as places_book

OPENROUTER = 'https://openrouter.ai/api/v1'
# one stage call and its possible retry: 2 * (0.004256 + 1000 * 0.000002) = 2 * 0.006256 = 0.012512
CALL_AND_RETRY = {'per_call_usd': '0.0063', 'total_usd': '0.0126', 'reason': None}


def cloud(model='cloud-model', output=1000, **extra):
    return RoleSettings(provider=ProviderSettings(provider='openrouter', model=model), max_input_chars=1000,
                        max_output_tokens=output, **extra)


def price(repo, model='cloud-model'):
    return save_tariff(repo, Tariff(provider='openrouter', model=model, base_url=OPENROUTER, input_per_million='1',
                                    output_per_million='2', source='test tariff', kind='manual',
                                    expires_at=(utcnow() + timedelta(days=1)).isoformat()))


def roles(repo, story, **by_name):
    """Every role on one cloud model unless `by_name` gives its own settings."""
    for name in ['planner', 'writer', 'editor', 'memory']:
        save_role_settings(repo, story.id, name, by_name.get(name, cloud()), repo.get_story(story.id).revision)


def request(story, scene, **fields):
    return RunRequest(story_id=story.id, scene_id=scene.id, **fields)


def test_memory_stage_prices_its_call_and_its_retry(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story)
    result = preview(repo, request(story, scenes[0], mode='stage', stage='memory'))
    assert (result['calls'], agreed_cost(result['cost'])) == (2, CALL_AND_RETRY)


def test_scene_prices_each_stage_at_its_own_role_and_the_place_setting_at_its_own_output(tmp_path):
    repo, story, living, _ = places_book(tmp_path)
    price(repo)
    roles(repo, story, planner=cloud(output=500), writer=cloud(output=2000), editor=cloud(output=3000), memory=cloud(output=1000))
    result = preview(repo, request(story, living, mode='scene'))
    # brief 0.004256 + 500 * 0.000002 = 0.005256; draft 0.004256 + 0.004 = 0.008256; edit 0.004256 + 0.006 = 0.010256;
    # memory 0.006256; place_setting 0.004256 + 4000 * 0.000002 = 0.012256 (the highest);
    # place_compare 0.004256 + 3000 * 0.000002 = 0.010256; sum 0.052536.
    # The retry is the edit, the dearest stage of the main loop (the setting and its comparison have none): 0.052536 + 0.010256 = 0.062792.
    assert (result['calls'], agreed_cost(result['cost'])) == (7, {'per_call_usd': '0.0123', 'total_usd': '0.0628', 'reason': None})


def test_scene_without_places_has_no_place_setting_call(tmp_path):
    repo, story, _, forest = places_book(tmp_path, other='Хто бере участь: Юлія')
    price(repo)
    roles(repo, story)
    result = preview(repo, request(story, forest, mode='scene'))
    # four stage calls and one retry at 0.006256 each: 5 * 0.006256 = 0.03128
    assert (result['calls'], agreed_cost(result['cost'])) == (5, {'per_call_usd': '0.0063', 'total_usd': '0.0313', 'reason': None})


def test_scene_retry_is_priced_at_the_dearest_stage_in_the_middle_of_the_scene(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story, planner=cloud(output=500), writer=cloud(output=3000), editor=cloud(output=2000), memory=cloud(output=1000))
    result = preview(repo, request(story, scenes[0], mode='scene'))
    # brief 0.005256, draft 0.010256, edit 0.008256, memory 0.006256: 0.030024; a retry of the draft: 0.04028
    assert (result['calls'], result['auto_retries'], agreed_cost(result['cost'])) == (
        5, 1, {'per_call_usd': '0.0103', 'total_usd': '0.0403', 'reason': None})


def test_scene_retry_among_local_and_cloud_stages_is_priced_at_the_cloud_one(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    local = RoleSettings(provider=ProviderSettings(model='local-model'))
    roles(repo, story, planner=local, writer=cloud(output=2000), editor=local, memory=local)
    result = preview(repo, request(story, scenes[0], mode='scene'))
    # only the draft is paid, the call and its retry: 2 * 0.008256 = 0.016512
    assert (result['calls'], agreed_cost(result['cost'])) == (5, {'per_call_usd': '0.0083', 'total_usd': '0.0166', 'reason': None})


def test_author_text_scene_skips_brief_and_draft(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    outline.ghost_over(repo, scenes[0], outline.outline_head(repo, scenes[0]))
    price(repo)
    roles(repo, story, planner=cloud(output=500), writer=cloud(output=2000), editor=cloud(output=3000))
    result = preview(repo, request(story, scenes[0], mode='scene'))
    # only edit 0.010256 and memory 0.006256, and a retry of the edit: 0.016512 + 0.010256 = 0.026768
    assert (result['calls'], agreed_cost(result['cost'])) == (3, {'per_call_usd': '0.0103', 'total_usd': '0.0268', 'reason': None})


def test_editor_loop_adds_the_further_passes_of_the_editor(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story, editor=cloud(output=3000))
    result = preview(repo, request(story, scenes[0], mode='scene', edit_workflow='loop', edit_pass_limit=3))
    # brief 0.006256, draft 0.006256, memory 0.006256, three editor passes at 0.010256 each: 0.018768 + 0.030768 = 0.049536.
    # The loop's edit has no automatic retry, so the retry is one of the other stages: 0.049536 + 0.006256 = 0.055792.
    assert (result['calls'], agreed_cost(result['cost'])) == (7, {'per_call_usd': '0.0103', 'total_usd': '0.0558', 'reason': None})


def test_remaining_prices_every_scene_of_the_batch(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 3)
    price(repo)
    roles(repo, story)
    result = preview(repo, request(story, scenes[1], mode='remaining'))
    # two scenes, four stages and one retry each: 10 * 0.006256 = 0.06256
    assert (result['calls'], agreed_cost(result['cost'])) == (10, {'per_call_usd': '0.0063', 'total_usd': '0.0626', 'reason': None})


def test_evaluator_calls_are_priced_at_the_evaluator_limits(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    price(repo, 'judge-model')
    roles(repo, story)
    config = EvaluatorConfig(provider='openrouter', model='judge-model', max_input_chars=1000, max_output_tokens=3000)
    save_evaluation_settings(repo, story.id, EvaluationSettings(config=config, policy='report'))
    result = preview(repo, request(story, scenes[0], mode='scene'))
    # four stage calls 0.025024 and one evaluation 0.004256 + 3000 * 0.000002 = 0.010256: 0.03528.
    # The evaluation has no retry, so the retry is a stage call: 0.03528 + 0.006256 = 0.041536.
    assert (result['calls'], result['evaluator'], agreed_cost(result['cost'])) == (
        6, {'provider': 'openrouter', 'model': 'judge-model'}, {'per_call_usd': '0.0103', 'total_usd': '0.0416', 'reason': None})


@pytest.mark.parametrize('rating,expected', [
    (ContentRating(sexual=0, violence=1, themes=0), {'per_call_usd': '0.0053', 'total_usd': '0.0106', 'reason': None}),
    (ContentRating(sexual=0, violence=2, themes=0), CALL_AND_RETRY)], ids=['variant', 'main'])
def test_writer_variant_prices_a_scene_rated_below_two(tmp_path, rating, expected):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    price(repo, 'variant-model')
    repo.update_story_rating(story.id, rating, repo.get_story(story.id).revision)
    variant = RoleVariant(provider=ProviderSettings(provider='openrouter', model='variant-model'), max_input_chars=1000,
                          max_output_tokens=500)
    roles(repo, story, writer=cloud(low_rating_variant=variant))
    result = preview(repo, request(story, scenes[0], mode='stage', stage='draft'))
    # the call and its retry: variant 2 * (0.004256 + 500 * 0.000002) = 2 * 0.005256 = 0.010512; main writer 0.012512
    assert (result['calls'], agreed_cost(result['cost'])) == (2, expected)


def test_local_roles_have_no_usd_and_no_reason(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    result = preview(repo, request(story, scenes[0], mode='scene'))
    assert (result['calls'], result['cost']) == (5, {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None})


@pytest.mark.unrated_stories
def test_missing_tariff_names_the_price_reason_in_a_refused_preview(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    roles(repo, story)
    result = preview(repo, request(story, scenes[0], mode='stage', stage='brief'))
    # refused on purpose: the story has no content rating
    assert (result['ready'], result['reason'], result['cost']) == (
        False, UNSET, {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': NO_PRICE})


@pytest.mark.unrated_stories
def test_a_refused_preview_still_shows_the_price(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story)
    result = preview(repo, request(story, scenes[0], mode='stage', stage='brief'))
    # refused on purpose: the story has no content rating
    assert (result['ready'], result['reason'], agreed_cost(result['cost'])) == (False, UNSET, CALL_AND_RETRY)


def test_prepare_prices_one_call_of_the_planner_and_its_retry(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story)
    result = preview(repo, RunRequest(story_id=story.id, mode='prepare'))
    assert (result['calls'], agreed_cost(result['cost'])) == (2, CALL_AND_RETRY)


def test_rebuild_memory_keeps_its_own_cost_shape(tmp_path):
    from tests.generation.test_memory_build import written_book
    repo, story, scenes = written_book(tmp_path, ['Тиша.'])
    result = preview(repo, RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='rebuild_memory'))
    assert result['cost'] == {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'calls': 2, 'reason': None}  # the call and its retry


def test_timeline_summary_is_one_call_of_the_memory_role(tmp_path):
    from tests.generation.test_timeline_summary_run import seeded
    repo, story = seeded(tmp_path)
    price(repo)
    save_role_settings(repo, story.id, 'memory', RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model'),
        context_tokens=128000, max_input_chars=20000, max_output_tokens=1000), repo.get_story(story.id).revision)
    set_limit(repo, 'story:' + story.id, '10', 0)
    result = preview(repo, RunRequest(story_id=story.id, mode='timeline_summary', summary_block_key='range:1-10'))
    # (20000*4+256) * $1/M = 0.080256 plus 1000 * $2/M = 0.002: 0.082256; typically 1500 in and the 1000 the role allows out
    assert (result['calls'], result['cost']) == (1, {'per_call_usd': '0.0823', 'total_usd': '0.0823', 'typical_usd': '0.0035', 'reason': None})


def test_publication_suggest_is_one_call_of_the_writer_role(tmp_path):
    from tests.generation.test_publication_metadata import seeded
    repo, story = seeded(tmp_path)
    price(repo)
    save_role_settings(repo, story.id, 'writer', RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model',
        response_mode="json_schema"), context_tokens=128000, max_input_chars=20000, max_output_tokens=1000), repo.get_story(story.id).revision)
    set_limit(repo, 'story:' + story.id, '10', 0)
    result = preview(repo, RunRequest(story_id=story.id, mode='publication_suggest'))
    # (20000*4+256) * $1/M = 0.080256 plus 1000 * $2/M = 0.002: 0.082256; typically 28400 in and 1000 out, $0.0304
    assert (result['calls'], result['cost']) == (1, {'per_call_usd': '0.0823', 'total_usd': '0.0823', 'typical_usd': '0.04', 'reason': None})
