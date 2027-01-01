"""CONSISTENCY-FIX: the prose of a scene goes back to the draft with the findings of the auditor and is rewritten."""
import json
import re
from pathlib import Path

import pytest

from storygen.application.link_fix import NOT_FITTING, SAVED, start_fix
from storygen.authoring.blueprints import save_role_settings
from storygen.authoring.comments import CommentPayload
from storygen.billing.service import set_limit
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.domain import RevisionConflict
from storygen.generation.assisted_writing import build_rewrite_context
from storygen.generation.link_fix import BRIEF_FIRST, FIX_RUNNING, FixRefused, LINK_CHANGED, LOST, NO_FINDINGS, PLAN_CHANGED, fix_plan
from storygen.generation.literary_material import PENDING
from storygen.generation.literary_plan import RUNNING
from storygen.generation.worker import RunCoordinator
from storygen.providers.models import ProviderSettings
from storygen.run_models import RunRequest
from storygen.storage.integrity import check_integrity
from storygen.storage.link_decisions import write_auditor_verdict
from storygen.storage.links import link_state
from storygen.writing_mode import AUTHOR_WRITES
from tests.generation.test_assisted_writing import Gateway
from tests.generation.test_audit_cost import cloud, tariff
from tests.generation.test_audit_run import drive
from tests.generation.test_literary_context import draft, proposal, prose, role
from tests.generation.test_literary_review import mine, save
from tests.storage.test_links import book, save_manual_brief
from tests.storage.test_rewrite_apply import apply

TEXT = 'Кіт спав на лаві.\n\nЛампа горіла. Дощ ішов.'
WRONG = {'text': 'Лампи немає', 'quote': 'Лампа горіла'}
LACKS = {'text': 'Олена не прийшла', 'quote': None}


def verdict(repo, story, scene, link='prose', findings=(WRONG, LACKS), **extra):
    state = link_state(repo.context_view(story.id), scene.id, link)
    return write_auditor_verdict(repo, story.id, scene.id, link, fingerprint=state.fingerprint, marker=None, outcome='discrepancy',
                                 confidence=40, discrepancies=list(findings), **extra)[1]


def story_of(tmp_path, *findings, settings=None):
    repo, story, (scene,) = book(tmp_path)
    save_role_settings(repo, story.id, 'writer', settings or role(), repo.get_story(story.id).revision)
    prose(repo, scene.id, TEXT)
    return repo, story, repo.get_scene(scene.id), verdict(repo, story, scene, findings=findings or (WRONG, LACKS))


def coordinator(repo, gateway=None):
    return RunCoordinator(repo, gateway_factory=lambda _: gateway)


def start(repo, scene, plan=None, worker=None, link='prose', **extra):
    plan = plan or fix_plan(repo, scene.id, link)
    body = {'request_id': 'one', 'plan_fingerprint': plan['plan_fingerprint'], 'selected': [item['index'] for item in plan['items']],
            'drop_lost_comments': False, **extra}
    return start_fix(repo, worker or coordinator(repo), scene.id, link, **body)


class Full:
    """A queue that refuses."""
    def enqueue(self, *_, **__):
        raise ValueError('Черга зайнята')


def notes_of(repo, scene):
    notes = repo.get_comment_set(scene.id)
    return [(c.anchor.source_quote, c.instruction) for c in notes.comments], notes.general


