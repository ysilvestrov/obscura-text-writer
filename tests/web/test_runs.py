import threading
from fastapi.testclient import TestClient
from storygen.application.settings import AppSettings
from storygen.web.app import create_app
from storygen.domain import StoryCreate, SceneCreate
from storygen.authoring.blueprints import save_role_settings
from storygen.providers.models import RoleSettings, ProviderSettings
from storygen.providers.streaming import GenerationEvent
from tests.generation.run_waits import wait_for


def test_cancel_request_fences_a_late_enqueue(tmp_path):
    app=create_app(AppSettings(data_dir=tmp_path)); repo=app.state.repo
    story=repo.create_story(StoryCreate(title='Приклад')); scene=repo.create_scene(story.id,SceneCreate(title='Сцена',beats='Ранок'))
    payload={'request_id':'cancel-before-enqueue','request':{'story_id':story.id,'scene_id':scene.id,'mode':'stage','stage':'brief'}}
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        stopped=client.post('/api/runs/cancel-request',json=payload)
        assert stopped.status_code==200 and stopped.json()['state']=='cancelled'
        late=client.post('/api/runs',json=payload)
        assert late.status_code==200 and late.json()['id']==stopped.json()['id'] and late.json()['state']=='cancelled'
        assert len(repo.list_runs(story.id))==1
        assert client.post(f"/api/runs/{late.json()['id']}/resume",json={'repeat_interrupted':True}).status_code==400
        changed={**payload,'request':{**payload['request'],'stage':'draft'}}
        assert client.post('/api/runs/cancel-request',json=changed).status_code==409


def test_run_preserves_planned_model_metadata_across_settings_changes(tmp_path):
    app=create_app(AppSettings(data_dir=tmp_path))
    repo=app.state.repo; story=repo.create_story(StoryCreate(title='Приклад')); scene=repo.create_scene(story.id,SceneCreate(title='Сцена',beats='Ранок'))
    save_role_settings(repo,story.id,'planner',RoleSettings(provider=ProviderSettings(model='planned-model')),repo.get_story(story.id).revision)
    from storygen.generation.worker import RunRequest
    run=app.state.coordinator.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='stage',stage='brief'),'planned-metadata')
    save_role_settings(repo,story.id,'planner',RoleSettings(provider=ProviderSettings(model='later-model')),repo.get_story(story.id).revision)
    saved=repo.get_run(run.id)
    # the brief and its possible automatic retry
    assert saved.planned_telemetry == {'roles':{'planner':{'provider':'local','model':'planned-model'}},'calls':2}


def test_planned_telemetry_includes_evaluator_when_count_includes_it(tmp_path,monkeypatch):
    app=create_app(AppSettings(data_dir=tmp_path));repo=app.state.repo
    story=repo.create_story(StoryCreate(title='Приклад'));scene=repo.create_scene(story.id,SceneCreate(title='Сцена',beats='Ранок'))
    from storygen.generation.worker import RunRequest
    from storygen.generation import readiness
    monkeypatch.setattr(readiness,'preview',lambda *_:{'ready':True,'roles':{'writer':{'provider':'local','model':'writer'}},'calls':2,'evaluator':{'provider':'local','model':'judge'}})
    run=app.state.coordinator.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='scene'),'with-evaluator')
    assert run.planned_telemetry['evaluator']=={'provider':'local','model':'judge'}
    assert run.planned_telemetry['calls']==2


def test_run_returns_id_without_waiting_for_model(tmp_path):
    entered=threading.Event();release=threading.Event()
    class Gateway:
        def stream(self,context,cancel):
            entered.set();release.wait()
            yield GenerationEvent(type='cancelled')
    app=create_app(AppSettings(data_dir=tmp_path),gateway_factory=lambda _:Gateway())
    repo=app.state.repo;story=repo.create_story(StoryCreate(title='Веб'));scene=repo.create_scene(story.id,SceneCreate(title='Сцена',beats='Ранок у бібліотеки'))
    save_role_settings(repo,story.id,'planner',RoleSettings(provider=ProviderSettings(model='actual-id')),repo.get_story(story.id).revision)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        try:
            response=client.post('/api/runs',json={'request_id':'web','request':{'story_id':story.id,'scene_id':scene.id,'mode':'stage','stage':'brief'}})
            assert response.status_code==200 and response.json()['id']
            run_id=response.json()['id']
            wait_for(app.state.coordinator,run_id,entered.is_set)
            events=app.state.coordinator.list_events(run_id)
            replay=client.get(f'/api/runs/{run_id}/events?once=true',headers={'Last-Event-ID':str(events[0].seq)}).text
            assert 'id: 1\n' not in replay and 'stage_started' in replay
            assert app.state.coordinator.get_run(run_id).state=='running'
            client.post(f'/api/runs/{run_id}/cancel',json={})
            assert client.get(f'/api/runs/{run_id}').json()['run']['state']=='cancellation_requested'
        finally:release.set()


