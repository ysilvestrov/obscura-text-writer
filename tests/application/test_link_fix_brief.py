"""CONSISTENCY-FIX: the Plotter fixes the named places of the brief, and the author decides on the result."""
import json
import re

import pytest

from storygen.application.link_fix import start_fix
from storygen.authoring.blueprints import save_role_settings
from storygen.billing.service import set_limit
from storygen.domain import RevisionConflict
from storygen.generation.context import build_context
from storygen.generation.link_fix import BRIEF_FIRST, FIX_RUNNING, LINK_CHANGED, NO_CHANGE, PENDING_FIX, PLAN_CHANGED, REVIEW_BRIEF, fix_plan
from storygen.storage.brief_fix import DECIDED, pending_brief_fix, reject_brief_fix
from storygen.storage.integrity import check_integrity
from storygen.storage.link_decisions import decide_link
from storygen.storage.links import link_state
from tests.application.test_link_fix_prose import coordinator, start, verdict
from tests.generation.test_assisted_writing import Gateway
from tests.generation.test_audit_cost import cloud, tariff
from tests.generation.test_audit_run import drive
from tests.generation.test_literary_context import prose, role
from tests.storage.test_links import book
from tests.link_helpers import marker_of

OLD = {'objective': 'Олена шукає лист', 'beats': ['Олена входить у студію 19 березня', 'Знаходить лист'], 'constraints': ['Без Тараса'],
       'proposed_changes': []}
NEW = {**OLD, 'beats': ['Олена входить у студію 22 березня', 'Знаходить лист']}
DATE = {'text': 'За планом це 22 березня', 'quote': '19 березня'}
LETTER = {'text': 'Лист знайшов Тарас', 'quote': None}


def said(value):
    return json.dumps(value, ensure_ascii=False)


def write_brief(repo, scene, value=OLD):
    ref = repo.save_version(scene.story_id, scene.id, 'brief', said(value), [])
    return repo.set_head(scene.id, 'brief', ref.id, repo.get_scene(scene.id).revision)


def story_of(tmp_path):
    repo, story, (scene,) = book(tmp_path)
    save_role_settings(repo, story.id, 'planner', role(), repo.get_story(story.id).revision)
    scene = write_brief(repo, scene)
    return repo, story, scene, verdict(repo, story, scene, 'brief', (DATE, LETTER))


def fixed(repo, scene, answer=NEW, request_id='one', **extra):
    """The fix run to its end; (worker, run)."""
    worker = coordinator(repo, Gateway(said(answer)))
    run = start(repo, scene, worker=worker, link='brief', request_id=request_id, **extra)
    return worker, drive(worker, run.id)


def last_attempt(repo, story):
    return [attempt for attempt in repo.list_attempts(story.id) if attempt.stage == 'brief'][-1]


def accept(repo, scene):
    """What the button «Прийняти завдання» does to the head."""
    return repo.set_head(scene.id, 'brief', pending_brief_fix(repo, scene.id), repo.get_scene(scene.id).revision)


