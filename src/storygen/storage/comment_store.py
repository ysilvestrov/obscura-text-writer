"""Append-only annotations and atomic draft/notes publication."""
import hashlib
from dataclasses import dataclass,field

from ..authoring.comments import ClosedComment,CommentPayload,CommentSet,Comment,CommentOrigin,validate_comment_set,comment_fingerprint
from ..domain import RevisionConflict,Scene,VersionRef,new_id
from ..markdown_document import source_range_text


@dataclass(frozen=True)
class LiteraryWrite:
    """LITERARY-EDITOR: a review of the literary editor saves the draft. `marks` by comment id; `copy_of` — the prose
    version a new draft repeats byte for byte, None when the notes go on the draft the editor read."""
    marks: dict[str,list] = field(default_factory=dict)
    copy_of: str | None = None


class PendingEditorImport(RevisionConflict):
    """The scene already has an editor-import proposal awaiting review (IMPORT-DOCX: no duplicate proposals)."""


def proof_path(story_id,scene_id,digest):
    # Short, deterministic scene+source key; full SHA is always verified on read.
    # The full scene/SHA path plus atomic-write suffix exceeds Windows MAX_PATH.
    key=hashlib.sha256((scene_id+':'+digest).encode()).hexdigest()[:32]
    return f'stories/{story_id}/c/{key}.txt'


def _latest(db,scene_id,id=None):
    row=db.execute('SELECT payload FROM authoring_comment_sets WHERE scene_id=?'+(' AND id=?' if id else '')+' ORDER BY revision DESC LIMIT 1',
                   (scene_id,id) if id else (scene_id,)).fetchone()
    if row is None:return None
    notes=CommentSet.model_validate_json(row[0])
    return notes if id else _on_head(db,notes)


def _on_head(db,notes):
    """R23-COMMENTS-S05: the comments of a set stand only while the draft has the text they were written for. On another
    text the same revision reads as empty: nothing is written, and the comments return together with their text. Read
    inside the caller's transaction. A scene with a set always has a draft head."""
    scene=Scene.model_validate_json(db.execute('SELECT payload FROM scenes WHERE id=?',(notes.scene_id,)).fetchone()[0])
    if scene.heads['draft']==notes.source_version_id:return notes
    ref=VersionRef.model_validate_json(db.execute('SELECT payload FROM versions WHERE id=?',(scene.heads['draft'],)).fetchone()[0])
    if (ref.sha256,ref.content_format)==(notes.source_sha256,notes.content_format):
        return notes.model_copy(update={'source_version_id':ref.id})
    return notes.model_copy(update={'source_version_id':ref.id,'source_sha256':ref.sha256,'content_format':ref.content_format,
                                    'general':'','comments':[],'closed':[]})


def get_comment_set(repo,scene_id,id=None):
    with repo.db.connection() as db:
        db.execute('BEGIN')
        scene=repo._active_scene(db,scene_id);repo._active_story(db,scene.story_id)
        return _latest(db,scene_id,id)


def get_comment_state(repo,scene_id):
    with repo.db.connection() as db:
        db.execute('BEGIN')
        scene=repo._active_scene(db,scene_id);repo._active_story(db,scene.story_id)
        notes=_latest(db,scene_id);current=scene.heads.get('draft')
        ref=repo._get(db,'versions',current,VersionRef) if current else None
        return {'scene':scene,'comment_set':notes,'expected_comments_revision':notes.revision if notes else 0,
                'source_version_id':current,
                'comment_fingerprint':comment_fingerprint(notes,ref) if notes else None}


def read_origin(repo,story_id,scene_id,origin):
    if origin.version_id:
        ref=repo.get_version(origin.version_id)
        if ref.story_id!=story_id or ref.scene_id!=scene_id or ref.kind not in {'draft','edited','manual'} or not ref.complete:
            raise ValueError('Джерело коментаря належить іншому матеріалу')
        if (ref.sha256,ref.content_format)!=(origin.sha256,origin.content_format):raise ValueError('Метадані джерела коментаря не збігаються')
        return repo.read_text(ref.id)
    if origin.relative_path!=proof_path(story_id,scene_id,origin.sha256):
        raise ValueError('Неприпустимий шлях джерела коментаря')
    return repo.files.read(origin.relative_path,origin.sha256).decode('utf-8')


