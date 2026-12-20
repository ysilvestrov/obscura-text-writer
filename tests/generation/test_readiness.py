import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.domain import StoryCreate, SceneCreate
from storygen.generation.worker import RunCoordinator, RunRequest
from storygen.providers.models import RoleSettings, ProviderSettings
from storygen.storage.repository import Repository


def setup_story(tmp_path):
    repo=Repository(tmp_path)
    story=repo.create_story(StoryCreate(title='Готовність'))
    scene=repo.create_scene(story.id,SceneCreate(title='Початок',beats='Початок історії'))
    for role in ['planner','writer','editor','memory']:
        save_role_settings(repo,story.id,role,RoleSettings(provider=ProviderSettings(model=role)),repo.get_story(story.id).revision)
    return repo,story,scene,RunCoordinator(repo)


def test_invalid_stage_is_rejected_before_queue_and_model_call(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    with pytest.raises(ValueError,match='попередній етап'):
        worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='stage',stage='draft'),'missing')
    assert worker.list_runs()==[]


def test_scene_preflight_allows_outputs_produced_by_earlier_tasks(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'),'whole')
    assert [task['stage'] for task in run.tasks]==['brief','draft','edit','memory']


def test_preflight_requires_all_roles_used_but_single_stage_only_one(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    with repo.db.connection() as db:
        db.execute("DELETE FROM role_settings WHERE story_id=? AND role='writer'",(story.id,))
    worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='stage',stage='brief'),'one')
    with pytest.raises(ValueError,match='writer'):
        worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'),'whole')


