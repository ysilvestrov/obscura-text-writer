import io
import json
from pathlib import Path
from html.parser import HTMLParser
from PIL import Image
from fastapi.testclient import TestClient
import pytest

import storygen.web
from storygen.application.settings import AppSettings
from storygen.web.app import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(AppSettings(data_dir=tmp_path)),base_url='http://127.0.0.1:8765') as c:
        yield c


def test_publication_page_fields_signature_crud_and_cas(client):
    story=client.post('/api/stories',json={'title':'Моя книга'}).json()
    base=f"/api/stories/{story['id']}/publication"
    view=client.get(base).json()
    assert view['effective_title']=='Моя книга' and view['card']['revision']==0
    author=client.post('/api/publication-signatures',json={'display_name':'Тінь'}).json()
    data={'title':'Публічна назва','author_ids':[author['id']],'keywords':['місто'],'publisher':'Видавець','rights':'Текст прав'}
    body={'expected_revision':0,'data':data,'expected_signature_revisions':{author['id']:0}}
    assert client.put(base,json=body).status_code==200
    assert client.put(base,json=body).status_code==409
    patch={'expected_revision':0,'display_name':'Інша тінь','archived':True}
    assert client.patch('/api/publication-signatures/'+author['id'],json=patch).status_code==200
    assert client.patch('/api/publication-signatures/'+author['id'],json=patch).status_code==409
    assert not client.get('/api/publication-signatures').json()['signatures']
    assert len(client.get('/api/publication-signatures?include_archived=true').json()['signatures'])==1
    assert client.get(base).json()['authors'][0]['display_name']=='Інша тінь'
    page=client.get(f"/stories/{story['id']}/publication")
    assert page.status_code==200 and 'publication.js' in page.text
    for field in ['title','annotation','language','genres','keywords','cycle_title','cycle_number','publication_date','publisher','isbn','rights','source_language']:
        assert f'name="{field}"' in page.text


def test_cover_http_bounds_owner_and_save(client):
    story=client.post('/api/stories',json={'title':'Книга'}).json()
    other=client.post('/api/stories',json={'title':'Інша'}).json()
    base=f"/api/stories/{story['id']}/publication"
    output=io.BytesIO(); Image.new('RGB',(12,18),'red').save(output,format='PNG')
    response=client.post(base+'/cover',files={'file':('../../escape.jpg',output.getvalue(),'text/plain')})
    assert response.status_code==200
    asset=response.json()
    assert client.get(base).json()['cover'] is None  # Upload does not silently save dirty form.
    url=base+'/covers/'+asset['id']
    downloaded=client.get(url)
    assert downloaded.status_code==200 and downloaded.headers['content-type']=='image/png'
    assert client.get(f"/api/stories/{other['id']}/publication/covers/{asset['id']}").status_code==404
    assert client.post(base+'/cover',files={'file':('cover.svg',b'<svg/>','image/svg+xml')}).status_code==400
    assert client.post(base+'/cover',files={'file':('big.png',b'x'*(10*1024*1024+1),'image/png')}).status_code==413
    assert client.put(base,json={'expected_revision':0,'expected_signature_revisions':{},'data':{'cover_id':asset['id']}}).status_code==200
    assert client.get(base).json()['cover']['id']==asset['id']


def test_publication_invalid_fields_and_archived_story(client):
    story=client.post('/api/stories',json={'title':'Книга'}).json()
    base=f"/api/stories/{story['id']}/publication"
    assert client.put(base,json={'expected_revision':0,'data':{'isbn':'wrong'},'expected_signature_revisions':{}}).status_code==422
    client.app.state.repo.set_story_trashed(story['id'],story['revision'],False)
    assert client.get(base).status_code==404
    assert client.get(f"/stories/{story['id']}/publication").status_code==404


