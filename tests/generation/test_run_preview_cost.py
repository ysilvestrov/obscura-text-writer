"""BUDGET-001 (design 2026-12-20 resume-cost, §2): the first preview of a stage, scene or batch run and of the
single-call runs carries the upper bound `cost` of the calls it plans, each at the limits of the model it is sent to.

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
from storygen.generation.audit_cost import NO_PRICE
from storygen.generation.readiness import preview
from storygen.providers.models import ProviderSettings, RoleSettings, RoleVariant
from storygen.rating.guard import UNSET
from storygen.run_models import RunRequest
from tests.generation import test_outline_batch as outline
from tests.generation.test_location_context import setup as places_book

OPENROUTER = 'https://openrouter.ai/api/v1'
ONE_CALL = {'per_call_usd': '0.0063', 'total_usd': '0.0063', 'reason': None}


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


def test_memory_stage_is_one_call(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story)
    result = preview(repo, request(story, scenes[0], mode='stage', stage='memory'))
    # one call: 0.004256 + 1000 * 0.000002 = 0.006256
    assert (result['calls'], result['cost']) == (1, ONE_CALL)


def test_scene_prices_each_stage_at_its_own_role_and_the_place_setting_at_its_own_output(tmp_path):
    repo, story, living, _ = places_book(tmp_path)
    price(repo)
    roles(repo, story, planner=cloud(output=500), writer=cloud(output=2000), editor=cloud(output=3000), memory=cloud(output=1000))
    result = preview(repo, request(story, living, mode='scene'))
    # brief 0.004256 + 500 * 0.000002 = 0.005256; draft 0.004256 + 0.004 = 0.008256; edit 0.004256 + 0.006 = 0.010256;
    # memory 0.006256; place_setting 0.004256 + 4000 * 0.000002 = 0.012256 (the highest); sum 0.04228.
    assert (result['calls'], result['cost']) == (5, {'per_call_usd': '0.0123', 'total_usd': '0.0423', 'reason': None})


def test_scene_without_places_has_no_place_setting_call(tmp_path):
    repo, story, _, forest = places_book(tmp_path, other='Хто бере участь: Юлія')
    price(repo)
    roles(repo, story)
    result = preview(repo, request(story, forest, mode='scene'))
    # four stage calls at 0.006256 each: 0.025024
    assert (result['calls'], result['cost']) == (4, {'per_call_usd': '0.0063', 'total_usd': '0.0251', 'reason': None})


def test_author_text_scene_skips_brief_and_draft(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    outline.ghost_over(repo, scenes[0], outline.outline_head(repo, scenes[0]))
    price(repo)
    roles(repo, story, planner=cloud(output=500), writer=cloud(output=2000), editor=cloud(output=3000))
    result = preview(repo, request(story, scenes[0], mode='scene'))
    # only edit 0.010256 and memory 0.006256: 0.016512
    assert (result['calls'], result['cost']) == (2, {'per_call_usd': '0.0103', 'total_usd': '0.0166', 'reason': None})


def test_editor_loop_adds_the_further_passes_of_the_editor(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story, editor=cloud(output=3000))
    result = preview(repo, request(story, scenes[0], mode='scene', edit_workflow='loop', edit_pass_limit=3))
    # brief 0.006256, draft 0.006256, memory 0.006256, three editor passes at 0.010256 each: 0.018768 + 0.030768 = 0.049536
    assert (result['calls'], result['cost']) == (6, {'per_call_usd': '0.0103', 'total_usd': '0.0496', 'reason': None})


def test_remaining_prices_every_scene_of_the_batch(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 3)
    price(repo)
    roles(repo, story)
    result = preview(repo, request(story, scenes[1], mode='remaining'))
    # two scenes, four stages each: 8 * 0.006256 = 0.050048
    assert (result['calls'], result['cost']) == (8, {'per_call_usd': '0.0063', 'total_usd': '0.0501', 'reason': None})


def test_evaluator_calls_are_priced_at_the_evaluator_limits(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    price(repo, 'judge-model')
    roles(repo, story)
    config = EvaluatorConfig(provider='openrouter', model='judge-model', max_input_chars=1000, max_output_tokens=3000)
    save_evaluation_settings(repo, story.id, EvaluationSettings(config=config, policy='report'))
    result = preview(repo, request(story, scenes[0], mode='scene'))
    # four stage calls 0.025024 and one evaluation 0.004256 + 3000 * 0.000002 = 0.010256: 0.03528
    assert (result['calls'], result['evaluator'], result['cost']) == (
        5, {'provider': 'openrouter', 'model': 'judge-model'}, {'per_call_usd': '0.0103', 'total_usd': '0.0353', 'reason': None})


@pytest.mark.parametrize('rating,expected', [
    (ContentRating(sexual=0, violence=1, themes=0), {'per_call_usd': '0.0053', 'total_usd': '0.0053', 'reason': None}),
    (ContentRating(sexual=0, violence=2, themes=0), ONE_CALL)], ids=['variant', 'main'])
def test_writer_variant_prices_a_scene_rated_below_two(tmp_path, rating, expected):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    price(repo, 'variant-model')
    repo.update_story_rating(story.id, rating, repo.get_story(story.id).revision)
    variant = RoleVariant(provider=ProviderSettings(provider='openrouter', model='variant-model'), max_input_chars=1000,
                          max_output_tokens=500)
    roles(repo, story, writer=cloud(low_rating_variant=variant))
    result = preview(repo, request(story, scenes[0], mode='stage', stage='draft'))
    # variant 0.004256 + 500 * 0.000002 = 0.005256; main writer 0.006256
    assert (result['calls'], result['cost']) == (1, expected)


def test_local_roles_have_no_usd_and_no_reason(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    result = preview(repo, request(story, scenes[0], mode='scene'))
    assert (result['calls'], result['cost']) == (4, {'per_call_usd': None, 'total_usd': None, 'reason': None})


@pytest.mark.unrated_stories
def test_missing_tariff_names_the_price_reason_in_a_refused_preview(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    roles(repo, story)
    result = preview(repo, request(story, scenes[0], mode='stage', stage='brief'))
    # refused on purpose: the story has no content rating
    assert (result['ready'], result['reason'], result['cost']) == (
        False, UNSET, {'per_call_usd': None, 'total_usd': None, 'reason': NO_PRICE})


@pytest.mark.unrated_stories
def test_a_refused_preview_still_shows_the_price(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story)
    result = preview(repo, request(story, scenes[0], mode='stage', stage='brief'))
    # refused on purpose: the story has no content rating
    assert (result['ready'], result['reason'], result['cost']) == (False, UNSET, ONE_CALL)


def test_prepare_is_one_call_of_the_planner(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story)
    result = preview(repo, RunRequest(story_id=story.id, mode='prepare'))
    assert (result['calls'], result['cost']) == (1, ONE_CALL)


def test_rebuild_memory_keeps_its_own_cost_shape(tmp_path):
    from tests.generation.test_memory_build import written_book
    repo, story, scenes = written_book(tmp_path, ['Тиша.'])
    result = preview(repo, RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='rebuild_memory'))
    assert result['cost'] == {'per_call_usd': None, 'total_usd': None, 'calls': 1, 'reason': None}


def test_timeline_summary_is_one_call_of_the_memory_role(tmp_path):
    from tests.generation.test_timeline_summary_run import seeded
    repo, story = seeded(tmp_path)
    price(repo)
    save_role_settings(repo, story.id, 'memory', RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model'),
        context_tokens=128000, max_input_chars=20000, max_output_tokens=1000), repo.get_story(story.id).revision)
    set_limit(repo, 'story:' + story.id, '10', 0)
    result = preview(repo, RunRequest(story_id=story.id, mode='timeline_summary', summary_block_key='range:1-10'))
    # (20000*4+256) * $1/M = 0.080256 plus 1000 * $2/M = 0.002: 0.082256
    assert (result['calls'], result['cost']) == (1, {'per_call_usd': '0.0823', 'total_usd': '0.0823', 'reason': None})


def test_publication_suggest_is_one_call_of_the_writer_role(tmp_path):
    from tests.generation.test_publication_metadata import seeded
    repo, story = seeded(tmp_path)
    price(repo)
    save_role_settings(repo, story.id, 'writer', RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model',
        response_mode="json_schema"), context_tokens=128000, max_input_chars=20000, max_output_tokens=1000), repo.get_story(story.id).revision)
    set_limit(repo, 'story:' + story.id, '10', 0)
    result = preview(repo, RunRequest(story_id=story.id, mode='publication_suggest'))
    # (20000*4+256) * $1/M = 0.080256 plus 1000 * $2/M = 0.002: 0.082256
    assert (result['calls'], result['cost']) == (1, {'per_call_usd': '0.0823', 'total_usd': '0.0823', 'reason': None})