def test_readiness_reports_only_requested_roles_and_rebuild_missing_prose(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    result=worker.readiness(story.id,scene.id)
    assert list(result['operations']['prepare']['roles'])==['planner']
    assert list(result['operations']['memory']['roles'])==['memory']
    assert result['operations']['brief']['ready']
    assert not result['operations']['draft']['ready']
    assert not result['operations']['rebuild_memory']['ready']


def test_idempotent_replay_returns_existing_run_after_inputs_change(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    request=RunRequest(story_id=story.id,scene_id=scene.id,mode='stage',stage='brief')
    first=worker.enqueue(request,'same')
    with repo.db.connection() as db:
        db.execute('DELETE FROM role_settings WHERE story_id=?',(story.id,))
    assert worker.enqueue(request,'same').id==first.id


def test_stale_selected_input_is_rejected_before_queue(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    # VALID-LINKS: a brief the author wrote is never stale; a stale draft (legacy flag, not a link head) still is.
    brief=repo.save_version(story.id,scene.id,'brief','Завдання',[])
    scene=repo.set_head(scene.id,'brief',brief.id,scene.revision)
    draft=repo.save_version(story.id,scene.id,'draft','Чернетка',[brief.id])
    repo.set_head(scene.id,'draft',draft.id,scene.revision)
    with repo.db.connection() as db:
        draft.stale=True
        db.execute('UPDATE versions SET payload=? WHERE id=?',(draft.model_dump_json(),draft.id))
    with pytest.raises(ValueError,match='застарілий'):
        worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='stage',stage='edit'),'stale')
    assert worker.list_runs()==[]


def test_disabled_evaluator_skips_previously_queued_task_without_gateway(tmp_path):
    from storygen.evaluation.models import EvaluatorConfig
    from storygen.evaluation.story_adapter import EvaluationSettings, save_evaluation_settings
    repo,story,scene,worker=setup_story(tmp_path)
    settings=EvaluationSettings(config=EvaluatorConfig(provider='local',model='judge',max_input_chars=10000),policy='report')
    save_evaluation_settings(repo,story.id,settings)
    run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'),'auto')
    run.cursor=len(run.tasks)-1;run.state='running';worker._save(run)
    save_evaluation_settings(repo,story.id,settings.model_copy(update={'policy':'off'}))
    def forbidden(_):raise AssertionError('Disabled evaluator must never create a gateway')
    worker.evaluator_factory=forbidden
    worker._evaluate(run)
    assert worker.get_run(run.id).cursor==len(run.tasks)
    assert worker.list_events(run.id)[-1].type=='evaluation_skipped'


def test_prepare_requires_authored_sources_and_brief_requires_scene_plan(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    assert not worker.readiness(story.id,scene.id)['operations']['prepare']['ready']
    empty=repo.create_scene(story.id,SceneCreate(title='Без плану'))
    result=worker.readiness(story.id,empty.id)['operations']['brief']
    assert not result['ready'] and 'план' in result['reason']


def test_resume_preflight_checks_pending_roles_only(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'),'pending')
    run.state='paused';worker._save(run)
    with repo.db.connection() as db:
        db.execute("DELETE FROM role_settings WHERE story_id=? AND role='memory'",(story.id,))
    with pytest.raises(ValueError,match='memory'):
        worker.resume(run.id)
    assert worker.get_run(run.id).state=='paused'


@pytest.mark.req('MODEL-003')
def test_readiness_reports_missing_consent_before_run(tmp_path):
    from storygen.domain import ContentRating
    from storygen.providers.policy import endpoint
    import json
    repo,story,scene,worker=setup_story(tmp_path)
    cards={'schema_version':2,'id':'A','name':'Анна','entries':[{'id':'A0','text':'Вік: 30','availability':'timeless',
        'available_from_scene_id':None,'origin':'author','sources':[]}]}
    ref=repo.save_version(story.id,None,'character_cards',json.dumps([cards],ensure_ascii=False),[])
    repo.publish_story_material(story.id,'characters_version_id',ref.id,repo.get_story(story.id).revision)
    repo.update_story_rating(story.id,ContentRating(sexual=0,violence=1,themes=0),repo.get_story(story.id).revision)
    for role in ['planner','writer']:
        save_role_settings(repo,story.id,role,RoleSettings(provider=ProviderSettings(provider='openrouter',model='x/y')),repo.get_story(story.id).revision)
    prepare=worker.readiness(story.id,scene.id,operation='prepare')['operations']['prepare']
    brief=worker.readiness(story.id,scene.id,operation='brief')['operations']['brief']
    for result,label in [(prepare,'Драматург'),(brief,'Драматург')]:
        assert not result['ready'] and 'не має позначки Uncensored' in result['reason'] and '0/1/0' in result['reason']
        assert label in result['reason']
    with pytest.raises(ValueError,match='не має позначки Uncensored'):
        worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'),'consent')
    assert worker.list_runs()==[]
    s=ProviderSettings(provider='openrouter',model='x/y')
    repo.model_policy('set_consent',role='planner',provider='openrouter',base_url=endpoint(s),model='x/y')
    brief=worker.readiness(story.id,scene.id,operation='brief')['operations']['brief']
    assert 'Uncensored' not in (brief['reason'] or '')
    whole=worker.readiness(story.id,scene.id,operation='scene')['operations']['scene']
    assert 'Белетрист' in whole['reason']  # writer still needs its own consent


def _variant_writer(model='venice/free'):
    from storygen.providers.models import RoleVariant
    return RoleSettings(provider=ProviderSettings(model='writer'),
        low_rating_variant=RoleVariant(provider=ProviderSettings(provider='openrouter',model=model)))


@pytest.mark.req('MODEL-001')
def test_readiness_lists_variant_and_checks_its_budget(tmp_path):
    from storygen.domain import ContentRating
    from storygen.providers.policy import endpoint
    repo,story,scene,worker=setup_story(tmp_path)
    repo.update_story_rating(story.id,ContentRating(sexual=0,violence=1,themes=0),repo.get_story(story.id).revision)
    writer=_variant_writer()
    save_role_settings(repo,story.id,'writer',writer,repo.get_story(story.id).revision)
    variant=writer.low_rating_variant.provider
    repo.model_policy('set_consent',role='writer',provider='openrouter',base_url=endpoint(variant),model='venice/free')
    from storygen.generation.readiness import preview
    result=preview(repo,RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'))
    assert result['roles']['writer_low_rating']=={'provider':'openrouter','model':'venice/free'}
    assert result['roles']['writer']['model']=='writer'
    assert not result['ready'] and result['reason']=='Спершу задайте явний ліміт бюджету в налаштуваннях'
    assert preview(repo,RunRequest(story_id=story.id,scene_id=scene.id,mode='stage',stage='edit'))['roles'].get('writer_low_rating') is None


@pytest.mark.req('MODEL-001')
def test_readiness_rejects_empty_variant_model(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    save_role_settings(repo,story.id,'writer',_variant_writer(' '),repo.get_story(story.id).revision)
    from storygen.generation.readiness import preview
    result=preview(repo,RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'))
    assert not result['ready'] and 'сцен 0–1' in result['reason']


@pytest.mark.req('MODEL-001')
def test_readiness_skips_variant_for_level_two_targets(tmp_path):
    from storygen.domain import ContentRating
    repo,story,scene,worker=setup_story(tmp_path)
    repo.update_story_rating(story.id,ContentRating(sexual=0,violence=2,themes=0),repo.get_story(story.id).revision)
    save_role_settings(repo,story.id,'writer',_variant_writer(),repo.get_story(story.id).revision)
    from storygen.generation.readiness import preview
    result=preview(repo,RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'))
    assert 'writer_low_rating' not in result['roles']


@pytest.mark.req('MODEL-001')
def test_resume_preview_lists_variant_and_checks_its_budget(tmp_path):
    from storygen.domain import ContentRating
    from storygen.generation.readiness import pending_preview
    from storygen.providers.policy import endpoint
    repo,story,scene,worker=setup_story(tmp_path)
    repo.update_story_rating(story.id,ContentRating(sexual=0,violence=1,themes=0),repo.get_story(story.id).revision)
    run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'),'resume-variant')
    run.state='paused';worker._save(run)
    writer=_variant_writer()  # local main writer, paid variant
    save_role_settings(repo,story.id,'writer',writer,repo.get_story(story.id).revision)
    repo.model_policy('set_consent',role='writer',provider='openrouter',base_url=endpoint(writer.low_rating_variant.provider),model='venice/free')
    result=pending_preview(repo,worker.get_run(run.id))
    assert result['roles']['writer_low_rating']=={'provider':'openrouter','model':'venice/free'}
    assert not result['ready'] and result['reason']=='Спершу задайте явний ліміт бюджету в налаштуваннях'


@pytest.mark.req('MODEL-001')
def test_resume_preview_rejects_empty_variant_model_for_a_later_draft_task(tmp_path):
    from storygen.domain import ContentRating
    from storygen.generation.readiness import pending_preview
    repo,story,scene,worker=setup_story(tmp_path)
    repo.update_story_rating(story.id,ContentRating(sexual=0,violence=1,themes=0),repo.get_story(story.id).revision)
    run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'),'resume-empty-variant')
    run.state='paused';worker._save(run)
    assert run.tasks[run.cursor]['stage']=='brief' and any(t['stage']=='draft' for t in run.tasks[run.cursor+1:])
    save_role_settings(repo,story.id,'writer',_variant_writer('   '),repo.get_story(story.id).revision)
    result=pending_preview(repo,worker.get_run(run.id))
    assert not result['ready'] and result['reason']=='Не задано модель Белетриста для сцен 0–1'


def setup_book(tmp_path,count):
    repo,story,first,worker=setup_story(tmp_path)
    scenes=[first]+[repo.create_scene(story.id,SceneCreate(title=f'Сцена {i+2}',beats=f'План сцени {i+2}')) for i in range(count-1)]
    return repo,story,scenes,worker


def test_stage_preview_bounds_one_automatic_retry_for_its_scene(tmp_path):
    # Stage auto-retry spec §3: one model stage of one scene, plus at most one retry of that scene.
    from storygen.generation.readiness import preview
    repo,story,scene,worker=setup_story(tmp_path)
    result=preview(repo,RunRequest(story_id=story.id,scene_id=scene.id,mode='stage',stage='brief'))
    assert result['ready'] is True,result['reason']
    assert (result['calls'],result['auto_retries'])==(2,1)


def test_remaining_preview_bounds_one_automatic_retry_per_scene(tmp_path):
    # Three scenes, four stages each, and one retry per scene: 12 + 3.
    from storygen.generation.readiness import preview
    repo,story,scenes,worker=setup_book(tmp_path,3)
    result=preview(repo,RunRequest(story_id=story.id,scene_id=scenes[0].id,mode='remaining'))
    assert result['ready'] is True,result['reason']
    assert (result['calls'],result['auto_retries'])==(15,3)


def test_modes_outside_the_main_loop_bound_no_automatic_retry(tmp_path):
    from storygen.generation.readiness import preview
    repo,story,scene,worker=setup_story(tmp_path)
    result=preview(repo,RunRequest(story_id=story.id,scene_id=scene.id,mode='memory_carry'))
    assert (result['calls'],result['auto_retries'])==(0,0)


def test_resume_preview_leaves_out_the_retry_a_scene_has_spent(tmp_path):
    # Spec §3: the resume counts the targets of the tasks left, without those in run.auto_retried.
    from storygen.generation.readiness import pending_preview
    repo,story,scenes,worker=setup_book(tmp_path,3)
    run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scenes[0].id,mode='remaining'),'spent')
    # The first brief failed twice: the run stopped at its cursor with the retry of scene 1 spent.
    run.state='failed';run.auto_retried=[scenes[0].id];worker._save(run)
    result=pending_preview(repo,worker.get_run(run.id))
    assert result['ready'] is True,result['reason']
    assert (result['calls'],result['auto_retries'])==(14,2)


def test_run_readiness_counts_no_retry_when_every_target_left_has_spent_it(tmp_path):
    repo,story,scene,worker=setup_story(tmp_path)
    run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'),'all-spent')
    run.state='failed';run.auto_retried=[scene.id];worker._save(run)
    result=worker.run_readiness(run.id)
    assert result['ready'] is True,result['reason']
    assert (result['calls'],result['auto_retries'])==(4,0)


def test_resume_preview_counts_a_retry_for_each_target_not_yet_spent(tmp_path):
    from storygen.generation.readiness import pending_preview
    repo,story,scenes,worker=setup_book(tmp_path,2)
    run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scenes[0].id,mode='remaining'),'none-spent')
    run.state='paused';worker._save(run)
    result=pending_preview(repo,worker.get_run(run.id))
    assert result['ready'] is True,result['reason']
    assert (result['calls'],result['auto_retries'])==(10,2)


def test_prepare_preview_bounds_one_automatic_retry(tmp_path):
    # Spec §3: prepare is one target, keyed 'prepare'.
    from storygen.authoring.imports import SourceFile, import_sources
    from storygen.generation.readiness import preview
    repo,story,scene,worker=setup_story(tmp_path)
    import_sources(repo,story.id,[SourceFile(name='plan.md',raw='Іва чекає на пристані.'.encode(),kind='source_plan')])
    result=preview(repo,RunRequest(story_id=story.id,mode='prepare'))
    assert result['ready'] is True,result['reason']
    assert (result['calls'],result['auto_retries'])==(2,1)


def test_evaluate_preview_bounds_no_automatic_retry(tmp_path):
    # Spec §3: the evaluator is not a stage of the main loop; its preview falls through the scene checks unchanged.
    from storygen.generation.readiness import preview
    repo,story,scene,worker=setup_story(tmp_path)
    result=preview(repo,RunRequest(story_id=story.id,scene_id=scene.id,mode='evaluate'))
    assert (result['calls'],result['auto_retries'])==(4,0)