def test_suggestion_http_readiness_history_and_atomic_save(tmp_path):
    from tests.generation.test_publication_metadata import seeded,run_proposal
    repo,story=seeded(tmp_path)
    run_proposal(repo,story)
    with TestClient(create_app(AppSettings(data_dir=tmp_path)),base_url='http://127.0.0.1:8765') as c:
        base=f'/api/stories/{story.id}/publication'
        assert c.get(base+'/suggestions/readiness').json()['ready']
        proposal=c.get(base+'/suggestions').json()['proposals'][0]
        body={'expected_revision':0,'data':{'annotation':'Після перегляду'},'suggestion':{
            'attempt_id':proposal['attempt_id'],'fingerprint':proposal['fingerprint'],'fields':['annotation']}}
        assert c.put(base,json=body).status_code==200
        body['expected_revision']=1
        assert c.put(base,json=body).status_code==409
        assert c.get(base).json()['card']['annotation']=='Після перегляду'


def test_generate_cover_http(client):
    story=client.post('/api/stories',json={'title':'Маяк'}).json()
    url=f"/api/stories/{story['id']}/publication/cover/generate"
    asset=client.post(url,json={'palette':'paper','title':'Незбережена назва'}).json()
    assert (asset['width'],asset['height'],asset['mime_type'])==(1600,2560,'image/png')
    assert client.get(f"/api/stories/{story['id']}/publication/covers/{asset['id']}").status_code==200
    assert client.get(f"/api/stories/{story['id']}/publication").json()['card']['cover_id'] is None
    assert client.post(url,json={'palette':'neon'}).status_code==422
    assert client.post(url,json={'palette':'ink','author_ids':['f'*32]}).status_code==404


def test_generate_cover_strips_text_before_limits(client):
    story=client.post('/api/stories',json={'title':'Маяк'}).json()
    response=client.post(f"/api/stories/{story['id']}/publication/cover/generate",
        json={'palette':'ink','title':'Н'*300+'  ','cycle_title':' Цикл ','language':' uk '})
    assert response.status_code==200
    assert response.json()['width']==1600


CHAT_ORIGIN={'client':'Claude Desktop','model':'test-model'}
NO_PROSE={'value':'unknown','reason':'no_prose','scenes':{},'ai_share':None}


def hint_workspace(tmp_path,titles=('Ранок',)):
    from storygen.domain import SceneCreate, StoryCreate
    app=create_app(AppSettings(data_dir=tmp_path));repo=app.state.repo
    story=repo.create_story(StoryCreate(title='Підказка'))
    scenes=[repo.create_scene(story.id,SceneCreate(title=title,beats='Анна знаходить лист.')) for title in titles]
    return app,repo,story,scenes


def chat_draft(client,scene_id,text):
    """A draft from a chat client, as MCP save_draft sends it (MCP-BRIDGE)."""
    from storygen.generation.dependencies import writing_fingerprint
    repo=client.app.state.repo;scene=repo.get_scene(scene_id)
    response=client.post(f'/api/scenes/{scene_id}/draft',json={'text':text,'expected_revision':scene.revision,
        'content_format':'markdown','expected_context_fingerprint':writing_fingerprint(repo,scene),
        'external_origin':CHAT_ORIGIN,'expected_draft_version_id':scene.heads.get('draft')})
    assert response.status_code==200,response.text
    return response.json()['version']


def author_draft(client,scene_id,text):
    scene=client.app.state.repo.get_scene(scene_id)
    response=client.post(f'/api/scenes/{scene_id}/draft',json={'text':text,'expected_revision':scene.revision})
    assert response.status_code==200,response.text
    return response.json()['version']


def take_prose(client,scene_id,text,source_version_id=None):
    """The workbench's «take draft as prose» (source_version_id) or the author's own prose edit (None, as old clients)."""
    body={'text':text,'expected_revision':client.app.state.repo.get_scene(scene_id).revision,'source_version_id':source_version_id}
    response=client.post(f'/api/scenes/{scene_id}/prose',json=body)
    assert response.status_code==200,response.text
    return response.json()['version']


def hint(client,story_id):
    response=client.get(f'/api/stories/{story_id}/publication')
    assert response.status_code==200,response.text
    return response.json()['ai_involvement_hint']