def status(repo, story, scene, link):
    return link_state(repo.context_view(story.id), scene.id, link).status


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_plan_of_the_brief_has_no_places_and_the_price_of_its_stage(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    plan = fix_plan(repo, scene.id, 'brief')
    assert re.fullmatch('[0-9a-f]{64}', plan.pop('plan_fingerprint'))
    assert plan == {
        'ready': True, 'reason': None, 'model': {'provider': 'local', 'model': 'lit'}, 'warnings': [],
        'cost': {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}, 'calls': 2,
        'items': [{'index': 0, **DATE, 'place': None}, {'index': 1, **LETTER, 'place': None}]}


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_higher_price_bound_of_the_brief_is_another_plan(tmp_path):
    """The author agreed to a price: the same model with a longer answer costs more."""
    repo, story, scene, _ = story_of(tmp_path)
    set_limit(repo, 'story:' + story.id, '10', 0)
    tariff(repo)
    save_role_settings(repo, story.id, 'planner', cloud(max_input_chars=200_000), repo.get_story(story.id).revision)
    plan = fix_plan(repo, scene.id, 'brief')
    save_role_settings(repo, story.id, 'planner', cloud(max_input_chars=200_000, max_output_tokens=2000), repo.get_story(story.id).revision)
    with pytest.raises(RevisionConflict, match=re.escape(PLAN_CHANGED)):
        start(repo, scene, plan, link='brief')
    assert repo.find_run_by_request_id('one') is None


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_request_has_the_brief_the_chosen_findings_and_the_rule(tmp_path):
    repo, story, scene, verdict_id = story_of(tmp_path)
    request = start(repo, scene, link='brief', selected=[0]).request
    assert (request.mode, request.stage, request.fix_verdict_id, request.fix_items) == ('stage', 'brief', verdict_id, [0])
    planner = role()
    context = build_context(repo, scene.id, 'brief', planner, fix_request=request)
    plain = build_context(repo, scene.id, 'brief', planner)
    added = context.user_text.removeprefix(plain.user_text)
    assert added.startswith('\n\nВИПРАВЛЕННЯ ЗАВДАННЯ\n')
    assert added.endswith(f'\n\nЧИННЕ ЗАВДАННЯ\n{said(OLD)}\n\nРОЗБІЖНОСТІ\n{said([DATE])}')
    assert (context.system_text, context.input_refs) == (plain.system_text, plain.input_refs)
    assert scene.heads['brief'] not in context.input_refs


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_fixed_brief_waits_for_the_author(tmp_path):
    repo, story, scene, verdict_id = story_of(tmp_path)
    _, run = fixed(repo, scene)
    attempt, now = last_attempt(repo, story), repo.get_scene(scene.id)
    ref = repo.get_version(attempt.result_version_id)
    assert (run.state, attempt.error, now.heads) == ('needs_review', REVIEW_BRIEF, scene.heads)
    assert (ref.brief_fix, json.loads(repo.read_text(ref.id)), pending_brief_fix(repo, scene.id)) == (verdict_id, NEW, ref.id)
    assert fix_plan(repo, scene.id, 'brief')['reason'] == PENDING_FIX
    assert check_integrity(tmp_path).ok


@pytest.mark.req('CONSISTENCY-FIX')
@pytest.mark.parametrize('answer', [OLD, {**OLD, 'introduced': []}])
def test_an_unchanged_brief_ends_the_run_without_a_version(tmp_path, answer):
    repo, story, scene, _ = story_of(tmp_path)
    before = [ref.id for ref in repo.list_versions(story.id, scene.id)]
    _, run = fixed(repo, scene, answer)
    assert (run.state, run.warning, last_attempt(repo, story).result_version_id) == ('completed', NO_CHANGE, None)
    assert [ref.id for ref in repo.list_versions(story.id, scene.id)] == before
    assert pending_brief_fix(repo, scene.id) is None


@pytest.mark.req('CONSISTENCY-FIX')
def test_an_accepted_brief_is_unchecked_until_someone_checks_it(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    fixed(repo, scene)
    now = accept(repo, scene)
    assert (status(repo, story, scene, 'brief'), status(repo, story, scene, 'prose')) == ('unchecked', 'unchecked')
    assert repo.get_version(now.heads['brief']).stale is True
    state = link_state(repo.context_view(story.id), scene.id, 'brief')
    decide_link(repo, scene.id, 'brief', 'approve', state.fingerprint, marker_of(repo, scene.id, 'brief'))
    assert (status(repo, story, scene, 'brief'), repo.get_version(now.heads['brief']).stale) == ('valid', False)


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_prose_waits_for_the_check_of_the_accepted_brief(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    save_role_settings(repo, story.id, 'writer', role(), repo.get_story(story.id).revision)
    fixed(repo, scene)
    accept(repo, scene)
    verdict(repo, story, scene)
    assert fix_plan(repo, scene.id, 'prose')['reason'] == BRIEF_FIRST


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_rejected_brief_leaves_the_current_one_and_closes_the_run(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    worker, run = fixed(repo, scene)
    before = repo.get_scene(scene.id)
    version, revision = pending_brief_fix(repo, scene.id), before.revision
    reject_brief_fix(repo, scene.id, version, revision)
    assert (worker.get_run(run.id).state, pending_brief_fix(repo, scene.id)) == ('completed', None)
    assert worker.list_events(run.id)[-2].type == 'rejected_outside_run'
    assert (repo.get_scene(scene.id), repo.get_version(version).kind) == (before, 'brief')
    with pytest.raises(RevisionConflict, match=re.escape(DECIDED)):
        reject_brief_fix(repo, scene.id, version, revision)
    assert fix_plan(repo, scene.id, 'brief')['ready'] is True


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_rejection_of_an_older_page_or_of_another_version_is_refused(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    fixed(repo, scene)
    version, revision = pending_brief_fix(repo, scene.id), repo.get_scene(scene.id).revision
    with pytest.raises(RevisionConflict):
        reject_brief_fix(repo, scene.id, version, revision - 1)
    with pytest.raises(RevisionConflict, match=re.escape(DECIDED)):
        reject_brief_fix(repo, scene.id, scene.heads['brief'], revision)
    assert pending_brief_fix(repo, scene.id) == version


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_brief_the_author_wrote_meanwhile_ends_the_waiting(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    worker, run = fixed(repo, scene)
    write_brief(repo, scene, {**OLD, 'objective': 'Своє'})
    assert (pending_brief_fix(repo, scene.id), worker.get_run(run.id).state) == (None, 'completed')


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_brief_the_author_wrote_during_the_call_makes_the_fix_an_alternative(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    worker = coordinator(repo, Gateway(said(NEW), action=lambda: write_brief(repo, scene, {**OLD, 'objective': 'Своє'})))
    run = drive(worker, start(repo, scene, worker=worker, link='brief').id)
    assert (last_attempt(repo, story).state, run.state, pending_brief_fix(repo, scene.id)) == ('alternative', 'alternative', None)


@pytest.mark.req('CONSISTENCY-FIX')
def test_changes_already_proposed_in_the_current_brief_are_no_change_of_the_fix(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    scene = write_brief(repo, scene, {**OLD, 'proposed_changes': ['Давня пропозиція']})
    verdict(repo, story, scene, 'brief', (DATE,))
    worker, run = fixed(repo, scene, OLD)
    assert (run.state, last_attempt(repo, story).context['planner_warnings'], pending_brief_fix(repo, scene.id)) == ('completed', [NO_CHANGE], None)


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_second_answer_replaces_the_first_and_one_rejection_ends_both(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    worker, run = fixed(repo, scene)
    first = pending_brief_fix(repo, scene.id)
    worker.resume(run.id, True)
    drive(worker, run.id)
    second = pending_brief_fix(repo, scene.id)
    assert second != first
    reject_brief_fix(repo, scene.id, second, repo.get_scene(scene.id).revision)
    assert pending_brief_fix(repo, scene.id) is None


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_brief_run_whose_finding_is_gone_calls_no_model(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    gateway = Gateway(said(NEW))
    worker = coordinator(repo, gateway)
    run = start(repo, scene, worker=worker, link='brief')
    decide_link(repo, scene.id, 'brief', 'approve', link_state(repo.context_view(story.id), scene.id, 'brief').fingerprint, marker_of(repo, scene.id, 'brief'))
    with pytest.raises(ValueError, match=re.escape(LINK_CHANGED)):
        drive(worker, run.id)
    assert gateway.calls == 0


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_same_request_returns_its_run_and_a_second_one_is_refused(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    worker, plan = coordinator(repo), fix_plan(repo, scene.id, 'brief')
    run = start(repo, scene, plan, worker, 'brief')
    assert start(repo, scene, plan, worker, 'brief').id == run.id
    assert fix_plan(repo, scene.id, 'brief')['reason'] == FIX_RUNNING
    with pytest.raises(RevisionConflict, match=re.escape(FIX_RUNNING)):  # two tabs that saw the same plan
        worker.enqueue(run.request, 'two')


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_brief_of_a_story_the_author_writes_is_fixed_too(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    repo.update_writing_mode(story.id, 'author', repo.get_story(story.id).revision)
    assert fix_plan(repo, scene.id, 'brief')['ready'] is True


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_missing_plotter_is_named(tmp_path):
    repo, story, (scene,) = book(tmp_path)
    scene = write_brief(repo, scene)
    verdict(repo, story, scene, 'brief')
    assert fix_plan(repo, scene.id, 'brief')['reason'] == 'Роль не налаштовано: planner'


@pytest.mark.req('CONSISTENCY-FIX')
def test_other_versions_do_not_name_a_fix(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    assert 'brief_fix' not in json.loads(repo.get_version(scene.heads['brief']).model_dump_json())
    with pytest.raises(ValueError, match='Виправленим завданням може бути лише завдання'):
        repo.save_version(story.id, scene.id, 'draft', 'Текст', [], brief_fix='v')
