import pytest

from storygen.domain import StoryCreate,SceneCreate,RevisionConflict
from storygen.storage.repository import Repository
from storygen.storage.comment_store import LiteraryWrite
from storygen.generation.dependencies import save_manual_draft
from storygen.authoring.comments import CommentPayload,NoteMark,OriginSource,CommentOrigin,validate_comment_set,comment_fingerprint


def fixture(root):
    repo=Repository(root);story=repo.create_story(StoryCreate(title='Зорі'))
    scene=repo.create_scene(story.id,SceneCreate(title='Парк'))
    version=save_manual_draft(repo,scene.id,'😀 Лєра дивилася вгору.',scene.revision)
    return repo,story,repo.get_scene(scene.id),version


def payload(**changes):
    value={'general':'Скоротити вступ.','comments':[{'id':'note1','instruction':'Більше емоцій.',
        'anchor':{'start':2,'end':6,'source_quote':'Лєра','display_quote':'Лєра','state':'valid'}}]}
    value.update(changes)
    return CommentPayload.model_validate(value)


def save(repo,scene,version,notes,revision=0,text=None,format=None):
    return repo.save_draft_with_comments(scene.id,repo.read_text(version.id) if text is None else text,
        format or version.content_format,scene.revision,revision,notes,expected_source_version_id=version.id)


def test_notes_only_and_full_noop_preserve_text_revisions_and_dependents(tmp_path):
    repo,story,scene,version=fixture(tmp_path)
    dependent=repo.save_version(story.id,scene.id,'brief','{}',[version.id])
    original_story_revision=repo.get_story(story.id).revision
    first=save(repo,scene,version,payload())
    assert first['version'].id==version.id
    assert first['scene'].revision==scene.revision
    assert first['comment_set'].revision==1
    same=save(repo,scene,version,payload(),1)
    assert same['comment_set'].id==first['comment_set'].id
    assert comment_fingerprint(same['comment_set'],version)==comment_fingerprint(first['comment_set'],version)
    updated=save(repo,scene,version,payload(general='Скоротити ще.'),1)
    assert updated['comment_set'].revision==2
    assert repo.get_scene(scene.id).heads['draft']==version.id
    assert repo.get_story(story.id).revision==original_story_revision
    assert not repo.get_version(dependent.id).stale


def test_text_and_comments_save_is_one_cas_publication(tmp_path):
    repo,_,scene,version=fixture(tmp_path)
    first=save(repo,scene,version,payload())
    updated=save(repo,scene,version,payload(),1,text=repo.read_text(version.id)+' Новий рядок.')
    assert updated['version'].id!=version.id
    assert updated['scene'].revision==scene.revision+1
    assert updated['comment_set'].source_version_id==updated['version'].id
    assert first['comment_set'].source_version_id==version.id
    with pytest.raises(RevisionConflict):save(repo,scene,version,payload(),1,text='Не застосувати.')
    assert repo.get_scene(scene.id).heads['draft']==updated['version'].id


@pytest.mark.parametrize('ranges,allowed',[([(0,3),(3,5)],True), ([(0,3),(2,5)],False), ([(0,5),(1,3)],False)])
def test_half_open_ranges_allow_adjacent_but_not_overlapping(ranges,allowed):
    text='абвгд'
    notes=CommentPayload.model_validate({'comments':[{'id':str(i),'instruction':'Вказівка','anchor':{
        'start':start,'end':end,'source_quote':text[start:end],'display_quote':text[start:end],'state':'valid'}} for i,(start,end) in enumerate(ranges)]})
    if allowed:validate_comment_set(text,'plain',notes)
    else:
        with pytest.raises(ValueError):validate_comment_set(text,'plain',notes)


def test_exact_quote_and_whole_document_markdown_mapping():
    text='А **зорі** та &amp; 😀.'
    start=text.index('зорі');end=text.index(' та')+3
    notes=CommentPayload.model_validate({'comments':[{'id':'a','instruction':'Переписати','anchor':{
        'start':start,'end':end,'source_quote':text[start:end],'display_quote':'зорі та','state':'valid'}}]})
    validate_comment_set(text,'markdown',notes)
    bad=notes.model_copy(deep=True);bad.comments[0].anchor.source_quote='інша цитата'
    with pytest.raises(ValueError):validate_comment_set(text,'markdown',bad)