def test_card_hint_chat_draft_taken_as_prose_is_generated(tmp_path):
    """R16-META-S05: a chat draft (external_origin) taken as prose unchanged is the model's text."""
    app,repo,story,(scene,)=hint_workspace(tmp_path)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        draft=chat_draft(client,scene.id,'Анна відчинила скриньку.')
        prose=take_prose(client,scene.id,'Анна відчинила скриньку.',draft['id'])
        assert (prose['kind'],prose['sha256'])==('manual',draft['sha256'])
        assert hint(client,story.id)=={'value':'generated','reason':'all_generated','scenes':{'generated':1},'ai_share':1.0}


def test_card_hint_author_draft_edited_by_author_is_manual(tmp_path):
    """R16-META-S05: the author's own draft taken and then rewritten by the author, with no model draft, is manual."""
    app,repo,story,(scene,)=hint_workspace(tmp_path)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        draft=author_draft(client,scene.id,'Анна відчинила скриньку.')
        take_prose(client,scene.id,'Анна відчинила скриньку.',draft['id'])
        take_prose(client,scene.id,'Анна повільно відчинила скриньку.')
        assert hint(client,story.id)=={'value':'manual','reason':'all_manual','scenes':{'manual':1},'ai_share':0.0}


def test_card_hint_model_draft_changed_by_author_counts_kept_words(tmp_path):
    """R16-META-S05: the author changed a model draft and kept the run «відчинила стару скриньку», 3 words of 7 (≈ 0.43);
    «Анна» alone is shorter than MIN_RUN and counts as the author's."""
    app,repo,story,(scene,)=hint_workspace(tmp_path)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        draft=chat_draft(client,scene.id,'Анна повільно відчинила стару скриньку біля вікна.')
        take_prose(client,scene.id,'Анна повільно відчинила стару скриньку біля вікна.',draft['id'])
        take_prose(client,scene.id,'Анна обережно відчинила стару скриньку під вікном.')
        assert hint(client,story.id)=={'value':'assisted','reason':'mostly_author','scenes':{'assisted':1},'ai_share':0.43}


def test_card_hint_story_without_prose(tmp_path):
    """R16-META-S05: scenes without prose are skipped; a book with none has reason no_prose."""
    app,repo,story,(scene,)=hint_workspace(tmp_path)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        author_draft(client,scene.id,'Лише чернетка.')
        assert hint(client,story.id)==NO_PROSE


def test_card_hint_edited_over_author_draft_is_assisted(tmp_path):
    """R16-META-S05: the Obscura editor (a model) over the author's own draft: its 2 new words of 5 are the AI's; the edit
    stage names the draft in input_refs, as build_context does."""
    app,repo,story,(scene,)=hint_workspace(tmp_path)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        draft=author_draft(client,scene.id,'Анна відчинила скриньку.')
        edited=repo.save_version(story.id,scene.id,'edited','Анна відчинила скриньку й завмерла.',[draft['id']],source_run_id='run1')
        repo.set_head(scene.id,'prose',edited.id,repo.get_scene(scene.id).revision)
        assert hint(client,story.id)=={'value':'assisted','reason':'mostly_author','scenes':{'assisted':1},'ai_share':0.4}


def test_card_hint_author_tweak_of_edited_prose_is_assisted(tmp_path):
    """R16-META-S05: the author's draft, edited by Obscura, then tweaked by the author: the editor's «й» stays the AI's
    inside the kept run «Анна відчинила скриньку й»; «надовго» is the author's, and «завмерла», kept alone (shorter than
    MIN_RUN), counts as the author's too: 1 of 6."""
    app,repo,story,(scene,)=hint_workspace(tmp_path)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        draft=author_draft(client,scene.id,'Анна відчинила скриньку.')
        edited=repo.save_version(story.id,scene.id,'edited','Анна відчинила скриньку й завмерла.',[draft['id']],source_run_id='run1')
        repo.set_head(scene.id,'prose',edited.id,repo.get_scene(scene.id).revision)
        prose=take_prose(client,scene.id,'Анна відчинила скриньку й надовго завмерла.')
        assert prose['kind']=='manual'
        assert hint(client,story.id)=={'value':'assisted','reason':'mostly_author','scenes':{'assisted':1},'ai_share':0.17}


