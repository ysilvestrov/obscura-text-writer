import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.comments import NoteMark
from storygen.authoring.literary_notes import quote_key
from storygen.storage.comment_store import LiteraryWrite
from storygen.web.app import create_app
from storygen.domain import StoryCreate,SceneCreate
from tests.storage.test_comments import payload


def test_comments_atomic_api_and_a_save_of_another_text_without_them(tmp_path):
    app=create_app(AppSettings(data_dir=tmp_path/'data',env_file=tmp_path/'absent.env'))
    repo=app.state.repo;story=repo.create_story(StoryCreate(title='Зорі'))
    scene=repo.create_scene(story.id,SceneCreate(title='Парк'))
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        first=client.post(f'/api/scenes/{scene.id}/draft',json={'text':'😀 Лєра дивилася вгору.','expected_revision':scene.revision}).json()
        url=f'/api/scenes/{scene.id}/comments'
        assert client.get(url).json()['comment_set'] is None
        request={'text':'😀 Лєра дивилася вгору.','expected_revision':first['scene']['revision'],
                 'expected_comments_revision':0,'expected_source_version_id':first['version']['id'],
                 'comment_set':payload().model_dump(mode='json')}
        result=client.post(f'/api/scenes/{scene.id}/draft',json=request)
        assert result.status_code==200,result.text
        assert result.json()['version']['id']==first['version']['id']
        loaded=client.get(url).json()
        assert loaded['comment_set']['general']=='Скоротити вступ.' and loaded['expected_comments_revision']==1
        assert client.post(f'/api/scenes/{scene.id}/draft',json=request).status_code==409
        updated=client.post(f'/api/scenes/{scene.id}/draft',json={'text':'Інша чернетка.','expected_revision':first['scene']['revision']})
        assert updated.status_code==200
        hidden=client.get(url).json()
        assert (hidden['comment_set']['id'],hidden['comment_set']['general'],hidden['comment_set']['comments'])==(loaded['comment_set']['id'],'',[])
        assert (hidden['expected_comments_revision'],hidden['source_version_id'])==(1,updated.json()['version']['id'])
        assert client.get(url+'?material=prose').status_code==422


def test_comments_require_explicit_source_and_revision(tmp_path):
    app=create_app(AppSettings(data_dir=tmp_path/'data',env_file=tmp_path/'absent.env'))
    repo=app.state.repo;story=repo.create_story(StoryCreate(title='Зорі'));scene=repo.create_scene(story.id,SceneCreate(title='Парк'))
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        result=client.post(f'/api/scenes/{scene.id}/draft',json={'text':'Текст','expected_revision':scene.revision,'comment_set':{'general':'Скоротити'}})
        assert result.status_code==422
        assert not repo.get_scene(scene.id).heads


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('headers, dismissed', [({}, ['Лєра']), ({'X-Obscura-Client': 'mcp'}, [])])
def test_only_the_author_dismisses_a_note_of_the_literary_editor(tmp_path, headers, dismissed):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Зорі'))
    scene = repo.create_scene(story.id, SceneCreate(title='Парк'))
    text = '😀 Лєра дивилася вгору.'
    mark = NoteMark(kind='note', key=quote_key('Лєра'), quote='Лєра', title='А', origin_scene_id=scene.id, reading='scene')
    saved = repo.save_draft_with_comments(scene.id, text, 'plain', scene.revision, 0, payload(), expected_source_version_id=None,
                                          literary=LiteraryWrite(marks={'note1': [mark]}))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        response = client.post(f'/api/scenes/{scene.id}/draft', headers=headers, json={
            'text': text, 'expected_revision': saved['scene'].revision, 'expected_comments_revision': 1,
            'expected_source_version_id': saved['version'].id, 'comment_set': {'general': '', 'comments': []}})
    assert response.status_code == 200, response.text
    assert [item.quote for item in repo.get_comment_set(scene.id).dismissed] == dismissed


def commented(tmp_path):
    """A client and a draft with one saved comment of the author; the body of a save that removes it."""
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo = app.state.repo
    scene = repo.create_scene(repo.create_story(StoryCreate(title='Зорі')).id, SceneCreate(title='Парк'))
    text = '😀 Лєра дивилася вгору.'
    saved = repo.save_draft_with_comments(scene.id, text, 'plain', scene.revision, 0, payload(), expected_source_version_id=None)
    body = {'text': text, 'expected_revision': saved['scene'].revision, 'expected_comments_revision': 1,
            'expected_source_version_id': saved['version'].id, 'comment_set': {'general': '', 'comments': []}}
    return TestClient(app, base_url='http://127.0.0.1:8765'), repo, f'/api/scenes/{scene.id}/draft', scene, body


@pytest.mark.req('R23-COMMENTS')
@pytest.mark.parametrize('headers, closed', [({}, [('note1', 'invalid')]), ({'X-Obscura-Client': 'mcp'}, [])])
def test_only_the_author_says_why_a_comment_was_closed(tmp_path, headers, closed):
    client, repo, url, scene, body = commented(tmp_path)
    with client:
        response = client.post(url, headers=headers, json={**body, 'closed_comments': {'note1': 'invalid'}})
    assert response.status_code == 200, response.text
    assert [(item.comment_id, item.reason) for item in repo.get_comment_set(scene.id).closed] == closed


@pytest.mark.req('R23-COMMENTS')
@pytest.mark.parametrize('change', [
    {'closed_comments': {'note1': 'later'}},
    {'closed_comments': {str(number): 'fixed' for number in range(101)}},
    {'closed_comments': {'note1': 'fixed'}, 'comment_set': None, 'expected_comments_revision': None, 'expected_source_version_id': None}])
def test_a_wrong_reason_too_many_or_no_comment_set_is_refused(tmp_path, change):
    client, repo, url, scene, body = commented(tmp_path)
    with client:
        assert client.post(url, json={**body, **change}).status_code == 422
    assert repo.get_comment_set(scene.id).revision == 1


@pytest.mark.req('R23-COMMENTS')
def test_a_hundred_closings_are_taken_and_a_conflict_writes_none(tmp_path):
    client, repo, url, scene, body = commented(tmp_path)
    reasons = {'closed_comments': {'note1': 'fixed', **{str(number): 'fixed' for number in range(99)}}}
    with client:
        assert client.post(url, json={**body, **reasons, 'expected_comments_revision': 0}).status_code == 409
        assert repo.get_comment_set(scene.id).revision == 1
        assert client.post(url, json={**body, **reasons}).status_code == 200
    notes = repo.get_comment_set(scene.id)
    assert (notes.revision, [(item.comment_id, item.reason) for item in notes.closed]) == (2, [('note1', 'fixed')])
