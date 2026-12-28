from fastapi.testclient import TestClient
from storygen.application.settings import AppSettings
from storygen.web.app import create_app
from tests.generation.test_edit_classification import fixture,Gateway
import json
import pytest


@pytest.mark.parametrize('protocol',[1,2])
def test_historical_no_changes_cannot_preview_subset_or_publish(tmp_path,protocol):
    repo,scene,a=fixture(tmp_path)
    raw=a.context['copyedit_proposal']
    original=repo.read_text(raw['draft_id'])
    raw['protocol_version']=protocol
    raw['proposal']={'edits':[]} if protocol==1 else dict(algorithm_version=1,candidate_text=original,edits=[])
    repo.save_attempt(a)
    with TestClient(create_app(AppSettings(data_dir=tmp_path)),base_url='http://127.0.0.1:8765') as client:
        url=f'/api/scenes/{scene.id}/copyedits/{a.id}'
        p=client.get(url).json()
        assert not p['can_apply'] and not p['has_changes']
        assert not p['can_classify']
        body=dict(expected_revision=p['expected_revision'],proposal_fingerprint=p['proposal_fingerprint'],selected_indices=[])
        before=len(repo.list_versions(scene.story_id,scene.id))
        for suffix in ['', '/selection-preview']:
            result=client.post(url+suffix,json=body)
            assert result.status_code==400 and 'не запропонував змін' in result.json()['detail']
        assert len(repo.list_versions(scene.story_id,scene.id))==before
        assert not repo.get_scene(scene.id).heads.get('prose')


def test_diff_preview_classification_and_subset_api(tmp_path):
    repo,scene,a=fixture(tmp_path)
    payload={'changes':[dict(index=i,category='grammar',assessment='uncertain',explanation='Перевірити.') for i in [0,1]]}
    app=create_app(AppSettings(data_dir=tmp_path),gateway_factory=lambda _:Gateway(json.dumps(payload)))
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        url=f'/api/scenes/{scene.id}/copyedits/{a.id}'
        p=client.get(url).json()
        body=dict(expected_revision=p['expected_revision'],proposal_fingerprint=p['proposal_fingerprint'],selected_indices=[0])
        res=client.post(url+'/selection-preview',json=body)
        assert res.status_code==200 and res.json()['text']=='Вона йшла.\n\nВона співаю.'
        assert not repo.get_scene(scene.id).heads.get('prose')
        bad=client.post(url+'/selection-preview',json={**body,'selected_indices':[True]})
        assert bad.status_code==422
        run=client.post(url+'/classify',json={'request_id':'test-classify','proposal_fingerprint':p['proposal_fingerprint']})
        assert run.status_code==200 and run.json()['request']['mode']=='classify'
        applied=client.post(url,json=body)
        assert applied.status_code==200
        assert repo.read_text(applied.json()['version']['id'])=='Вона йшла.\n\nВона співаю.'


def test_classifier_json_validation_identifies_field_without_echo(tmp_path):
    repo,scene,_=fixture(tmp_path)
    app=create_app(AppSettings(data_dir=tmp_path))
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        settings=client.get(f'/api/stories/{scene.story_id}/settings').json()
        role=settings['roles']['editor'];role['classification']['max_output_tokens']='secret-invalid-value'
        result=client.put(f'/api/stories/{scene.story_id}/settings',json=dict(expected_revision=settings['story']['revision'],role='editor',settings=role))
        assert result.status_code==422
        assert 'max_output_tokens' in result.json()['detail']
        assert 'secret-invalid-value' not in result.text


def test_rewrite_review_api_and_wrong_scene(rewrite_proposal):
    repo,scene,source,notes,attempt=rewrite_proposal
    app=create_app(AppSettings(data_dir=repo.root,env_file=repo.root/'missing.env'))
    client=TestClient(app,base_url='http://127.0.0.1')
    base=f'/api/scenes/{scene.id}/rewrites'
    listed=client.get(base)
    assert listed.status_code==200 and listed.json()['attempts'][0]['id']==attempt.id
    p=client.get(base+'/'+attempt.id).json()
    body=dict(selected_indices=[],expected_revision=p['expected_revision'],proposal_fingerprint=p['proposal_fingerprint'],expected_comments_revision=notes.revision)
    preview=client.post(base+'/'+attempt.id+'/selection-preview',json=body)
    assert preview.status_code==200 and preview.json()['text']==repo.read_text(source.id)
    result=client.post(base+'/'+attempt.id+'/apply', json=body)
    assert result.status_code==200 and result.json()['version'] is None
    decided=client.get(base+'/'+attempt.id).json()
    assert (decided['can_apply'],decided['expected_comments_revision'],len(decided['decisions']))==(True,notes.revision,1)
    body=dict(selected_indices=decided['groups'][0]['indices'],expected_revision=decided['expected_revision'],proposal_fingerprint=decided['proposal_fingerprint'],expected_comments_revision=notes.revision)
    accepted=client.post(base+'/'+attempt.id+'/apply',json=body)
    assert accepted.status_code==200
    # R23-APPLY-S04: the comments revision in the answer is the current one, and an old one is refused
    decided=client.get(base+'/'+attempt.id).json()
    assert (decided['can_apply'],decided['expected_comments_revision'])==(True,notes.revision+1)
    body=dict(selected_indices=[],expected_revision=decided['expected_revision'],proposal_fingerprint=decided['proposal_fingerprint'],expected_comments_revision=notes.revision)
    assert client.post(base+'/'+attempt.id+'/apply',json=body).status_code==409
    returned=client.post(base+'/'+attempt.id+'/apply',json={**body,'expected_comments_revision':notes.revision+1})
    assert returned.status_code==200 and returned.json()['version'] is None
    assert returned.json()['scene']['heads']['draft']==source.id

    from storygen.domain import SceneCreate
    other=repo.create_scene(scene.story_id,SceneCreate(title='Інша сцена'))
    assert client.get(f'/api/scenes/{other.id}/rewrites/{attempt.id}').status_code==400


def test_rewrite_routes_take_the_authors_sentence(rewrite_proposal):
    repo,scene,source,notes,attempt=rewrite_proposal
    client=TestClient(create_app(AppSettings(data_dir=repo.root,env_file=repo.root/'missing.env')),base_url='http://127.0.0.1')
    url=f'/api/scenes/{scene.id}/rewrites/{attempt.id}'
    p=client.get(url).json()
    key=str(p['groups'][1]['indices'][0])
    body=dict(selected_indices=[],author_variants={key:'Вона бігла додому.'},expected_revision=p['expected_revision'],
        proposal_fingerprint=p['proposal_fingerprint'],expected_comments_revision=notes.revision)
    assert client.post(url+'/selection-preview',json=body).json()['text']=='Вечір був **тихим**. Вона бігла додому.'
    split=client.post(url+'/selection-preview',json={**body,'author_variants':{key:'Вона бігла.\n\nДодому.'}})
    assert (split.status_code,split.json()['text'])==(200,'Вечір був **тихим**. Вона бігла.\n\nДодому.')
    refused=client.post(url+'/apply',json={**body,'author_variants':{'99':'Вона бігла.'}})
    assert (refused.status_code,refused.json()['detail'])==(400,'Некоректні дані: Свій варіант можна дати лише для цілого нерозділеного речення без позначених правок; відкрийте перегляд знову')
    applied=client.post(url+'/apply',json=body)
    assert applied.status_code==200
    assert repo.read_text(applied.json()['version']['id'])=='Вечір був **тихим**. Вона бігла додому.'
    assert client.get(url).json()['decisions'][-1]['author_variants']=={key:'Вона бігла додому.'}