def written(repo, scene):
    """All a refused start must leave as it was."""
    now = repo.get_scene(scene.id)
    return now.revision, now.heads, repo.get_comment_set(scene.id), [run.id for run in repo.list_runs(scene.story_id)]


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_plan_names_the_findings_and_their_places(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    plan = fix_plan(repo, scene.id, 'prose')
    assert re.fullmatch('[0-9a-f]{64}', plan.pop('plan_fingerprint'))
    assert plan == {
        'ready': True, 'reason': None, 'model': {'provider': 'local', 'model': 'lit'}, 'warnings': [],
        'cost': {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None},
        'items': [{'index': 0, **WRONG, 'place': 'comment'}, {'index': 1, **LACKS, 'place': 'general'}],
        'calls': 1, 'copies_prose': True, 'draft_newer': False, 'kept_comments': 0, 'kept_general': '', 'lost_comments': []}


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_draft_repeats_the_prose_and_the_run_rewrites_it(tmp_path):
    repo, story, scene, verdict_id = story_of(tmp_path)
    run = start(repo, scene)
    now = repo.get_scene(scene.id)
    ref = repo.get_version(now.heads['draft'])
    assert (repo.read_text(ref.id), ref.literary_copy_of, now.heads['prose']) == (TEXT, scene.heads['prose'], scene.heads['prose'])
    assert notes_of(repo, scene) == ([('Лампа горіла', 'Ревізор: Лампи немає')], 'Ревізор: Олена не прийшла')
    assert (run.request.mode, run.request.fix_verdict_id, run.request.source_version_id, run.state) == ('rewrite', verdict_id, ref.id, 'queued')
    assert check_integrity(tmp_path).ok


@pytest.mark.req('CONSISTENCY-FIX')
def test_only_the_chosen_findings_are_written(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    start(repo, scene, selected=[1])
    assert notes_of(repo, scene) == ([], 'Ревізор: Олена не прийшла')


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_draft_with_the_text_of_the_prose_is_used_as_it_is(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    ref = draft(repo, scene.id, TEXT, repo.get_version(scene.heads['prose']).content_format)
    save(repo, scene.id, extra=[mine(TEXT, 'Дощ ішов')])
    plan = fix_plan(repo, scene.id, 'prose')
    assert (plan['copies_prose'], plan['draft_newer'], plan['kept_comments']) == (False, False, 1)
    start(repo, scene, plan)
    assert repo.get_scene(scene.id).heads['draft'] == ref.id
    assert notes_of(repo, scene)[0] == [('Дощ ішов', 'Моє.'), ('Лампа горіла', 'Ревізор: Лампи немає')]


@pytest.mark.req('CONSISTENCY-FIX')
def test_comments_of_a_newer_draft_move_and_a_lost_one_needs_consent(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    text = 'Кіт спав на лаві. Пес гавкав.'
    draft(repo, scene.id, text)
    save(repo, scene.id, extra=[mine(text, 'Кіт спав'), mine(text, 'Пес гавкав', 'lost', 'Тихіше')])
    plan = fix_plan(repo, scene.id, 'prose')
    assert (plan['copies_prose'], plan['draft_newer'], plan['kept_comments']) == (True, True, 1)
    assert plan['lost_comments'] == [{'instruction': 'Тихіше', 'quote': 'Пес гавкав'}]
    before = written(repo, scene)
    with pytest.raises(RevisionConflict, match=re.escape(LOST)):
        start(repo, scene, plan)
    assert written(repo, scene) == before
    start(repo, scene, plan, drop_lost_comments=True)
    assert notes_of(repo, scene)[0] == [('Кіт спав', 'Моє.'), ('Лампа горіла', 'Ревізор: Лампи немає')]


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_reasons_the_prose_cannot_be_fixed(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)

    def reason():
        plan = fix_plan(repo, scene.id, 'prose')
        return plan['ready'], plan['reason'], plan['plan_fingerprint']
    repo.update_writing_mode(story.id, 'author', repo.get_story(story.id).revision)
    assert reason() == (False, AUTHOR_WRITES, None)
    repo.update_writing_mode(story.id, 'obscura', repo.get_story(story.id).revision)
    now = repo.get_scene(scene.id)
    target = {'scene_id': scene.id, 'head': 'prose', 'version_id': now.heads['prose'], 'head_revision': now.head_revisions['prose']}
    proposal(repo, story, now, 'edit', {'copyedit_proposal': {'draft_id': now.heads['draft']}, 'target_cas': target})
    assert reason() == (False, PENDING, None)


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_prose_waits_for_its_brief(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    save_manual_brief(repo, scene)  # a brief a model made from the current plan holds whatever the auditor said
    verdict(repo, story, scene)
    verdict(repo, story, scene, 'brief')
    assert fix_plan(repo, scene.id, 'prose')['reason'] == BRIEF_FIRST


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_link_without_a_finding_of_the_auditor_is_not_fixed(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    verdict(repo, story, scene, findings=())
    assert fix_plan(repo, scene.id, 'prose')['reason'] == NO_FINDINGS
    prose(repo, scene.id, 'Інша проза.')
    assert fix_plan(repo, scene.id, 'prose')['reason'] == LINK_CHANGED


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_plan_of_another_state_of_the_link_is_refused(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    assert fix_plan(repo, scene.id, 'prose', fingerprint='0' * 64)['reason'] == LINK_CHANGED


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_running_literary_review_goes_first(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    run = start(repo, scene)
    literary = RunRequest(story_id=story.id, scene_id=scene.id, mode='literary', literary_plan_fingerprint='0' * 64)
    repo.save_run(run.model_copy(update={'request': literary}))
    assert fix_plan(repo, scene.id, 'prose')['reason'] == RUNNING


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_higher_price_bound_of_the_prose_is_another_plan(tmp_path):
    """The author agreed to a price: the same model with a longer answer costs more."""
    repo, story, scene, _ = story_of(tmp_path)
    set_limit(repo, 'story:' + story.id, '10', 0)
    tariff(repo)
    save_role_settings(repo, story.id, 'writer', cloud(max_input_chars=200_000), repo.get_story(story.id).revision)
    plan = fix_plan(repo, scene.id, 'prose')
    save_role_settings(repo, story.id, 'writer', cloud(max_input_chars=200_000, max_output_tokens=2000), repo.get_story(story.id).revision)
    with pytest.raises(RevisionConflict, match=re.escape(PLAN_CHANGED)):
        start(repo, scene, plan, link='prose')
    assert repo.find_run_by_request_id('one') is None


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_cloud_model_needs_a_budget_limit(tmp_path):
    repo, story, scene, _ = story_of(tmp_path, settings=role(provider=ProviderSettings(provider='openrouter', model='cloud-model')))
    assert fix_plan(repo, scene.id, 'prose')['reason'] == NO_BUDGET_LIMIT
    set_limit(repo, 'story:' + story.id, '10', 0)
    assert fix_plan(repo, scene.id, 'prose')['ready'] is True


@pytest.mark.req('CONSISTENCY-FIX')
def test_findings_over_the_limits_are_refused_and_never_cut(tmp_path):
    repo, story, scene, _ = story_of(tmp_path, *[{'text': str(n) + 'я' * 1990, 'quote': None} for n in range(7)])
    plan = fix_plan(repo, scene.id, 'prose')
    assert (plan['ready'], plan['warnings']) == (True, [NOT_FITTING])
    before = written(repo, scene)
    with pytest.raises(FixRefused, match=re.escape(NOT_FITTING)):
        start(repo, scene, plan)
    assert written(repo, scene) == before
    start(repo, scene, plan, selected=[0])
    assert notes_of(repo, scene) == ([], 'Ревізор: 0' + 'я' * 1990)


@pytest.mark.req('CONSISTENCY-FIX')
@pytest.mark.parametrize('selected', [[], [2], [-1], [0, 0]])
def test_a_choice_that_is_not_in_the_plan_writes_nothing(tmp_path, selected):
    repo, story, scene, _ = story_of(tmp_path)
    before = written(repo, scene)
    with pytest.raises(FixRefused):
        start(repo, scene, selected=selected)
    assert written(repo, scene) == before


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_change_after_the_preview_writes_nothing(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    plan = fix_plan(repo, scene.id, 'prose')
    draft(repo, scene.id, 'Нова чернетка автора.')
    before = written(repo, scene)
    with pytest.raises(RevisionConflict, match=re.escape(PLAN_CHANGED)):
        start(repo, scene, plan)
    assert written(repo, scene) == before


@pytest.mark.req('CONSISTENCY-FIX')
@pytest.mark.parametrize('change', [
    lambda repo, scene: draft(repo, scene.id, 'Нова чернетка автора.'),
    lambda repo, scene: save(repo, scene.id, extra=[mine(TEXT, 'Дощ ішов', 'late', 'Моя важлива вказівка')])])
def test_a_change_during_the_start_writes_nothing(tmp_path, monkeypatch, change):
    """The author saves in another tab after the start compared the plan and before it wrote."""
    repo, story, scene, _ = story_of(tmp_path)
    draft(repo, scene.id, TEXT, repo.get_version(scene.heads['prose']).content_format)
    plan, after = fix_plan(repo, scene.id, 'prose'), []

    def compared(*args):
        result = fix_plan(*args)
        change(repo, scene)
        after.append(written(repo, scene))
        return result
    monkeypatch.setattr('storygen.application.link_fix.fix_plan', compared)
    with pytest.raises(RevisionConflict, match=re.escape(PLAN_CHANGED)):
        start(repo, scene, plan)
    assert [written(repo, scene)] == after


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_finding_unticked_the_second_time_leaves_the_draft(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    draft(repo, scene.id, TEXT, repo.get_version(scene.heads['prose']).content_format)
    notes = save(repo, scene.id, extra=[mine(TEXT, 'Дощ ішов')])
    repo.save_draft_with_comments(
        scene.id, TEXT, 'plain', repo.get_scene(scene.id).revision, notes.revision,
        CommentPayload.model_validate({'general': 'Менше прикметників.', 'comments': [mine(TEXT, 'Дощ ішов')]}),
        expected_source_version_id=repo.get_scene(scene.id).heads['draft'])
    with pytest.raises(RevisionConflict, match=re.escape(SAVED + 'Черга зайнята')):
        start(repo, scene, worker=Full())
    plan = fix_plan(repo, scene.id, 'prose')
    assert (plan['kept_comments'], plan['kept_general']) == (1, 'Менше прикметників.')
    start(repo, scene, plan, selected=[0])
    assert notes_of(repo, scene) == ([('Дощ ішов', 'Моє.'), ('Лампа горіла', 'Ревізор: Лампи немає')], 'Менше прикметників.')


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_same_request_returns_its_run_and_another_one_waits(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    worker, plan = coordinator(repo), fix_plan(repo, scene.id, 'prose')
    run = start(repo, scene, plan, worker)
    before = written(repo, scene)
    assert start(repo, scene, plan, worker).id == run.id
    assert fix_plan(repo, scene.id, 'prose')['reason'] == FIX_RUNNING
    assert written(repo, scene) == before


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_request_id_of_another_run_is_refused(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    run = start(repo, scene)
    repo.save_run(run.model_copy(update={'request': run.request.model_copy(update={'fix_verdict_id': None})}))
    with pytest.raises(RevisionConflict, match='request_id уже використано для іншого запиту'):
        start(repo, scene, {'plan_fingerprint': '0' * 64, 'items': []})


@pytest.mark.req('CONSISTENCY-FIX')
def test_after_a_refused_queue_the_same_button_adds_nothing_twice(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    with pytest.raises(RevisionConflict, match=re.escape(SAVED + 'Черга зайнята')):
        start(repo, scene, worker=Full())
    first = (repo.get_scene(scene.id).heads, notes_of(repo, scene))
    run = start(repo, scene)
    assert (repo.get_scene(scene.id).heads, notes_of(repo, scene)) == first
    assert run.request.source_version_id == first[0]['draft']


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_request_carries_the_brief_and_depends_on_it(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    request = start(repo, scene).request
    context = build_rewrite_context(repo, request)
    brief = scene.heads['brief']
    assert context.user_text.count(repo.read_text(brief)) == 1
    assert brief in context.input_refs
    assert [s.expected for s in context.dependency_snapshot.selectors if (s.kind, s.field) == ('head', 'brief')] == [brief]
    plain = build_rewrite_context(repo, request.model_copy(update={'fix_verdict_id': None}))
    assert repo.read_text(brief) not in plain.user_text and brief not in plain.input_refs


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_brief_changed_during_the_rewrite_makes_the_result_an_alternative(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    worker = coordinator(repo, Gateway('Кіт спав на лаві.\n\nБуло темно.', action=lambda: save_manual_brief(repo, scene)))
    drive(worker, start(repo, scene, worker=worker).id)
    assert [a.state for a in repo.list_attempts(story.id) if a.stage == 'rewrite'] == ['alternative']


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_brief_changed_before_the_acceptance_refuses_the_edits(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    worker = coordinator(repo, Gateway('Кіт спав на лаві.\n\nБуло темно.'))
    drive(worker, start(repo, scene, worker=worker).id)
    attempt = [a for a in repo.list_attempts(story.id) if a.stage == 'rewrite'][-1]
    before = repo.get_scene(scene.id).heads['draft']
    save_manual_brief(repo, scene)
    with pytest.raises(RevisionConflict):
        apply(repo, scene, attempt)
    assert repo.get_scene(scene.id).heads['draft'] == before


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_request_of_an_ordinary_rewrite_is_as_before(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    request = start(repo, scene).request.model_copy(update={'fix_verdict_id': None})
    text = build_rewrite_context(repo, request).user_text
    for id in (request.source_version_id, repo.get_comment_set(scene.id).comments[0].id):
        text = text.replace(id, 'ID')
    assert text == (Path(__file__).parents[1] / 'generation' / 'golden' / 'rewrite_request.txt').read_text(encoding='utf-8')


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_run_whose_finding_is_gone_calls_no_model(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    gateway = Gateway('Кіт спав.')
    worker = coordinator(repo, gateway)
    run = start(repo, scene, worker=worker)
    prose(repo, scene.id, 'Інша проза.')
    with pytest.raises(ValueError, match=re.escape(LINK_CHANGED)):
        drive(worker, run.id)
    assert gateway.calls == 0


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_fields_of_a_fix_are_absent_from_other_requests():
    request = RunRequest(story_id='s', scene_id='c', mode='stage', stage='brief')
    assert {'fix_verdict_id', 'fix_items'} & json.loads(request.model_dump_json()).keys() == set()


@pytest.mark.req('CONSISTENCY-FIX')
@pytest.mark.parametrize('extra', [
    {'mode': 'stage', 'stage': 'draft', 'fix_verdict_id': 'v'},
    {'mode': 'stage', 'stage': 'brief', 'fix_verdict_id': 'v'},
    {'mode': 'stage', 'stage': 'brief', 'fix_items': [0]},
    {'mode': 'rewrite', 'source_version_id': 'd', 'comment_set_id': 'n', 'comment_fingerprint': '0' * 64, 'fix_verdict_id': 'v', 'fix_items': [0]}])
def test_a_fix_belongs_to_a_rewrite_or_to_chosen_findings_of_a_brief(extra):
    with pytest.raises(ValueError, match='Параметри виправлення'):
        RunRequest(story_id='s', scene_id='c', **extra)
