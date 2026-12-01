"""SCENE-OUTLINE-S07: a whole-scene or rest-of-book run stops before an unwritten outline or stale author text, and skips
the brief and the draft of a scene the author wrote from an outline (spec §4.2)."""
import json

import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.authoring.ghost import save_ghost_rewrite
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.outline_batch import AUTHOR_TEXT_STALE_STOP, OUTLINE_BATCH_STOP, batch_decision
from storygen.generation.worker import RunCoordinator
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import RunRequest
from storygen.storage.repository import Repository
from tests.memory.wire_helpers import memory_answer

OUTLINE = 'Олена заходить у майстерню.\n\nОписати запах фарби.'
AUTHOR = 'Олена відчинила двері майстерні. Пахло фарбою.'


def book(tmp_path, count=3):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Три сцени'))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Сцена {i}', beats=f'Подія {i}')) for i in range(count)]
    for name in ['planner', 'writer', 'editor', 'memory']:
        save_role_settings(repo, story.id, name, RoleSettings(provider=ProviderSettings(model=name), edit_mode='prose',
            memory_mode='evidence_delta'), repo.get_story(story.id).revision)
    calls = []

    class Gateway:
        def stream(self, ctx, cancel):
            calls.append(ctx)
            position = repo.get_scene(ctx.scene_id).position
            raw = {'brief': json.dumps({'objective': 'Сцена', 'beats': ['Подія']}),
                   'draft': f'Олена відчинив двері номер {position}.',
                   'edit': f'Олена відчинила двері номер {position}.',
                   'memory': memory_answer(ctx, facts_add=[{'text': f'Подія {position}.', 'evidence_ids': ['f000001']}]) if ctx.stage == 'memory' else None}[ctx.stage]
            yield GenerationEvent(type='delta', text=raw)
            yield GenerationEvent(type='terminal', finish_reason='stop')
    return repo, story, scenes, RunCoordinator(repo, lambda _: Gateway()), calls


def outline_head(repo, scene):
    ref = repo.save_version(scene.story_id, scene.id, 'draft', OUTLINE, [], source_run_id='run-x', draft_form='outline')
    repo.set_head(scene.id, 'draft', ref.id, repo.get_scene(scene.id).revision)
    return ref


def ghost_over(repo, scene, source):
    save_ghost_rewrite(repo, scene.id, source_draft_id=source.id, text=AUTHOR, content_format='plain',
        expected_revision=repo.get_scene(scene.id).revision,
        client_stats={'peeks': 0, 'peek_ms': 0, 'pastes_blocked': 0, 'blocks_skipped': 0})


def make_stale(repo, scene):
    """A dependency of the author text changes (the scene title is in its snapshot), so the text is stale."""
    repo.update_scene_metadata(scene.id, {'title': 'Нова назва'}, repo.get_scene(scene.id).revision)
    assert repo.get_version(repo.get_scene(scene.id).heads['draft']).stale


def test_batch_decision_table(tmp_path):
    repo, story, scenes, _, _ = book(tmp_path, 1)
    scene = scenes[0]
    assert batch_decision(repo, repo.get_scene(scene.id)) == 'run'
    source = outline_head(repo, scene)
    assert batch_decision(repo, repo.get_scene(scene.id)) == 'stop_outline'
    ghost_over(repo, scene, source)
    assert batch_decision(repo, repo.get_scene(scene.id)) == 'skip'
    make_stale(repo, scene)
    assert batch_decision(repo, repo.get_scene(scene.id)) == 'stop_stale'


def test_remaining_stops_before_unwritten_outline(tmp_path):
    repo, story, scenes, worker, calls = book(tmp_path)
    outline_head(repo, scenes[1])
    run = worker.enqueue(RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='remaining'), 'outline-stop')
    worker._execute(run.id)
    current = worker.get_run(run.id)
    assert current.state == 'needs_review' and current.error == OUTLINE_BATCH_STOP
    assert current.tasks[current.cursor] == {'scene_id': scenes[1].id, 'stage': 'brief'}
    assert {c.scene_id for c in calls} == {scenes[0].id}
    assert repo.get_scene(scenes[0].id).heads.get('memory')


