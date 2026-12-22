"""LITERARY-EDITOR: a review becomes comments of drafts, one transaction per scene, never touching the prose.

Every review takes out its own notes of the last time and leaves those of other reviews (spec §6, the replacement table)."""
from dataclasses import dataclass, field

from ..authoring.comments import Comment, CommentAnchor, CommentOrigin, CommentPayload, validate_comment_set
from ..authoring.literary_notes import (Fates, Placement, Unplaced, combine, find_whole, place_notes, readable, unwritten,
                                         without_marks)
from ..authoring.repeats import LANGUAGES, Repeats, find_repeats
from ..domain import RevisionConflict
from ..markdown_document import source_range_text
from ..storage.comment_store import LiteraryWrite
from .literary_material import WorkingText, skip_reason, working_text

CHANGED = 'Сцену змінено під час перевірки'
MOVED = 'Цитату не вдалося однозначно знайти в новому тексті.'


@dataclass
class ReviewResult:
    version_id: str | None = None  # the draft with the comments of the reviewed scene; None when it got none
    created_draft: bool = False
    placed: int = 0
    dropped: int = 0
    unplaced: list[Unplaced] = field(default_factory=list)
    repeats: int = 0
    repeats_dropped: int = 0  # over the ten of a scene and the limits of its comments
    versions: dict[str, str] = field(default_factory=dict)  # scene id -> the draft this review created
    scenes: dict[str, dict] = field(default_factory=dict)  # scene id -> notes and repeats it got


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
        places = [(span.start, span.end) for span in find_whole(readable(target), anchor.display_quote)]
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
    """Scenes of the request, but for `target`, whose working text is another version now."""
    active = {scene.id: scene for scene in view.list_scenes(view.story.id)}
    changed = set()
    for text in texts:
        now = working_text(view, active[text.scene_id]) if text.scene_id in active else None
        if text is not target and (now is None or now.version_id != text.version_id):
            changed.add(text.scene_id)
    return changed


def _own_notes(scene_id):
    """Notes of the by-scenes reviews of the scene, wherever they stand."""
    return lambda mark: (mark.kind, mark.reading, mark.origin_scene_id) == ('note', 'scene', scene_id)


def _is_repeat(mark) -> bool:
    return mark.kind == 'repeat'


def _names(view) -> list[str]:
    from ..characters.models import load_characters
    from ..characters.names import card_names
    ref = view.story.characters_version_id
    return [name for card in (load_characters(view.read_text(ref)) if ref else []) for name in card_names(card)]


def _dismissed_repeats(notes) -> set[str]:
    return {item.key for item in notes.dismissed if item.kind == 'repeat'} if notes else set()


def _repeats(view, dismissed: dict[str, set[str]], targets: list[WorkingText]) -> dict[str, Repeats]:
    """Repeats over the texts of the book as they are now; `targets` — the texts the comments go on."""
    if view.story.language not in LANGUAGES:
        return {}
    chosen = {text.scene_id: text for text in targets}
    scenes = sorted(view.list_scenes(view.story.id), key=lambda scene: scene.position)
    texts = [text for scene in scenes if (text := chosen.get(scene.id) or working_text(view, scene))]
    return find_repeats(texts, _names(view), view.story.language, dismissed)


def _same(before: list[Comment], after: list[Comment]) -> bool:
    return [c.model_dump(exclude={'id'}) for c in before] == [c.model_dump(exclude={'id'}) for c in after]