def test_card_hint_editor_loop_copy_of_hand_written_prose_is_manual(tmp_path):
    """R16-META-S05: the editor loop starts with a draft that copies the selected prose and carries the run id; a
    cancelled loop over hand-written prose leaves that copy, and the prose stays the author's."""
    from storygen.authoring.blueprints import save_role_settings
    from storygen.generation.worker import RunCoordinator
    from storygen.providers.models import ProviderSettings, RoleSettings
    from storygen.providers.streaming import GenerationEvent
    from storygen.run_models import RunRequest
    app,repo,story,(scene,)=hint_workspace(tmp_path)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        app.state.coordinator.stop()  # the app's worker must not claim the run this test executes itself
        prose=take_prose(client,scene.id,'Анна відчинила скриньку.')
        save_role_settings(repo,story.id,'editor',RoleSettings(provider=ProviderSettings(model='synthetic'),edit_mode='patches'),
                           repo.get_story(story.id).revision)
        class Gateway:
            def stream(self,ctx,cancel):
                worker.cancel(run.id)
                yield GenerationEvent(type='cancelled')
        worker=RunCoordinator(repo,lambda _:Gateway())
        run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='edit_loop',edit_pass_limit=2),'loop')
        worker._execute(run.id)
        current=worker.get_run(run.id)
        copy=repo.get_version(current.editor_loop['base_version_id'])
        assert (current.state,current.editor_loop['source_version_id'])==('cancelled',prose['id'])
        assert (copy.kind,copy.source_run_id,copy.sha256)==('draft',run.id,prose['sha256'])
        assert repo.get_scene(scene.id).heads['prose']==prose['id']
        assert hint(client,story.id)=={'value':'manual','reason':'all_manual','scenes':{'manual':1},'ai_share':0.0}


def test_card_hint_editor_loop_over_an_author_draft_then_an_author_tweak(tmp_path):
    """R16-META-S05: the real editor loop over the author's draft: the copy, the pass draft and the accepted result keep
    the author's words; only the editor's «тихо» is the AI's (1 of 7). The author then adds «і завмерла»: 1 of 9."""
    import json as _json
    from storygen.authoring.blueprints import save_role_settings
    from storygen.generation.copyedit_review import copyedit_preview, select_copyedits
    from storygen.generation.worker import RunCoordinator
    from storygen.providers.models import ProviderSettings, RoleSettings
    from storygen.providers.streaming import GenerationEvent
    from storygen.run_models import RunRequest
    app,repo,story,(scene,)=hint_workspace(tmp_path)
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        app.state.coordinator.stop()  # the app's worker must not claim the run this test executes itself
        draft=author_draft(client,scene.id,'Анна відчинила стару скриньку біля вікна.')
        save_role_settings(repo,story.id,'editor',RoleSettings(provider=ProviderSettings(model='synthetic'),edit_mode='patches'),
                           repo.get_story(story.id).revision)
        responses=[_json.dumps({'edits':[dict(fragment_id='f000001',original='відчинила',replacement='тихо відчинила',
                                              category='grammar')]},ensure_ascii=False),'{"edits":[]}']
        class Gateway:
            def stream(self,ctx,cancel):
                yield GenerationEvent(type='delta',text=responses.pop(0))
                yield GenerationEvent(type='terminal',finish_reason='stop')
        worker=RunCoordinator(repo,lambda _:Gateway())
        run=worker.enqueue(RunRequest(story_id=story.id,scene_id=scene.id,mode='edit_loop',edit_pass_limit=2),'loop')
        worker._execute(run.id)
        current=worker.get_run(run.id)
        preview=copyedit_preview(repo,scene.id,current.editor_loop['proposal_attempt_id'])
        result=select_copyedits(repo,scene.id,current.editor_loop['proposal_attempt_id'],list(range(len(preview['edits']))),
                                preview['expected_revision'],preview['proposal_fingerprint'])
        assert (result['version'].kind,repo.read_text(result['version'].id))==('edited','Анна тихо відчинила стару скриньку біля вікна.')
        assert current.editor_loop['source_version_id']==draft['id']
        assert repo.get_scene(scene.id).heads['prose']==result['version'].id
        assert hint(client,story.id)=={'value':'assisted','reason':'mostly_author','scenes':{'assisted':1},'ai_share':0.14}
        take_prose(client,scene.id,'Анна тихо відчинила стару скриньку біля вікна і завмерла.')
        assert hint(client,story.id)=={'value':'assisted','reason':'mostly_author','scenes':{'assisted':1},'ai_share':0.11}


