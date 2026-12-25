import pytest
from storygen.generation.rewrite_review import rewrite_preview,apply_selection
from storygen.authoring.comments import CommentPayload
from storygen.domain import RevisionConflict


def apply(repo,scene,attempt,indices=None):
    p=rewrite_preview(repo,scene.id,attempt.id)
    if indices is None:indices=list(range(len(p['edits'])))
    return apply_selection(repo,scene.id,attempt.id,indices,p['expected_revision'],p['proposal_fingerprint'],p['expected_comments_revision'])


def test_accept_rewrite_draft_is_current_and_notes_clear(rewrite_proposal):
    repo,scene,source,notes,attempt=rewrite_proposal
    prose=repo.save_version(scene.story_id,scene.id,'manual','Проза лишається.',[])
    repo.set_head(scene.id,'prose',prose.id,repo.get_scene(scene.id).revision)
    result=apply(repo,scene,attempt)
    current=repo.get_version(result['version'].id)
    assert current.kind=='draft' and not current.stale
    assert repo.get_scene(scene.id).heads['prose']==prose.id
    assert repo.get_scene(scene.id).heads['draft']==current.id
    assert repo.get_comment_set(scene.id).comments==[] and repo.get_comment_set(scene.id).general==''
    assert repo.get_comment_set(scene.id,notes.id).general==notes.general
    assert result['attempt'].context['rewrite_decisions'][-1]['selected_indices']


def test_reject_all_keeps_source_and_notes_without_new_version(rewrite_proposal):
    repo,scene,source,notes,attempt=rewrite_proposal
    before=len(repo.list_versions(scene.story_id,scene.id))
    result=apply(repo,scene,attempt,[])
    assert result['version'] is None
    assert len(repo.list_versions(scene.story_id,scene.id))==before
    assert repo.get_scene(scene.id).heads['draft']==source.id
    assert repo.get_comment_set(scene.id).id==notes.id
    assert result['attempt'].context['rewrite_decisions'][-1]['selected_indices']==[]


def test_changed_notes_do_not_get_cleared(rewrite_proposal):
    repo,scene,source,notes,attempt=rewrite_proposal
    p=rewrite_preview(repo,scene.id,attempt.id)
    repo.save_draft_with_comments(scene.id,repo.read_text(source.id),'markdown',scene.revision,notes.revision,CommentPayload(general='Інша вкладка.'),expected_source_version_id=source.id)
    with pytest.raises((ValueError,RevisionConflict)):
        apply_selection(repo,scene.id,attempt.id,list(range(len(p['edits']))),p['expected_revision'],p['proposal_fingerprint'],notes.revision)
    assert repo.get_comment_set(scene.id).general=='Інша вкладка.'
    assert repo.get_scene(scene.id).heads['draft']==source.id


def test_notes_insert_failure_rolls_back_draft_decision_and_catalog(rewrite_proposal,monkeypatch):
    import storygen.storage.rewrite_store as store
    repo,scene,source,notes,attempt=rewrite_proposal
    before=len(repo.list_versions(scene.story_id,scene.id))
    def fail(*_):raise ValueError('injected failure')
    monkeypatch.setattr(store,'_insert_comment_set',fail)
    with pytest.raises(ValueError,match='injected'):apply(repo,scene,attempt)
    assert repo.get_scene(scene.id).heads['draft']==source.id
    assert repo.get_comment_set(scene.id).id==notes.id
    assert len(repo.list_versions(scene.story_id,scene.id))==before
    assert not repo.get_attempt(attempt.id).context.get('rewrite_decisions')


def test_partial_apply_and_another_selection_is_allowed(rewrite_proposal):
    repo,scene,source,notes,attempt=rewrite_proposal
    p=rewrite_preview(repo,scene.id,attempt.id)
    first=apply(repo,scene,attempt,p['groups'][0]['indices'])['version']
    assert not repo.get_version(first.id).stale
    assert repo.read_text(first.id)=='Вечір був **світлим**. Вона йшла додому.'
    second=apply(repo,scene,attempt,p['groups'][1]['indices'])['version']
    assert repo.get_scene(scene.id).heads['draft']==second.id
    assert repo.read_text(second.id)=='Вечір був **тихим**. Вона поспішала додому.'