class _Review:
    """One answer going into the drafts of one or more scenes."""

    def __init__(self, repo, view, texts, notes, changed, reading='scene', origin=None):
        self.repo, self.view, self.texts, self.notes, self.changed = repo, view, texts, notes, changed
        self.reading, self.origin = reading, origin
        self.placements: list[Placement] = []
        self.found: dict = {}  # places of the quotes, the same for every scene
        self.result = ReviewResult()

    def write(self, scene, target, latest, drop, repeats=None) -> None:
        """The notes and repeats of `target` in place of the comments' parts to `drop`; RevisionConflict — nothing is written."""
        before = latest.comments if latest else []
        kept = without_marks(before, drop)
        placement = place_notes(target, self.texts, self.notes, _on_target(self.repo, latest, kept, target), latest.dismissed if latest else [],
                                latest.general if latest else '', changed=self.changed, language=self.view.story.language,
                                repeats=repeats, reading=self.reading, origin=self.origin, found_quotes=self.found)
        self.placements.append(placement)
        new = placement.placed or placement.repeats
        if not new:
            version, created = self.take_out(scene, latest, kept), False
        elif not placement.placed and latest and latest.source_version_id == target.version_id and _same(before, placement.comments):
            version, created = target.version_id, False
        else:
            created = target.head == 'prose'
            version = self._save(scene, latest, target, placement.comments, target.version_id if created else None)
        if created:
            self.result.versions[scene.id] = version
        dropped = placement.repeats_dropped + (repeats.dropped if repeats else 0)
        self.result.repeats += placement.repeats
        self.result.repeats_dropped += dropped
        if new:
            self.result.scenes[scene.id] = {'placed': placement.placed, 'repeats': placement.repeats, 'version_id': version, 'created_draft': created}

    def take_out(self, scene, latest, kept) -> str | None:
        """Old notes leave the draft they stand in, also when the prose is newer: no copy is made for that."""
        if latest is None or kept == latest.comments:
            return None
        ref = self.view.get_version(scene.heads['draft'])
        text = WorkingText(scene.id, scene.position + 1, scene.title, 'draft', ref.id, ref.content_format, self.view.read_text(ref.id))
        return self._save(scene, latest, text, _on_target(self.repo, latest, kept, text), None)

    def _save(self, scene, latest, target, comments, copy_of) -> str:
        payload = CommentPayload.model_validate({'general': latest.general if latest else '',
                                                 'comments': [c.model_dump(exclude={'marks'}) for c in comments]})
        validate_comment_set(target.source, target.content_format, payload)
        try:
            saved = self.repo.save_draft_with_comments(
                scene.id, target.source, target.content_format, scene.revision, latest.revision if latest else 0, payload,
                expected_source_version_id=scene.heads.get('draft'),
                literary=LiteraryWrite(marks={c.id: c.marks for c in comments}, copy_of=copy_of))
        except RevisionConflict:
            raise RevisionConflict(CHANGED) from None
        return saved['version'].id

    def leave(self, target, reason: str) -> None:
        """The scene gets nothing; its quotes only stay in the texts of the comments elsewhere."""
        placement = place_notes(target, self.texts, self.notes, [], [], '', changed=self.changed, language=self.view.story.language,
                                found_quotes=self.found)
        unwritten(placement, self.notes, reason, target.number)
        self.placements.append(placement)

    def write_or_leave(self, scene, target, latest, drop, repeats=None) -> None:
        """Another scene than the reviewed one: a change of it in this very moment does not undo the rest."""
        if skip_reason(self.repo, self.view, scene) is not None:
            return self.leave(target, 'blocked')
        try:
            self.write(scene, target, latest, drop, repeats)
        except RevisionConflict:
            unwritten(self.placements[-1], self.notes, 'source_changed', target.number)

    def finish(self) -> ReviewResult:
        fates: Fates = combine(self.placements)
        self.result.placed, self.result.dropped, self.result.unplaced = fates.placed, fates.dropped, fates.unplaced
        return self.result


def apply_review(repo, target, texts, notes, *, scene_revision: int, comments_revision: int, spread: bool = False) -> ReviewResult:
    """The review of one scene by the by-scenes request. The revisions were read together with the texts.

    `spread` (a run over the book) also puts a note at its quotes in other scenes. The scene itself comes first; the
    others are transactions of their own."""
    view = repo.context_view(repo.get_scene(target.scene_id).story_id)
    scene = view.get_scene(target.scene_id)
    latest = repo.get_comment_set(scene.id)
    if scene.revision != scene_revision or (latest.revision if latest else 0) != comments_revision:
        raise RevisionConflict(CHANGED)
    own = _own_notes(scene.id)
    review = _Review(repo, view, texts, notes, _changed_scenes(view, target, texts), origin=scene.id)
    repeats = _repeats(view, {scene.id: _dismissed_repeats(latest)}, [target]).get(scene.id)
    review.write(scene, target, latest, lambda mark: own(mark) or _is_repeat(mark), repeats)
    review.result.version_id = review.result.scenes.get(scene.id, {}).get('version_id')
    review.result.created_draft = scene.id in review.result.versions
    quoted = {text.scene_id: text for text in texts if spread and text.scene_id not in review.changed}
    for other in view.list_scenes(view.story.id):
        if other.id == scene.id:
            continue
        there = repo.get_comment_set(other.id)
        if other.id in quoted:
            review.write_or_leave(other, quoted[other.id], there, own)
        elif there:
            try:
                review.take_out(other, there, without_marks(there.comments, own))
            except RevisionConflict:
                pass  # the author works there now: the old notes stay until the next review
    return review.finish()


def apply_book(repo, story_id: str, texts, notes, *, repeats: bool) -> ReviewResult:
    """The review of the whole book by one request: every scene on its own, a changed one gets nothing.

    `repeats=False` — the overview after a by-scenes reading, which has just written them."""
    view = repo.context_view(story_id)
    active = {scene.id: scene for scene in view.list_scenes(story_id)}
    review = _Review(repo, view, texts, notes, _changed_scenes(view, None, texts), reading='book')
    latest = {scene_id: repo.get_comment_set(scene_id) for scene_id in active}
    found = _repeats(view, {scene_id: _dismissed_repeats(item) for scene_id, item in latest.items()}, []) if repeats else {}

    def drop(mark):
        return mark.reading == 'book' if mark.kind == 'note' else repeats
    for text in texts:
        if text.scene_id in review.changed:
            review.leave(text, 'source_changed')
        else:
            review.write_or_leave(active[text.scene_id], text, latest[text.scene_id], drop, found.get(text.scene_id))
    return review.finish()


def apply_repeats(repo, story_id: str, scene_id: str, source=None) -> ReviewResult:
    """Only the repeats of one scene, without a model; notes and the author's comments stay."""
    view = repo.context_view(story_id)
    scene = view.get_scene(scene_id)
    target, latest = working_text(view, scene, source), repo.get_comment_set(scene_id)
    review = _Review(repo, view, [target], [], set())
    review.write(scene, target, latest, _is_repeat, _repeats(view, {scene_id: _dismissed_repeats(latest)}, [target]).get(scene_id))
    result = review.finish()
    result.version_id, result.created_draft = result.scenes.get(scene_id, {}).get('version_id'), scene_id in result.versions
    return result
