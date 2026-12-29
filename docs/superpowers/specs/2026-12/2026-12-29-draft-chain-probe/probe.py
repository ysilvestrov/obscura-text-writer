"""Probe: the four steps of the chain on the code of today, without a model. Run from the root: python -m pytest -s -q -p no:cacheprovider <this file>"""
import json

import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.authoring.comments import CommentPayload, comment_fingerprint
from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.generation.dependencies import save_manual_draft, save_manual_prose
from storygen.generation.copyedit_review import copyedit_preview, select_copyedits
from storygen.generation.literary_plan import literary_plan
from storygen.generation.rewrite_review import apply_selection, rewrite_preview
from storygen.generation.worker import RunCoordinator
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import RunRequest
from storygen.storage.integrity import check_integrity
from storygen.storage.repository import Repository
from tests.generation.test_audit_run import drive
from tests.storage.test_links import save_manual_brief

DRAFT = 'Кіт спав на лаві.\n\nЛампа горіла. Вона йшов до дому.'
EDITED = 'Кіт спав на лаві.\n\nЛампа горіла. Вона йшла додому.'
FINAL = 'Кіт спав на лаві.\n\nЛампа ледь блимала. Вона йшла додому.'
NOTE = {'notes': [{'title': 'Пласко', 'quotes': [{'scene': 1, 'text': 'Лампа горіла'}], 'comment': 'Оживіть.'}]}


class Gateway:
    def __init__(self, notes, final=FINAL, edited=EDITED):
        self.answers = {'draft': [DRAFT], 'edit': [edited, edited], 'literary': [json.dumps(notes, ensure_ascii=False)], 'rewrite': [final]}
        self.calls = []

    def stream(self, ctx, cancel):
        self.calls.append(ctx.stage)
        yield GenerationEvent(type='delta', text=self.answers[ctx.stage].pop(0))
        yield GenerationEvent(type='terminal', finish_reason='stop')


def chain(tmp_path, notes, old_notes=False, edited=EDITED, old_prose=False, pin=True, bad_literary=False, final=FINAL):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Твір', writing_mode='obscura', content_rating=ContentRating(sexual=0, violence=0, themes=0)))
    scene = repo.create_scene(story.id, SceneCreate(title='Сцена', beats='Студія'))
    for name in ('writer', 'editor', 'literary'):
        settings = RoleSettings(provider=ProviderSettings(model=name), context_tokens=100_000, max_output_tokens=8_000, max_input_chars=500_000,
                                **({'edit_mode': 'diff'} if name == 'editor' else {}))
        save_role_settings(repo, story.id, name, settings, repo.get_story(story.id).revision)
    save_manual_brief(repo, scene)
    if old_notes:
        repo.save_draft_with_comments(scene.id, 'Стара чернетка.', 'plain', repo.get_scene(scene.id).revision, 0,
                                      CommentPayload(general='СТАРА ВКАЗІВКА', comments=[]), expected_source_version_id=None)
    if old_prose:
        later = repo.create_scene(story.id, SceneCreate(title='Далі', beats='Студія'))
        save_manual_prose(repo, scene.id, 'Стара проза.', repo.get_scene(scene.id).revision)
        save_manual_draft(repo, later.id, 'Наступна сцена.', later.revision)
    gateway = Gateway(notes, edited=edited, final=final)
    if bad_literary:
        gateway.answers['literary'] = ['{"notes":[', '{"notes":[']
    worker = RunCoordinator(repo, lambda _: gateway)

    def show(step, run):
        now = repo.get_scene(scene.id)
        print(step, run.state, '| error', run.error, '| heads', {k: repo.read_text(v)[-40:] for k, v in now.heads.items() if k != 'brief'},
              '| needs_review', now.needs_review, '| stale', {k: repo.get_version(v).stale for k, v in now.heads.items()})

    def go(name, **request):
        run = drive(worker, worker.enqueue(RunRequest(story_id=story.id, scene_id=scene.id, **request), name).id)
        show(name, run)
        return run
    print()
    go('draft', mode='stage', stage='draft')
    source = {'editor_source_head': 'draft', 'editor_source_version_id': repo.get_scene(scene.id).heads['draft']} if pin else {}
    run = go('edit', mode='edit_loop', edit_workflow='loop', **source)
    print('edited text', repo.read_text(run.editor_loop['base_version_id']))
    if run.state == 'needs_review':
        attempt = run.editor_loop['proposal_attempt_id']
        p = copyedit_preview(repo, scene.id, attempt)
        select_copyedits(repo, scene.id, attempt, list(range(len(p['edits']))), p['expected_revision'], p['proposal_fingerprint'])
        print('decision mode:', repo.get_attempt(attempt).context['copyedit_decisions'][-1]['mode'])
        show('edit accepted', worker.get_run(run.id))
    run = go('literary', mode='literary', literary_plan_fingerprint=literary_plan(repo, story.id, scene.id)['plan_fingerprint'])
    print('results', run.checkpoint['results'])
    notes_now = repo.get_comment_set(scene.id)
    head = repo.get_scene(scene.id).heads['draft']
    print('comments', notes_now and (notes_now.general, [c.instruction for c in notes_now.comments], notes_now.source_version_id == head))
    if run.checkpoint['results'][0].get('placed'):
        run = go('rewrite', mode='rewrite', source_version_id=head, comment_set_id=notes_now.id,
                 comment_fingerprint=comment_fingerprint(notes_now, repo.get_version(head)))
        attempt = next((a for a in repo.list_attempts(story.id, run.id) if a.context.get('rewrite_proposal')), None)
        if attempt is None:
            print('rewrite made no changes; comments left', len(repo.get_comment_set(scene.id).comments), '| calls', gateway.calls)
            return
        p = rewrite_preview(repo, scene.id, attempt.id)
        apply_selection(repo, scene.id, attempt.id, list(range(len(p['edits']))), p['expected_revision'], p['proposal_fingerprint'], p['expected_comments_revision'])
        show('rewrite accepted', worker.get_run(run.id))
    print('calls', gateway.calls, '| fsck', check_integrity(tmp_path).ok)


def test_all_four(tmp_path):
    chain(tmp_path, NOTE)


def test_old_notes(tmp_path):
    chain(tmp_path, NOTE, old_notes=True)


def test_no_notes(tmp_path):
    chain(tmp_path, {'notes': []})


def test_stylist_changes_nothing(tmp_path):
    chain(tmp_path, NOTE, edited=DRAFT)


def test_old_prose_without_a_pinned_source(tmp_path):
    with pytest.raises(ValueError, match='Вибрана проза або чернетка потребує оновлення'):
        chain(tmp_path, NOTE, old_prose=True, pin=False)


def test_old_prose_with_a_pinned_source(tmp_path):
    chain(tmp_path, NOTE, old_prose=True)


def test_literary_answer_unusable_twice(tmp_path):
    chain(tmp_path, NOTE, bad_literary=True)


def test_rewrite_changes_nothing(tmp_path):
    chain(tmp_path, NOTE, final=EDITED)
