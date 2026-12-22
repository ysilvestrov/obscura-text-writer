"""LITERARY-EDITOR: a review of one scene becomes comments of its draft, in one transaction, never touching the prose."""
from dataclasses import dataclass, field

from ..authoring.comments import Comment, CommentAnchor, CommentOrigin, CommentPayload, validate_comment_set
from ..authoring.literary_notes import Unplaced, find_quote, paragraphs, place_notes, without_scene_notes
from ..domain import RevisionConflict
from ..markdown_document import source_range_text
from ..storage.comment_store import LiteraryWrite
from .literary_material import WorkingText, working_text

CHANGED = 'Сцену змінено під час перевірки'
MOVED = 'Цитату не вдалося однозначно знайти в новому тексті.'


@dataclass
class ReviewResult:
    version_id: str | None  # the draft that holds the comments; None when nothing was written
    created_draft: bool
    placed: int
    dropped: int
    unplaced: list[Unplaced] = field(default_factory=list)


def _moved(comment: Comment, old, target) -> Comment:
    """The comment on the text of `target`: a valid anchor for the only place of its quote, else to be checked by the author."""
    anchor = comment.anchor
    if anchor.state != 'valid':
        return comment
    raw = anchor.source_quote
    places = []
    if old.content_format == target.content_format:
        at = target.source.find(raw)
        while at >= 0:
            places.append((at, at + len(raw)))
            at = target.source.find(raw, at + 1)
    if not places:
        places = [(span.start, span.end) for span in find_quote(paragraphs(target.source, target.content_format), anchor.display_quote)]
    if len(places) == 1:
        start, end = places[0]
        try:
            shown = source_range_text(target.source, start, end, target.content_format)
            return comment.model_copy(update={'anchor': CommentAnchor(start=start, end=end, source_quote=target.source[start:end], display_quote=shown)})
        except ValueError:
            pass  # the same letters are not a visible range here
    return _to_check(comment, old)


def _to_check(comment: Comment, old) -> Comment:
    origin = CommentOrigin(version_id=old.id, sha256=old.sha256, content_format=old.content_format)
    return comment.model_copy(update={'anchor': CommentAnchor.model_validate(
        {**comment.anchor.model_dump(), 'state': 'needs_review', 'reason': MOVED, 'origin': origin.model_dump()})})


def _on_target(repo, latest, comments: list[Comment], target) -> list[Comment]:
    """The comments of the last set on the text the review read; two that would now overlap are not both valid."""
    if latest is None or latest.source_version_id == target.version_id:
        return comments
    old = repo.get_version(latest.source_version_id)
    result, taken = [], []
    for comment in comments:
        moved = _moved(comment, old, target)
        anchor = moved.anchor
        if anchor.state == 'valid' and any(anchor.start < end and anchor.end > start for start, end in taken):
            moved = _to_check(comment, old)
        elif anchor.state == 'valid':
            taken.append((anchor.start, anchor.end))
        result.append(moved)
    return result


def request_texts(view, rows) -> list[WorkingText]:
    """The working texts of a request from its `[[scene_id, number, version_id]]`, the reviewed scene last."""
    texts = []
    for scene_id, number, version_id in rows:
        scene, ref = view.get_scene(scene_id), view.get_version(version_id)
        head = 'draft' if scene.heads.get('draft') == version_id else 'prose'
        texts.append(WorkingText(scene_id, number, scene.title, head, version_id, ref.content_format, view.read_text(version_id)))
    return texts


def _changed_scenes(view, target, texts) -> set[str]:
    """Scenes of the request whose working text is another version now."""
    active = {scene.id: scene for scene in view.list_scenes(view.story.id)}
    changed = set()
    for text in texts:
        now = working_text(view, active[text.scene_id]) if text.scene_id in active else None
        if text.scene_id != target.scene_id and (now is None or now.version_id != text.version_id):
            changed.add(text.scene_id)
    return changed


def apply_review(repo, target, texts, notes, *, scene_revision: int, comments_revision: int) -> ReviewResult:
    """Replace the notes of the last review of the scene with `notes`. The revisions were read together with the texts."""
    story_id = repo.get_scene(target.scene_id).story_id
    view = repo.context_view(story_id)
    scene = view.get_scene(target.scene_id)
    latest = repo.get_comment_set(scene.id)
    if scene.revision != scene_revision or (latest.revision if latest else 0) != comments_revision:
        raise RevisionConflict(CHANGED)
    before = latest.comments if latest else []
    kept = without_scene_notes(before, scene.id)
    general = latest.general if latest else ''
    placement = place_notes(target, texts, notes, _on_target(repo, latest, kept, target), latest.dismissed if latest else [], general,
                            changed=_changed_scenes(view, target, texts), language=view.story.language)
    result = ReviewResult(None, False, placement.placed, placement.dropped, placement.unplaced)
    if not placement.placed and kept == before:
        return result
    copy = target.head == 'prose'
    payload = CommentPayload.model_validate({'general': general, 'comments': [c.model_dump(exclude={'marks'}) for c in placement.comments]})
    validate_comment_set(target.source, target.content_format, payload)
    try:
        saved = repo.save_draft_with_comments(
            scene.id, target.source, target.content_format, scene_revision, comments_revision, payload,
            expected_source_version_id=scene.heads.get('draft'),
            literary=LiteraryWrite(marks={c.id: c.marks for c in placement.comments}, copy_of=target.version_id if copy else None))
    except RevisionConflict:
        raise RevisionConflict(CHANGED) from None
    result.version_id, result.created_draft = saved['version'].id, copy
    return result