def test_second_application_is_blocked_once_the_draft_changed(rewrite_proposal):
    repo,scene,source,notes,attempt=rewrite_proposal
    first=apply(repo,scene,attempt)['version']
    current=repo.get_scene(scene.id)
    edited=repo.save_draft_with_comments(scene.id,'Авторський текст.','markdown',current.revision,notes.revision+1,CommentPayload(),expected_source_version_id=first.id)['version']
    with pytest.raises(RevisionConflict,match='вже розглянуто, а чернетку чи коментарі відтоді змінено'):apply(repo,scene,attempt,[])
    assert repo.get_scene(scene.id).heads['draft']==edited.id


def test_identical_text_new_head_id_blocks_old_proposal(rewrite_proposal):
    repo,scene,source,notes,attempt=rewrite_proposal
    other=repo.save_version(scene.story_id,scene.id,'draft',repo.read_text(source.id),[],content_format=source.content_format)
    repo.set_head(scene.id,'draft',other.id,scene.revision)
    assert not rewrite_preview(repo,scene.id,attempt.id)['can_apply']
    with pytest.raises(ValueError):apply(repo,scene,attempt)


def test_note_race_during_result_blob_write_preserves_other_tab(rewrite_proposal,monkeypatch):
    repo,scene,source,notes,attempt=rewrite_proposal
    original_write=repo.files.write;done=False
    def write(path,raw):
        nonlocal done
        result=original_write(path,raw)
        if not done:
            done=True
            repo.save_draft_with_comments(scene.id,repo.read_text(source.id),'markdown',scene.revision,notes.revision,CommentPayload(general='Зберегти цю вказівку.'),expected_source_version_id=source.id)
        return result
    monkeypatch.setattr(repo.files,'write',write)
    with pytest.raises(RevisionConflict):apply(repo,scene,attempt)
    assert repo.get_comment_set(scene.id).general=='Зберегти цю вказівку.'
    assert repo.get_scene(scene.id).heads['draft']==source.id
    assert not repo.get_attempt(attempt.id).context.get('rewrite_decisions')


@pytest.mark.req('LITERARY-EDITOR')
def test_a_rewrite_keeps_dismissed_notes_whose_quote_still_stands(rewrite_case):
    import threading
    from storygen.authoring.comments import NoteMark,comment_fingerprint
    from storygen.authoring.literary_notes import quote_key
    from storygen.generation.assisted_writing import build_rewrite_context
    from storygen.generation.stages import execute_stage
    from storygen.providers.streaming import GenerationEvent
    from storygen.storage.comment_store import LiteraryWrite
    from tests.generation.test_literary_review import mine
    repo,scene,source,notes,_,request=rewrite_case
    text=repo.read_text(source.id)
    def save(revision,comments,**extra):
        return repo.save_draft_with_comments(scene.id,text,'markdown',scene.revision,revision,CommentPayload.model_validate(
            {'general':'Стисліше.','comments':comments}),expected_source_version_id=source.id,**extra)['comment_set']
    marks={quote:[NoteMark(kind='note',key=quote_key(quote),quote=quote,title=quote,origin_scene_id=scene.id,reading='scene')] for quote in ('Вечір був','йшла')}
    noted=save(notes.revision,[mine(text,quote,quote) for quote in marks],literary=LiteraryWrite(marks=marks))
    dismissed=save(noted.revision,[],author_save=True)
    assert [item.quote for item in dismissed.dismissed]==['Вечір був','йшла']
    class Gateway:
        def stream(self,*_):
            yield GenerationEvent(type='delta',text='Вечір був **світлим**. Вона поспішала додому.')
            yield GenerationEvent(type='terminal',finish_reason='stop')
    request=request.model_copy(update={'comment_set_id':dismissed.id,'comment_fingerprint':comment_fingerprint(dismissed,source)})
    attempt=execute_stage(repo,scene.id,'rewrite',build_rewrite_context(repo,request),Gateway(),threading.Event(),lambda _:None)
    apply(repo,scene,attempt)
    assert [item.quote for item in repo.get_comment_set(scene.id).dismissed]==['Вечір був']