def test_readiness_and_queue_share_prerequisite_reasons(tmp_path):
    app=create_app(AppSettings(data_dir=tmp_path))
    repo=app.state.repo;story=repo.create_story(StoryCreate(title='Передумови'));scene=repo.create_scene(story.id,SceneCreate(title='Сцена'))
    save_role_settings(repo,story.id,'writer',RoleSettings(provider=ProviderSettings(model='writer-only')),repo.get_story(story.id).revision)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        preview=client.get(f'/api/stories/{story.id}/readiness?scene_id={scene.id}')
        assert preview.status_code==200
        draft=preview.json()['operations']['draft']
        assert not draft['ready'] and list(draft['roles'])==['writer']
        response=client.post('/api/runs',json={'request_id':'reject','request':{'story_id':story.id,'scene_id':scene.id,'mode':'stage','stage':'draft'}})
        assert response.status_code==400 and draft['reason'] in response.json()['detail']
        assert app.state.coordinator.list_runs()==[]


def test_partial_reload_tolerates_incomplete_utf8_tail_during_append(tmp_path):
    from storygen.domain import StageAttempt
    from storygen.generation.worker import RunRequest
    app = create_app(AppSettings(data_dir=tmp_path))
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Потік'))
    scene = repo.create_scene(story.id, SceneCreate(title='Ранок', beats='Ранок'))
    save_role_settings(repo, story.id, 'planner', RoleSettings(provider=ProviderSettings(model='offline')), repo.get_story(story.id).revision)
    run = app.state.coordinator.enqueue(RunRequest(story_id=story.id, scene_id=scene.id, mode='stage', stage='brief'), 'utf8')
    attempt = StageAttempt(id='utf8-attempt', run_id=run.id, story_id=story.id, scene_id=scene.id, stage='brief', context={}, partial_path='partial.txt')
    repo.save_attempt(attempt)
    repo.files.write('partial.txt', 'Текст '.encode('utf-8') + b'\xd1')
    # No lifespan/worker: model calls are unnecessary to exercise the reload API.
    client = TestClient(app, base_url='http://127.0.0.1:8765')
    response = client.get(f'/api/runs/{run.id}')
    assert response.status_code == 200 and response.json()['partial'] == 'Текст '
    repo.files.write('partial.txt', 'Текст ї'.encode('utf-8'))
    assert client.get(f'/api/runs/{run.id}').json()['partial'] == 'Текст ї'


def test_batched_sse_replay_respects_both_cursors(tmp_path):
    import json
    from storygen.generation.worker import RunRequest
    from storygen.generation.stream_buffer import StreamBuffer
    app = create_app(AppSettings(data_dir=tmp_path))
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Replay'))
    scene = repo.create_scene(story.id, SceneCreate(title='Ранок', beats='Ранок'))
    save_role_settings(repo, story.id, 'planner', RoleSettings(provider=ProviderSettings(model='offline')), repo.get_story(story.id).revision)
    worker = app.state.coordinator
    run = worker.enqueue(RunRequest(story_id=story.id, scene_id=scene.id, mode='stage', stage='brief'), 'replay')
    def checkpoint(text):
        worker.event(run.id, 'delta', {'text': text})
    with StreamBuffer(repo.files.open_partial('partial.txt'), checkpoint, clock=lambda: 0) as buffer:
        for text in ['Перша ', 'частина']:
            buffer.append(text)
        buffer.flush()
        buffer.append(' — друга частина')
    client = TestClient(app, base_url='http://127.0.0.1:8765')
    def replay(after, header):
        response = client.get(f'/api/runs/{run.id}/events?once=true&after={after}', headers={'Last-Event-ID': str(header)})
        assert response.status_code == 200
        return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
    first = replay(0, 1)
    assert [e['data']['text'] for e in first] == ['Перша частина', ' — друга частина']
    assert [e['seq'] for e in first] == [2, 3]
    assert replay(2, 1) == first[1:]
    assert replay(1, 2) == first[1:]
    assert replay(0, 3) == []