def _resolve_comments(repo,scene,source_ref,payload,marks):
    comments=[];proof_writes={}
    for comment in payload.comments:
        anchor=comment.anchor
        data=anchor.model_dump(exclude={'origin_source'})
        if anchor.state=='needs_review':
            if anchor.origin_source:
                proof=anchor.origin_source;raw=proof.text.encode('utf-8');digest=hashlib.sha256(raw).hexdigest()
                origin=CommentOrigin(relative_path=proof_path(scene.story_id,scene.id,digest),sha256=digest,content_format=proof.content_format)
                proof_writes[origin.relative_path]=(raw,digest)
                original=proof.text
            elif anchor.origin:
                origin=anchor.origin;original=read_origin(repo,scene.story_id,scene.id,origin)
            elif source_ref:
                origin=CommentOrigin(version_id=source_ref.id,sha256=source_ref.sha256,content_format=source_ref.content_format)
                original=repo.read_text(source_ref.id)
            else:raise ValueError('Потрібне початкове джерело зміненого коментаря')
            if original[anchor.start:anchor.end]!=anchor.source_quote or source_range_text(original,anchor.start,anchor.end,origin.content_format)!=anchor.display_quote:
                raise ValueError('Початкова цитата коментаря не відповідає джерелу')
            data['origin']=origin.model_dump()
        elif anchor.origin_source:
            raise ValueError('Чинний коментар не повинен мати історичне джерело')
        comments.append(Comment(id=comment.id,instruction=comment.instruction,anchor=data,marks=marks(comment)))
    for relative,(raw,digest) in proof_writes.items():
        path=repo.files.resolve(relative)
        if path.exists():repo.files.read(relative,digest)
        else:repo.files.write(relative,raw)
    return comments


def _insert_comment_set(db,notes):
    db.execute('INSERT INTO authoring_comment_sets VALUES(?,?,?,?,?,?,?)',
        (notes.id,notes.story_id,notes.scene_id,notes.material_kind,notes.revision,notes.source_version_id,notes.model_dump_json()))


def _same_notes(left,right):
    keys={'source_version_id','source_sha256','content_format','general','comments','dismissed'}
    return left is not None and left.model_dump(include=keys)==right.model_dump(include=keys)


def save_draft_with_comments(repo,scene_id,text,content_format,expected_revision,expected_comments_revision,payload,*,expected_source_version_id,editor_import=None,attempt_factory=None,literary=None,author_save=False,closed=None):
    """`editor_import` marks a new draft version (IMPORT-DOCX). `attempt_factory(draft_ref, view)` runs inside the
    transaction after the draft is published, with a ContextView of that transaction; the attempt it returns is
    inserted on the same connection, so draft, comments and attempt are written together or not at all.
    With `editor_import` a new draft version is always created, even over identical text, so the previous version keeps
    its comment set; the scene is refused (PendingEditorImport) while an earlier import's proposal awaits review.
    A failed transaction deletes the draft blob written for it.
    `literary` is a review of the literary editor (LITERARY-EDITOR); any other save keeps the marks of a comment only while
    its text is unchanged. `author_save` — the author saves in the interface: a deleted note whose quote still stands
    becomes dismissed; every writer carries the dismissed notes on. `closed` — why the author removed a comment, by its ID:
    a note closed as fixed is not dismissed; IDs that were not saved before, or are still there, are left out."""
    if not text.strip():raise ValueError('Чернетка не може бути порожньою')
    if content_format not in {'plain','markdown'}:raise ValueError('Невідомий формат авторського тексту')
    payload=CommentPayload.model_validate(payload.model_dump() if isinstance(payload,CommentPayload) else payload)
    if type(expected_comments_revision) is not int or expected_comments_revision<0:raise ValueError('Потрібна ревізія коментарів')
    scene=repo.get_scene(scene_id)
    if scene.revision!=expected_revision or scene.heads.get('draft')!=expected_source_version_id:
        raise RevisionConflict('Чернетку вже змінено; збережіть робочий текст окремо')
    previous_ref=repo.get_version(expected_source_version_id) if expected_source_version_id else None
    if previous_ref and (previous_ref.story_id!=scene.story_id or previous_ref.scene_id!=scene.id or previous_ref.kind!='draft' or not previous_ref.complete):
        raise ValueError('Неприпустиме джерело коментарів')
    validate_comment_set(text,content_format,payload)
    prior=get_comment_set(repo,scene_id)  # the revision check inside the transaction proves it is still the latest
    before={comment.id:comment for comment in prior.comments} if prior else {}
    def marks(comment):
        if literary is not None:return literary.marks.get(comment.id,[])
        old=before.get(comment.id)
        return old.marks if old is not None and old.instruction==comment.instruction else []
    comments=_resolve_comments(repo,scene,previous_ref,payload,marks)
    from .literary_store import kept_dismissals,new_dismissals
    remaining={comment.id for comment in comments}
    closings=[ClosedComment(comment_id=id,reason=closed[id]) for id in before if id in closed and id not in remaining] if closed and author_save else []
    dismissed=kept_dismissals([*(prior.dismissed if prior else []),
        *(new_dismissals(prior.comments,remaining,{item.comment_id for item in closings if item.reason=='fixed'}) if prior and author_save else [])],text,content_format)
    copy_of=literary.copy_of if literary is not None else None
    same_text=previous_ref is not None and previous_ref.content_format==content_format and repo.read_text(previous_ref.id)==text
    changed=not same_text or editor_import is not None or copy_of is not None
    ref=previous_ref
    if changed:
        from ..memory.forwarding import projection_policy
        policy=projection_policy(repo.context_view(scene.story_id),scene_id)
        id=new_id();raw=text.encode('utf-8')
        # SCENE-OUTLINE §1.1: an edit of an outline stays an outline; an editor's DOCX and a copy of the prose are prose.
        form=previous_ref.draft_form if previous_ref is not None and editor_import is None and copy_of is None else None
        ref=VersionRef(id=id,story_id=scene.story_id,scene_id=scene_id,kind='draft',content_format=content_format,
            sha256=hashlib.sha256(raw).hexdigest(),relative_path=f'stories/{scene.story_id}/versions/{id}.txt',manual_projection_policy=policy,
            editor_import=editor_import,draft_form=form,literary_copy_of=copy_of)
        repo.files.write(ref.relative_path,raw)
    try:
        notes=_publish(repo,scene,scene_id,ref,previous_ref,changed,same_text,expected_revision,expected_source_version_id,
                       expected_comments_revision,payload,comments,dismissed,closings,editor_import,literary,attempt_factory)
    except BaseException:
        if changed:  # the version was never registered: an unlisted blob would fail fsck and every backup (orphan_blob)
            try:repo.files.resolve(ref.relative_path).unlink(missing_ok=True)
            except OSError:pass
        raise
    return {'scene':repo.get_scene(scene_id),'version':ref,'comment_set':notes}