def test_card_hint_counts_scenes_and_skips_scenes_without_prose(tmp_path):
    """R16-META-S05: the book sums words over its scenes with prose: 3 AI words of 3 and 0 of 2 give 0.6."""
    app,repo,story,(first,second,third)=hint_workspace(tmp_path,('Ранок','День','Ніч'))
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        draft=chat_draft(client,first.id,'Анна відчинила скриньку.')
        take_prose(client,first.id,'Анна відчинила скриньку.',draft['id'])
        take_prose(client,second.id,'Ручна проза.')
        assert hint(client,story.id)=={'value':'ai_edited','reason':'mostly_ai','scenes':{'generated':1,'manual':1},'ai_share':0.6}


def test_card_hint_skips_trashed_scenes(tmp_path):
    """R16-META-S05: only active scenes count; a trashed scene's prose does not reach the hint."""
    app,repo,story,(first,second)=hint_workspace(tmp_path,('Ранок','День'))
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        draft=chat_draft(client,first.id,'Анна відчинила скриньку.')
        take_prose(client,first.id,'Анна відчинила скриньку.',draft['id'])
        take_prose(client,second.id,'Ручна проза.')
        trashed=client.post(f'/api/scenes/{second.id}/trash',json={'story_id':story.id,'expected_revision':repo.get_scene(second.id).revision})
        assert trashed.status_code==200,trashed.text
        assert hint(client,story.id)=={'value':'generated','reason':'all_generated','scenes':{'generated':1},'ai_share':1.0}


def test_card_hint_is_never_stored(tmp_path):
    """R16-META-S05: GET adds the hint; PUT takes no such field and the card never stores it."""
    app,repo,story,(scene,)=hint_workspace(tmp_path)
    base=f"/api/stories/{story.id}/publication"
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        take_prose(client,scene.id,'Ручна проза.')
        body={'expected_revision':0,'data':{'title':'Назва'},'expected_signature_revisions':{}}
        saved=client.put(base,json=body)
        assert saved.status_code==200
        assert 'ai_involvement_hint' not in saved.json() and 'ai_involvement' not in saved.json()['card']
        assert 'ai_involvement' not in client.get(base).json()['card']
        assert hint(client,story.id)=={'value':'manual','reason':'all_manual','scenes':{'manual':1},'ai_share':0.0}


def test_card_read_survives_missing_plan_file(tmp_path):
    """R16-META-S05: the hint never reads the plan; a missing plan blob does not break the card GET."""
    from storygen.authoring.imports import SourceFile,import_sources
    from storygen.domain import SceneCreate, StoryCreate
    from storygen.generation.dependencies import save_manual_prose
    app=create_app(AppSettings(data_dir=tmp_path));repo=app.state.repo
    story=repo.create_story(StoryCreate(title='Без плану'));scene=repo.create_scene(story.id,SceneCreate(title='Ранок'))
    import_sources(repo,story.id,[SourceFile(name='plan.md',raw='Ідея твору.\n\nСцена 1: Ранок\nОпис'.encode(),kind='source_plan')])
    save_manual_prose(repo,scene.id,'Ручна проза.',repo.get_scene(scene.id).revision)
    plan=repo.get_version(repo.context_view(story.id).sources['source_plan'])
    repo.files.resolve(plan.relative_path).unlink()
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        response=client.get(f"/api/stories/{story.id}/publication")
    assert response.status_code==200
    assert response.json()['ai_involvement_hint']=={'value':'manual','reason':'all_manual','scenes':{'manual':1},'ai_share':0.0}