def test_unpublished_origin_retains_source_and_survives_reopen(tmp_path):
    repo,_,scene,version=fixture(tmp_path)
    notes=payload()
    notes.comments[0].anchor.state='needs_review'
    notes.comments[0].anchor.reason='Фрагмент змінено.'
    notes.comments[0].anchor.origin_source=OriginSource(text='😀 Лєра була тут.',content_format='plain')
    result=save(repo,scene,version,notes,text='Лєра вже пішла.')
    stored=Repository(tmp_path).get_comment_set(scene.id)
    origin=stored.comments[0].anchor.origin
    assert stored.comments[0].anchor.state=='needs_review'
    assert 'origin_source' not in stored.model_dump_json()
    assert repo.files.read(origin.relative_path,origin.sha256).decode()=='😀 Лєра була тут.'
    assert stored.source_version_id==result['version'].id


def test_comment_insert_failure_rolls_back_text_and_notes(tmp_path,monkeypatch):
    repo,_,scene,version=fixture(tmp_path)
    before=save(repo,scene,version,payload())
    from storygen.storage import comment_store
    def fail(*args):raise OSError('disk failure')
    monkeypatch.setattr(comment_store,'_insert_comment_set',fail)
    with pytest.raises(OSError):save(repo,scene,version,payload(),1,text=repo.read_text(version.id)+' Далі.')
    assert repo.get_scene(scene.id).heads['draft']==version.id
    assert repo.get_comment_set(scene.id).id==before['comment_set'].id


def test_origin_from_other_scene_is_rejected_without_publication(tmp_path):
    repo,story,scene,version=fixture(tmp_path)
    other=repo.create_scene(story.id,SceneCreate(title='Інша'))
    foreign=save_manual_draft(repo,other.id,repo.read_text(version.id),other.revision)
    scene=repo.get_scene(scene.id)
    notes=payload();notes.comments[0].anchor.state='needs_review'
    notes.comments[0].anchor.origin=CommentOrigin(version_id=foreign.id,sha256=foreign.sha256,content_format=foreign.content_format)
    with pytest.raises(ValueError):save(repo,scene,version,notes,text='Не публікувати.')
    assert repo.get_scene(scene.id).heads['draft']==version.id
    assert repo.get_comment_set(scene.id) is None


@pytest.mark.parametrize('changes',[{'general':'x'*12001}, {'comments':[{'id':'a','instruction':' ','anchor':{'start':0,'end':1,'source_quote':'a','display_quote':'a'}}]}])
def test_comment_limits_are_explicit(changes):
    with pytest.raises(ValueError):CommentPayload.model_validate(changes)


def test_annotation_cannot_select_half_entity():
    text='А &amp; Б'
    notes=CommentPayload.model_validate({'comments':[{'id':'a','instruction':'Вказівка','anchor':{
        'start':3,'end':5,'source_quote':text[3:5],'display_quote':text[3:5]}}]})
    with pytest.raises(ValueError):validate_comment_set(text,'markdown',notes)


def test_concurrent_note_save_between_blob_and_publication_preserves_other_tab(tmp_path,monkeypatch):
    repo,_,scene,version=fixture(tmp_path)
    save(repo,scene,version,payload())
    original_write=repo.files.write
    changed=False
    def write_then_change_notes(relative,raw):
        nonlocal changed
        original_write(relative,raw)
        if not changed:
            changed=True
            save(repo,scene,version,payload(general='Інша вкладка.'),1)
    monkeypatch.setattr(repo.files,'write',write_then_change_notes)
    with pytest.raises(RevisionConflict):save(repo,scene,version,payload(),1,text=repo.read_text(version.id)+' Далі.')
    assert repo.get_scene(scene.id).heads['draft']==version.id
    assert repo.get_comment_set(scene.id).general=='Інша вкладка.'


def test_invalid_unpublished_origin_does_not_write_proof(tmp_path,monkeypatch):
    repo,_,scene,version=fixture(tmp_path)
    notes=payload();notes.comments[0].anchor.state='needs_review'
    notes.comments[0].anchor.origin_source=OriginSource(text='Інше джерело без цієї цитати.')
    writes=[]
    monkeypatch.setattr(repo.files,'write',lambda *args:writes.append(args))
    with pytest.raises(ValueError):save(repo,scene,version,notes)
    assert not writes


def regenerated(repo,scene,text,format='plain'):
    """Another draft of the scene that comes without a comment set, as from a model, the chat or Ghost Mode."""
    return save_manual_draft(repo,scene.id,text,repo.get_scene(scene.id).revision,format)


def shown(repo,scene):
    notes=repo.get_comment_set(scene.id)
    return notes.revision,notes.source_version_id,notes.general,[(c.id,c.anchor.state) for c in notes.comments]