def test_resume_after_author_text_skips_brief_and_draft(tmp_path):
    repo, story, scenes, worker, calls = book(tmp_path, 2)
    source = outline_head(repo, scenes[1])
    run = worker.enqueue(RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='remaining'), 'outline-resume')
    worker._execute(run.id)
    assert worker.get_run(run.id).error == OUTLINE_BATCH_STOP
    ghost_over(repo, scenes[1], source)
    before = len(calls)
    worker.resume(run.id)
    worker._execute(run.id)
    later = [c for c in calls[before:] if c.scene_id == scenes[1].id]
    assert [c.stage for c in later] == ['edit'], [c.stage for c in later]
    assert later[0].settings.edit_mode == 'diff'
    reused = [e for e in worker.list_events(run.id) if e.type == 'reused' and e.data.get('scene_id') == scenes[1].id]
    assert [e.data['stage'] for e in reused] == ['brief', 'draft'] and all(e.data['outline_mode'] for e in reused)
    assert worker.get_run(run.id).state == 'needs_review', 'errors-only edit ends in a review of the changes'


def test_stale_author_text_stops(tmp_path):
    repo, story, scenes, worker, calls = book(tmp_path, 2)
    ghost_over(repo, scenes[1], outline_head(repo, scenes[1]))
    make_stale(repo, scenes[1])
    with pytest.raises(ValueError, match=AUTHOR_TEXT_STALE_STOP):  # the first scene of a run is refused before the queue
        worker.enqueue(RunRequest(story_id=story.id, scene_id=scenes[1].id, mode='scene'), 'outline-stale-first')
    run = worker.enqueue(RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='remaining'), 'outline-stale')
    worker._execute(run.id)
    current = worker.get_run(run.id)
    assert current.state == 'needs_review' and current.error == AUTHOR_TEXT_STALE_STOP
    assert {c.scene_id for c in calls} == {scenes[0].id}


def test_readiness_reports_stops_and_skips(tmp_path):
    repo, story, scenes, worker, _ = book(tmp_path)
    plain = worker.readiness(story.id, scenes[0].id)['operations']['remaining']
    outline_head(repo, scenes[0])
    first = worker.readiness(story.id, scenes[0].id)['operations']['remaining']
    assert first['ready'] is False and first['reason'] == OUTLINE_BATCH_STOP
    ghost_over(repo, scenes[0], repo.get_version(repo.get_scene(scenes[0].id).heads['draft']))
    outline_head(repo, scenes[2])
    later = worker.readiness(story.id, scenes[0].id)['operations']['remaining']
    assert later['calls'] == plain['calls'] - 2, (later['calls'], plain['calls'])
    assert any('пропущено' in w for w in later['warnings']), later['warnings']
    assert any(OUTLINE_BATCH_STOP in w and '3' in w for w in later['warnings']), later['warnings']


def test_stage_mode_ignores_batch_decision(tmp_path):
    repo, story, scenes, worker, calls = book(tmp_path, 1)
    ghost_over(repo, scenes[0], outline_head(repo, scenes[0]))
    brief = repo.save_version(story.id, scenes[0].id, 'brief', json.dumps({'objective': 'Сцена', 'beats': ['Подія']}), [])
    repo.set_head(scenes[0].id, 'brief', brief.id, repo.get_scene(scenes[0].id).revision)
    run = worker.enqueue(RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='stage', stage='draft'), 'outline-stage')
    worker._execute(run.id)
    assert [c.stage for c in calls] == ['draft'], worker.get_run(run.id).error


def set_cursor(worker, run_id, scene_id, stage):
    with worker.condition:
        run = worker.get_run(run_id)
        run.cursor = run.tasks.index({'scene_id': scene_id, 'stage': stage})
        worker._save(run)