def test_card_hint_corrupt_version_payload_is_unknown(tmp_path):
    """R16-META-S05: a version row that no longer parses degrades the whole hint to `unknown`; the card GET stays 200.

    The story's context view parses every version row, so the snapshot fails before any scene is classified."""
    from storygen.domain import SceneCreate, StoryCreate
    from storygen.generation.dependencies import save_manual_prose
    app=create_app(AppSettings(data_dir=tmp_path));repo=app.state.repo
    story=repo.create_story(StoryCreate(title='Битий рядок'));scene=repo.create_scene(story.id,SceneCreate(title='Ранок'))
    first=save_manual_prose(repo,scene.id,'Перша ручна проза.',scene.revision)
    save_manual_prose(repo,scene.id,'Друга ручна проза.',repo.get_scene(scene.id).revision)
    with repo.db.connection() as db:
        db.execute("UPDATE versions SET payload='{\"id\": 1}' WHERE id=?",(first.id,))
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        response=client.get(f"/api/stories/{story.id}/publication")
    assert response.status_code==200
    assert response.json()['ai_involvement_hint']=={'value':'unknown','reason':'imported_or_unknown','scenes':{},'ai_share':None}


class AiInvolvementFieldset(HTMLParser):
    """The radios and legend inside fieldset#publication-ai-involvement of the rendered page."""
    def __init__(self):
        super().__init__();self.depth=0;self.values=[];self.legend='';self.captions=[]
        self.in_legend=False;self.in_label=False

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='fieldset' and (self.depth or attrs.get('id')=='publication-ai-involvement'):self.depth+=1
        if not self.depth:return
        if tag=='legend':self.in_legend=True
        if tag=='label':self.in_label=True;self.captions.append('')
        if tag=='input' and attrs.get('name')=='ai_involvement':self.values.append((attrs.get('type'),attrs.get('value')))

    def handle_endtag(self,tag):
        if tag=='fieldset' and self.depth:self.depth-=1
        if tag=='legend':self.in_legend=False
        if tag=='label' and self.in_label:self.in_label=False;self.captions[-1]=self.captions[-1].strip()

    def handle_data(self,data):
        if self.in_legend:self.legend+=data
        if self.in_label and self.depth:self.captions[-1]+=data


def test_publication_page_ai_involvement_radios(client):
    """R16-META-S04: the page offers exactly the five declared values and «not set» (empty), in this order, under a
    legend."""
    story=client.post('/api/stories',json={'title':'Сторінка'}).json()
    page=client.get(f"/stories/{story['id']}/publication")
    assert page.status_code==200
    fieldset=AiInvolvementFieldset();fieldset.feed(page.text)
    assert fieldset.values==[('radio','manual'),('radio','assisted'),('radio','ai_edited'),('radio','generated'),('radio','unknown'),('radio','')]
    assert fieldset.legend=='Участь ШІ'
    assert fieldset.captions==['Власноруч','З допомогою ШІ','ШІ з правками людини','Згенеровано ШІ','Невідомо','Не вибрано']


def test_publication_ai_involvement_labels_in_both_languages():
    """R16-META-S04: every radio has its label in uk and en (the page switches language on the client)."""
    catalog=json.loads((Path(storygen.web.__file__).parent/'static'/'i18n.json').read_text(encoding='utf-8'))
    keys=['manual','assisted','ai_edited','generated','unknown','none']
    assert [catalog['uk'][f'publication.ai_involvement.{key}'] for key in keys]==[
        'Власноруч','З допомогою ШІ','ШІ з правками людини','Згенеровано ШІ','Невідомо','Не вибрано']
    assert [catalog['en'][f'publication.ai_involvement.{key}'] for key in keys]==[
        'Written by hand','AI-assisted','AI with human edits','AI-generated','Unknown','Not set']


def test_card_hint_unreadable_text_is_unknown_for_that_scene(tmp_path):
    """R16-META-S05: the hint reads the texts of the scene's prose and drafts; a missing draft file makes that scene
    `unknown` and the card GET stays 200."""
    app,repo,story,(first,second)=hint_workspace(tmp_path,('Ранок','День'))
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        draft=chat_draft(client,first.id,'Анна повільно відчинила стару скриньку біля вікна.')
        take_prose(client,first.id,'Анна обережно відчинила стару скриньку під вікном.')
        take_prose(client,second.id,'Ручна проза.')
        repo.files.resolve(draft['relative_path']).unlink()
        assert hint(client,story.id)=={'value':'unknown','reason':'imported_or_unknown','scenes':{'unknown':1,'manual':1},'ai_share':None}