def test_readiness_filters_operations_without_changing_existing_contract(tmp_path, monkeypatch):
    app=create_app(AppSettings(data_dir=tmp_path));repo=app.state.repo
    story=repo.create_story(StoryCreate(title='Приклад'));scene=repo.create_scene(story.id,SceneCreate(title='Сцена'))
    from storygen.generation import readiness
    seen=[];views=[]
    def probe(repo, request, view=None):
        views.append(view)
        name=request.stage if request.mode=='stage' else request.mode
        seen.append(name)
        return {'ready':True,'name':name}
    monkeypatch.setattr(readiness,'preview',probe)
    client=TestClient(app,base_url='http://127.0.0.1:8765')
    url=f'/api/stories/{story.id}/readiness?scene_id={scene.id}'
    selected=client.get(url+'&operation=draft')
    assert selected.status_code==200 and list(selected.json()['operations'])==['draft'] and seen==['draft']
    seen.clear()
    full=client.get(url)
    assert full.status_code==200 and len(full.json()['operations'])==9 and len(seen)==9
    assert views[-9:][0] is not None and all(v is views[-9] for v in views[-9:])
    seen.clear()
    invalid=client.get(url+'&operation=invalid')
    assert invalid.status_code==422 and seen==[]


def test_book_audit_run_checks_the_plan_fingerprint(tmp_path):
    from tests.generation.test_audit_context import auditor
    from tests.generation.test_audit_verdict import unchecked_scene
    repo,story,(scene,)=unchecked_scene(tmp_path)
    calls=[]
    class Gateway:
        def stream(self,context,cancel):
            calls.append(context)
            yield GenerationEvent(type='cancelled')
    app=create_app(AppSettings(data_dir=tmp_path),gateway_factory=lambda _:Gateway())
    url=f'/api/stories/{story.id}/readiness?operation=audit_story'
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        plan=client.get(url).json()['operations']['audit_story']
        assert plan['ready'] is True and plan['calls']==2 and len(plan['plan_fingerprint'])==64
        auditor(app.state.repo,story,provider=ProviderSettings(model='auditor-2'))
        request={'story_id':story.id,'mode':'audit','audit_scope':'story','audit_plan_fingerprint':plan['plan_fingerprint']}
        stale=client.post('/api/runs',json={'request_id':'stale-plan','request':request})
        assert stale.status_code==409 and stale.json()['detail_original']=='План перевірки змінився. Перегляньте його ще раз'
        missing=client.post('/api/runs',json={'request_id':'no-plan','request':{**request,'audit_plan_fingerprint':None}})
        assert missing.status_code==422
        assert [r for r in app.state.coordinator.list_runs() if r.request.mode=='audit']==[] and calls==[]


def test_get_run_includes_progress(tmp_path):
    app=create_app(AppSettings(data_dir=tmp_path))
    repo=app.state.repo; story=repo.create_story(StoryCreate(title='Приклад')); scene=repo.create_scene(story.id,SceneCreate(title='Сцена',beats='Ранок'))
    from storygen.generation.worker import RunRequest
    save_role_settings(repo,story.id,'planner',RoleSettings(provider=ProviderSettings(model='planned-model')),repo.get_story(story.id).revision)
    run=app.state.coordinator.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='stage',stage='brief'),'progress-field')
    body=TestClient(app,base_url='http://127.0.0.1:8765').get(f'/api/runs/{run.id}').json()
    assert body['progress']['calls']=={'done':0,'planned':2}  # the brief and its possible automatic retry
    assert body['progress']['step']=={'stage':'brief'} and body['progress']['stopped'] is None


def test_get_run_survives_a_failing_progress(tmp_path,monkeypatch):
    """A broken progress computation is logged and gives progress=None; GET /api/runs/{id} never fails because of it."""
    import storygen.generation.run_progress as module
    app=create_app(AppSettings(data_dir=tmp_path))
    repo=app.state.repo; story=repo.create_story(StoryCreate(title='Приклад')); scene=repo.create_scene(story.id,SceneCreate(title='Сцена',beats='Ранок'))
    from storygen.generation.worker import RunRequest
    save_role_settings(repo,story.id,'planner',RoleSettings(provider=ProviderSettings(model='planned-model')),repo.get_story(story.id).revision)
    run=app.state.coordinator.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='stage',stage='brief'),'progress-broken')
    monkeypatch.setattr(module,'run_progress',lambda *_: (_ for _ in ()).throw(RuntimeError('boom')))
    response=TestClient(app,base_url='http://127.0.0.1:8765').get(f'/api/runs/{run.id}')
    assert response.status_code==200 and response.json()['progress'] is None and response.json()['run']['id']==run.id