def _pending_editor_import(db,scene_id):
    return db.execute("SELECT 1 FROM stage_attempts WHERE scene_id=? AND json_extract(payload,'$.state')='needs_review' "
                      "AND json_extract(payload,'$.context.editor_import') IS NOT NULL LIMIT 1",(scene_id,)).fetchone() is not None


def _publish(repo,scene,scene_id,ref,previous_ref,changed,same_text,expected_revision,expected_source_version_id,
             expected_comments_revision,payload,comments,dismissed,closings,editor_import,literary,attempt_factory):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        current=repo._active_scene(db,scene_id);repo._active_story(db,current.story_id)
        latest=_latest(db,scene_id)
        if current.revision!=expected_revision or current.heads.get('draft')!=expected_source_version_id:
            raise RevisionConflict('Чернетку вже змінено; збережіть робочий текст окремо')
        if (latest.revision if latest else 0)!=expected_comments_revision:
            raise RevisionConflict('Коментарі змінено в іншій вкладці або Літературним редактором. Скопіюйте незбережений текст і відкрийте чернетку знову')
        if editor_import is not None and _pending_editor_import(db,scene_id):
            raise PendingEditorImport('Спершу вирішіть пропозицію попереднього імпорту редакції.')
        if literary is not None:
            from .literary_store import has_live_proposal
            if has_live_proposal(db,current):raise RevisionConflict('Сцена має нерозв’язану пропозицію')
        if changed:
            db.execute('INSERT INTO versions VALUES(?,?,?,?,?)',(ref.id,ref.story_id,ref.scene_id,ref.kind,ref.model_dump_json()))
            current.heads['draft']=ref.id;current.head_revisions['draft']=current.head_revisions.get('draft',0)+1;current.revision+=1
            from .outline import outline_mode_after
            current.outline_mode=outline_mode_after(current,ref,'docx' if editor_import is not None or literary is not None and literary.copy_of else 'comments')  # SCENE-OUTLINE
            from .stylist_mode import stylist_mode_after
            current.stylist_mode=stylist_mode_after(current,ref)  # STYLIST-MODE-S03
            repo._save_scene(db,current)
            if previous_ref and not same_text:  # identical bytes leave every dependent valid
                from .invalidation import invalidate_in_transaction
                invalidate_in_transaction(repo,db,[previous_ref.id],exclude=[ref.id])
            repo._touch_story(db,current.story_id)
        notes=CommentSet(story_id=scene.story_id,scene_id=scene.id,revision=expected_comments_revision+1,
            source_version_id=ref.id,source_sha256=ref.sha256,content_format=ref.content_format,general=payload.general,comments=comments,dismissed=dismissed,closed=closings)
        if _same_notes(latest,notes):notes=latest
        elif latest is None and not notes.general and not notes.comments and not notes.dismissed:notes=None
        else:_insert_comment_set(db,notes)
        if attempt_factory is not None:
            from .context_view import ContextView
            from .repository import insert_attempt
            attempt=attempt_factory(ref,ContextView(repo,db,current.story_id))
            if attempt is not None:insert_attempt(db,attempt)
    return notes