@pytest.mark.req('R23-COMMENTS')
@pytest.mark.parametrize('text,format',[('Зовсім інша сцена.','plain'),('😀 Лєра дивилася вгору.','markdown')],ids=['other text','other format'])
def test_comments_of_another_text_are_hidden_and_stay_in_the_history(tmp_path,text,format):
    repo,_,scene,version=fixture(tmp_path)
    first=save(repo,scene,version,payload())['comment_set']
    new=regenerated(repo,scene,text,format)
    assert shown(repo,scene)==(1,new.id,'',[])
    state=repo.get_comment_state(scene.id)
    assert (state['comment_set'],state['expected_comments_revision'],state['source_version_id'])==(repo.get_comment_set(scene.id),1,new.id)
    assert repo.get_comment_set(scene.id,first.id)==first


@pytest.mark.req('R23-COMMENTS')
def test_comments_return_with_their_text(tmp_path):
    repo,_,scene,version=fixture(tmp_path)
    save(repo,scene,version,payload())
    regenerated(repo,scene,'Зовсім інша сцена.')
    back=regenerated(repo,scene,'😀 Лєра дивилася вгору.')
    assert back.id!=version.id
    assert shown(repo,scene)==(1,back.id,'Скоротити вступ.',[('note1','valid')])


@pytest.mark.req('R23-COMMENTS')
def test_a_save_on_the_new_text_does_not_carry_hidden_comments(tmp_path):
    repo,_,scene,version=fixture(tmp_path)
    marks={'note1':[NoteMark(kind='note',key='a'*64,quote='Лєра',title='Ім’я',origin_scene_id=scene.id,reading='scene')]}
    repo.save_draft_with_comments(scene.id,repo.read_text(version.id),'plain',scene.revision,0,payload(),
        expected_source_version_id=version.id,literary=LiteraryWrite(marks=marks))
    new=regenerated(repo,scene,'Лєра пішла.')
    saved=repo.save_draft_with_comments(scene.id,'Лєра пішла додому.','plain',repo.get_scene(scene.id).revision,1,CommentPayload(),
        expected_source_version_id=new.id,author_save=True,closed={'note1':'invalid'})['comment_set']
    assert (saved.revision,saved.comments,saved.dismissed,saved.closed)==(2,[],[],[])
    regenerated(repo,scene,'😀 Лєра дивилася вгору.')
    assert shown(repo,scene)[2:]==('',[])


@pytest.mark.req('R23-COMMENTS')
def test_a_save_without_changes_on_the_new_text_writes_no_revision(tmp_path):
    repo,_,scene,version=fixture(tmp_path)
    save(repo,scene,version,payload())
    new=regenerated(repo,scene,'Зовсім інша сцена.')
    repo.save_draft_with_comments(scene.id,'Зовсім інша сцена.','plain',repo.get_scene(scene.id).revision,1,CommentPayload(),expected_source_version_id=new.id)
    regenerated(repo,scene,'😀 Лєра дивилася вгору.')
    assert shown(repo,scene)[2:]==('Скоротити вступ.',[('note1','valid')])


@pytest.mark.req('R23-COMMENTS')
@pytest.mark.parametrize('new_text,kept,revision,returned',[
    ('Лєра пішла.',['Лєра'],2,[('note1','valid')]),
    ('Зовсім інша сцена.',[],3,[]),
],ids=['the quote stands: nothing is written','the quote is gone: the shorter list is written'])
def test_dismissed_notes_on_the_new_text_and_a_save_without_changes(tmp_path,new_text,kept,revision,returned):
    repo,_,scene,version=fixture(tmp_path);text=repo.read_text(version.id)
    mine={'id':'note1','instruction':'Моє.','anchor':{'start':7,'end':15,'source_quote':'дивилася','display_quote':'дивилася'}}
    editors={'id':'note2','instruction':'Ім’я.','anchor':{'start':2,'end':6,'source_quote':'Лєра','display_quote':'Лєра'}}
    own,both=payload(general='',comments=[mine]),payload(general='',comments=[mine,editors])
    marks={'note2':[NoteMark(kind='note',key='a'*64,quote='Лєра',title='Ім’я',origin_scene_id=scene.id,reading='scene')]}
    repo.save_draft_with_comments(scene.id,text,'plain',scene.revision,0,both,expected_source_version_id=version.id,literary=LiteraryWrite(marks=marks))
    repo.save_draft_with_comments(scene.id,text,'plain',scene.revision,1,own,expected_source_version_id=version.id,author_save=True)
    new=regenerated(repo,scene,new_text)
    repo.save_draft_with_comments(scene.id,new_text,'plain',repo.get_scene(scene.id).revision,2,CommentPayload(),expected_source_version_id=new.id,author_save=True)
    now=repo.get_comment_set(scene.id)
    assert (now.revision,now.comments,[item.quote for item in now.dismissed])==(revision,[],kept)
    regenerated(repo,scene,text)
    assert shown(repo,scene)[3]==returned