def test_resume_at_draft_cursor_asks_batch_decision(tmp_path):
    """Final review I2: a run paused or failed at a scene's draft still stops before an unwritten outline and skips the
    draft of author text, instead of replacing the author's head with model prose."""
    repo, story, scenes, worker, calls = book(tmp_path, 1)
    run = worker.enqueue(RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene'), 'outline-draft-cursor')
    source = outline_head(repo, scenes[0])
    set_cursor(worker, run.id, scenes[0].id, 'draft')
    worker._execute(run.id)
    current = worker.get_run(run.id)
    assert current.state == 'needs_review' and current.error == OUTLINE_BATCH_STOP
    assert calls == [] and repo.get_scene(scenes[0].id).heads['draft'] == source.id
    ghost_over(repo, scenes[0], source)
    author = repo.get_scene(scenes[0].id).heads['draft']
    worker.resume(run.id)
    worker._execute(run.id)
    assert [c.stage for c in calls] == ['edit'], [c.stage for c in calls]
    assert repo.get_scene(scenes[0].id).heads['draft'] == author and repo.get_scene(scenes[0].id).outline_mode


def test_readiness_predicts_stale_after_earlier_scene(tmp_path):
    """Final review I3: an earlier scene of the same run changes what later author text depends on, so the preview
    predicts the stale stop the worker will make, not a skip."""
    repo, story, scenes, worker, _ = book(tmp_path, 2)
    ghost_over(repo, scenes[1], outline_head(repo, scenes[1]))
    later = worker.readiness(story.id, scenes[0].id)['operations']['remaining']
    assert later['ready'] is True
    assert not any('пропущено' in w for w in later['warnings']), later['warnings']
    assert any(AUTHOR_TEXT_STALE_STOP in w and '2' in w for w in later['warnings']), later['warnings']


def test_resume_readiness_follows_batch_decision(tmp_path):
    """Final review I4: the resume preview refuses an unwritten outline up front and leaves out the skipped calls."""
    repo, story, scenes, worker, _ = book(tmp_path, 2)
    source = outline_head(repo, scenes[1])
    run = worker.enqueue(RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='remaining'), 'outline-resume-preview')
    worker._execute(run.id)
    stopped = worker.run_readiness(run.id)
    assert stopped['ready'] is False and stopped['reason'] == OUTLINE_BATCH_STOP
    ghost_over(repo, scenes[1], source)
    resumed = worker.run_readiness(run.id)
    current = worker.get_run(run.id)
    left = len(current.tasks) - current.cursor
    assert resumed['ready'] is True, resumed['reason']
    assert resumed['calls'] == left - 2 and any('пропущено' in w for w in resumed['warnings']), resumed


def test_resume_readiness_of_loop_run_reads_the_skipped_scene(tmp_path):
    """Cross-review 1: the UI runs batches with the edit loop; after the skip its readiness reads the author text of the
    stopped scene, not the run's first scene."""
    repo, story, scenes, worker, _ = book(tmp_path, 2)
    run = worker.enqueue(RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='remaining', edit_workflow='loop'), 'outline-loop')
    ghost_over(repo, scenes[1], outline_head(repo, scenes[1]))
    set_cursor(worker, run.id, scenes[1].id, 'brief')  # as if stopped there, then written by the author
    resumed = worker.run_readiness(run.id)
    assert resumed['ready'] is True, resumed['reason']
    assert resumed['editor_source_version_id'] == repo.get_scene(scenes[1].id).heads['draft']


def test_resume_tasks_only_edit_or_memory_change_heads(tmp_path):
    """Cross-review 5: an evaluation still to run writes no heads, so the next scene's author text stays a skip."""
    from storygen.generation.readiness import _outline_resume_tasks
    repo, story, scenes, _, _ = book(tmp_path, 2)
    ghost_over(repo, scenes[1], outline_head(repo, scenes[1]))
    rest = [{'scene_id': scenes[1].id, 'stage': stage} for stage in ['brief', 'draft', 'edit', 'memory']]
    notes = []
    kept = _outline_resume_tasks(repo, [{'scene_id': scenes[0].id, 'stage': 'evaluate'}, *rest], notes)
    assert [t['stage'] for t in kept] == ['evaluate', 'edit', 'memory'] and 'пропущено' in notes[0]
    notes = []
    kept = _outline_resume_tasks(repo, [{'scene_id': scenes[0].id, 'stage': 'memory'}, *rest], notes)
    assert [t['stage'] for t in kept] == ['memory'] and AUTHOR_TEXT_STALE_STOP in notes[0]


def test_readiness_of_skipped_first_scene_needs_no_plan(tmp_path):
    """Cross-review 4: the brief of author text is skipped, so an empty plan does not refuse the run."""
    repo, story, scenes, worker, _ = book(tmp_path, 1)
    repo.update_scene_plan(scenes[0].id, '', repo.get_scene(scenes[0].id).revision)
    ghost_over(repo, scenes[0], outline_head(repo, scenes[0]))
    shown = worker.readiness(story.id, scenes[0].id)['operations']['scene']
    assert 'план' not in (shown['reason'] or ''), shown['reason']

