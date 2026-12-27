"""R16-META-S05: a hint for the card's AI involvement from the share of the final text's words that the AI wrote.

Each word of a version carries a mark: written by AI or by the author. The model's prose from a plan or an outline is
all AI; the author's draft and an outline are all the author's. A version made from another one keeps the marks of the
words it shares with it (a word-level alignment); its own new words are the author's (manual prose, a Ghost Mode
rewrite) or the AI's (the Obscura editor, a model draft made from the scene's own text). A model's copy of an earlier
text keeps that text's marks. The hint is only shown to the author; it is never written to the card."""
import difflib
import hashlib
import threading
from collections import Counter, OrderedDict, defaultdict
from typing import Callable, Literal

from ..domain import VersionRef
from ..publication_models import AiInvolvement
from ..storage.outline import is_outline
from ..words import WORD

HintReason = Literal['no_prose', 'imported_or_unknown', 'all_manual', 'all_generated', 'mostly_author', 'mostly_ai']

# A read failure in storage (missing row or file, unparsable payload, StorageCorruption) — the hint degrades, the card
# read does not fail. pydantic's ValidationError, UnicodeDecodeError and StorageCorruption are all ValueError.
READ_FAILURES = (KeyError, ValueError, OSError)
UNKNOWN_HINT = {'value': 'unknown', 'reason': 'imported_or_unknown', 'scenes': {}, 'ai_share': None}

PROSE_KINDS = frozenset({'manual', 'edited'})
TEXT_KINDS = PROSE_KINDS | {'draft'}
SHOWN_RANGE = {'assisted': (0.01, 0.5), 'ai_edited': (0.51, 0.99)}
REASONS: dict[AiInvolvement, HintReason] = {'manual': 'all_manual', 'assisted': 'mostly_author', 'ai_edited': 'mostly_ai',
                                            'generated': 'all_generated'}

Words = tuple[int, int]  # (AI words, all words) of a scene's final text

# Two unrelated texts in one language share a few percent of single words by chance: a shared run shorter than this
# never makes a word the AI's. It guards attribution to the AI only: a word matched with the author's text, in a run of
# any length, stays the author's.
MIN_RUN = 3


def is_model_draft(draft: VersionRef) -> bool:
    """Obscura stages carry source_run_id; chat text through MCP carries external_origin, even without a model name."""
    return draft.source_run_id is not None or draft.external_origin is not None


def _model_drafts(versions: list[VersionRef]) -> frozenset[str]:
    """Ids of the scene's model drafts a manual head is compared with: a model-origin draft whose sha256 equals no
    earlier author-made version (manual prose or an author draft); one that does is a copy of the author's text (the
    editor loop's initial draft). Earlier is the smaller created_at, on a tie the earlier position in storage order
    (`versions` comes in rowid order). An outline is not the model's prose, and a Ghost Mode rewrite is the author's
    text; neither is in the set (storage/outline.py::_model_prose). The marks of a model draft are `_Scene._mark`'s."""
    order = {v.id: (v.created_at, i) for i, v in enumerate(versions)}
    author = [v for v in versions if v.kind == 'manual' or (v.kind == 'draft' and not is_model_draft(v))]
    return frozenset(d.id for d in versions if d.kind == 'draft' and is_model_draft(d) and not is_outline(d)
                     and d.ghost_rewrite is None and not any(a.sha256 == d.sha256 and order[a.id] < order[d.id] for a in author))


def _newest(drafts) -> VersionRef | None:
    """The latest by created_at; on a tie the later one in storage order (drafts come in rowid order)."""
    ordered = sorted(drafts, key=lambda d: d.created_at)
    return ordered[-1] if ordered else None


def _edited_source(head: VersionRef, named: list[VersionRef], drafts: list[VersionRef]) -> VersionRef | None:
    """The text the Obscura editor worked on: the newest of the scene's texts named in the head's input_refs (a draft
    or the selected prose), else the newest draft created before it."""
    if named:
        return _newest(named)
    return _newest(d for d in drafts if d.created_at < head.created_at)


_BLOCKS: OrderedDict = OrderedDict()
_BLOCKS_LOCK = threading.Lock()
_BLOCKS_MAX = 4096


def _digest(words: list[str]) -> bytes:
    return hashlib.sha256('\x00'.join(words).encode('utf-8')).digest()


def matched_blocks(source: list[str], final: list[str]) -> tuple[tuple[int, int, int], ...]:
    """(source index, final index, length) of the words the final text shares with the source, in order.

    difflib on word lists with the default autojunk: in texts of 200+ words a word more frequent than 1% does not start
    a match but joins one next to it (about ten times faster on a heavily edited 3000-word scene, a few words less).
    Alignments are a pure function of the two texts and are kept by content across reads (the card page re-reads the
    hint on focus)."""
    key = (_digest(source), _digest(final))
    with _BLOCKS_LOCK:
        if key in _BLOCKS:
            _BLOCKS.move_to_end(key)
            return _BLOCKS[key]
    blocks = tuple((b.a, b.b, b.size) for b in difflib.SequenceMatcher(None, source, final).get_matching_blocks() if b.size)
    with _BLOCKS_LOCK:
        _BLOCKS[key] = blocks
        while len(_BLOCKS) > _BLOCKS_MAX:
            _BLOCKS.popitem(last=False)
    return blocks


def inherit(source: list[str], marks: list[bool], final: list[str], new_word_is_ai: bool) -> list[bool]:
    """The final text's marks: a word in a shared run of at least MIN_RUN words keeps the source word's mark; in a
    shorter run an author's word stays the author's and an AI word counts as new; unmatched words get new_word_is_ai."""
    result = [new_word_is_ai] * len(final)
    for i, j, size in matched_blocks(source, final):
        kept = marks[i:i + size]
        result[j:j + size] = kept if size >= MIN_RUN else [mark and new_word_is_ai for mark in kept]
    return result


class _Scene:
    """The marks of one scene's versions, each computed once."""
    def __init__(self, versions: list[VersionRef], read: Callable[[VersionRef], str]):
        self.read = read
        self.drafts = [v for v in versions if v.kind == 'draft']
        self.edited = [v for v in versions if v.kind == 'edited']
        self.by_id = {v.id: v for v in versions}
        self.order = {v.id: (v.created_at, i) for i, v in enumerate(versions)}
        self.models = _model_drafts(versions)
        self.words: dict[str, list[str]] = {}
        self.marks: dict[str, list[bool]] = {}

    def text(self, version: VersionRef) -> list[str]:
        if version.id not in self.words:
            self.words[version.id] = WORD.findall(self.read(version))
        return self.words[version.id]

    def mark(self, version: VersionRef, seen: frozenset[str] = frozenset()) -> list[bool]:
        if version.id not in self.marks:
            self.marks[version.id] = self._mark(version, seen | {version.id})
        return self.marks[version.id]

    def earlier(self, version: VersionRef) -> list[VersionRef]:
        """The scene's texts (drafts and prose, outlines included) created before the version: the smaller created_at,
        on a tie the earlier position in storage order."""
        return [v for v in self.by_id.values() if v.kind in TEXT_KINDS and self.order[v.id] < self.order[version.id]]

    def named(self, version: VersionRef) -> list[VersionRef]:
        """The scene's earlier non-outline texts named in the version's input_refs (which also name the brief, the
        cards, the memory and other scenes' prose)."""
        return [v for v in self.earlier(version) if v.id in version.input_refs and not is_outline(v)]

    def _without_author_words(self, version: VersionRef, marks: list[bool]) -> list[bool]:
        """EDIT-SENTENCE-GROUPS-S07: the words the author put into the model's rewrite are the author's."""
        if version.author_words is None:
            return marks
        starts = [match.start() for match in WORD.finditer(self.read(version))]
        return [mark and not any(left <= start < right for left, right in version.author_words)
                for start, mark in zip(starts, marks)]

    def _mark(self, version: VersionRef, seen: frozenset[str]) -> list[bool]:
        words = self.text(version)
        if version.kind == 'draft' and is_model_draft(version) and not is_outline(version) and version.ghost_rewrite is None:
            # A model's copy keeps the marks of the earliest text it equals; a model draft made from the scene's own
            # text keeps the marks of what it shares with it and its new words are the AI's; any other is all AI.
            # Every source is strictly earlier, so the lookups never loop.
            same = [v for v in self.earlier(version) if v.sha256 == version.sha256 and not is_outline(v)]
            if same:
                return list(self.mark(min(same, key=lambda v: self.order[v.id]), seen))
            named = self.named(version)
            if named:
                source = _newest(named)
                return self._without_author_words(version, inherit(self.text(source), self.mark(source, seen), words, True))
            return self._without_author_words(version, [True] * len(words))
        if version.kind == 'edited':
            # The editor is a model: its new words are the AI's; without a text to compare with, all of them are. The
            # source is strictly earlier, so the head it may name is marked as a source, not skipped.
            source = _edited_source(version, self.named(version), self.drafts)
            if source is None:
                return [True] * len(words)
            return inherit(self.text(source), self.mark(source, seen), words, True)
        if version.ghost_rewrite is not None:
            # The author's rewrite of its source: only words kept from the model's prose stay the AI's. A source no
            # longer among the scene's versions is replaced by the scene's model prose it matches best.
            source = self.by_id.get(version.ghost_rewrite.source_draft_id)
            if source is None or source.id in seen:
                return self.best(version, [self.by_id[id] for id in self.models], seen)
            return inherit(self.text(source), self.mark(source, seen), words, False)
        if version.kind == 'manual':
            # Manual prose that is not the head, as the source of a copy or an edit: compared with the scene's model
            # drafts, Ghost rewrites and edits created before it, as the head is with all of them.
            return self.best(version, [v for v in self.earlier(version) if v.id in self.models or v.kind == 'edited'
                                       or (v.kind == 'draft' and v.ghost_rewrite is not None)], seen)
        # The author's draft, an outline: the author's.
        return [False] * len(words)

    def best(self, version: VersionRef, candidates: list[VersionRef], seen: frozenset[str]) -> list[bool]:
        """The author's text compared with each candidate: the one that leaves the most AI words wins (a manual head
        may come from any of the scene's model drafts or edits); new words are the author's."""
        words = self.text(version)
        best = [False] * len(words)
        found = 0
        have = Counter(words)
        bounded = []
        for candidate in candidates:
            if candidate.id in seen or candidate.id == version.id:
                continue
            marks = self.mark(candidate, seen)
            ai = Counter(w for w, m in zip(self.text(candidate), marks) if m)
            bounded.append((sum((ai & have).values()), candidate, marks))
        # Most AI words it could share first; a candidate that cannot beat the best so far is not aligned.
        for bound, candidate, marks in sorted(bounded, key=lambda item: -item[0]):
            if bound <= found:
                break
            if candidate.sha256 == version.sha256:
                result = list(marks)
            else:
                result = inherit(self.text(candidate), marks, words, False)
            if sum(result) > found:
                best, found = result, sum(result)
        return best


def scene_words(head: VersionRef, versions: list[VersionRef], read: Callable[[VersionRef], str]) -> Words | None:
    """(AI words, all words) of the scene's prose head; None when the scene's prose came from an imported manuscript."""
    if head.manuscript_import is not None or any(v.manuscript_import is not None for v in versions if v.kind in PROSE_KINDS):
        return None
    scene = _Scene(versions, read)
    # Bottom-up: every source of a copy, a named draft, an edit or manual prose is strictly earlier, so marking the
    # scene's texts oldest first finds it memoised and recursion stays shallow however long the chain of edits.
    for version in sorted((v for v in versions if v.kind in TEXT_KINDS), key=lambda v: scene.order[v.id]):
        scene.mark(version)
    if head.kind == 'edited':
        marks = scene.mark(head)
    elif head.kind == 'manual':
        candidates = [scene.by_id[id] for id in sorted(scene.models)] + \
            [d for d in scene.drafts if d.ghost_rewrite is not None] + scene.edited
        marks = scene.best(head, candidates, frozenset({head.id}))
    else:
        raise ValueError(f'prose head of kind {head.kind}')
    return sum(marks), len(marks)


def share_value(ai: int, total: int) -> AiInvolvement:
    """0 → manual; up to half → assisted; more than half but not all → ai_edited; all → generated (exact integers)."""
    if ai == 0:
        return 'manual'
    if ai == total:
        return 'generated'
    return 'assisted' if 2 * ai <= total else 'ai_edited'


def aggregate(scenes: list[Words | None]) -> tuple[AiInvolvement, HintReason, float | None]:
    """The book from its scenes with prose (None: an imported or unreadable scene): value, reason and the AI share."""
    if not scenes:
        return 'unknown', 'no_prose', None
    if any(s is None for s in scenes):
        return 'unknown', 'imported_or_unknown', None
    ai, total = sum(s[0] for s in scenes), sum(s[1] for s in scenes)
    if total == 0:
        return 'unknown', 'no_prose', None
    value = share_value(ai, total)
    return value, REASONS[value], ai / total


def shown_share(value: AiInvolvement, share: float | None) -> float | None:
    """Two decimals that stay inside the value's range: assisted 0.01..0.50, ai_edited 0.51..0.99."""
    if share is None:
        return None
    low, high = SHOWN_RANGE.get(value, (0.0, 1.0))
    return min(max(round(share, 2), low), high)


def _scene(view, head_id: str, versions: list[VersionRef]) -> Words | None:
    def read(ref: VersionRef) -> str:
        return view.read_blob(ref.relative_path, ref.sha256).decode('utf-8')
    try:
        return scene_words(view.versions[head_id], versions, read)
    except (*READ_FAILURES, RecursionError):  # RecursionError: a backstop for a source chain that still nests deeply
        return None


def ai_involvement_hint(repo, story_id: str) -> dict:
    """Prose heads of active scenes, the scenes' version metadata and the texts of their prose and drafts from one
    snapshot; no plan or idea is read."""
    view = repo.context_view(story_id)
    by_scene: dict[str, list[VersionRef]] = defaultdict(list)
    for version in view.versions.values():
        by_scene[version.scene_id].append(version)
    scenes: list[Words | None] = []
    for scene in view.list_scenes(story_id):
        head_id = view.effective_scene(scene.id).heads.get('prose')
        if head_id:
            scenes.append(_scene(view, head_id, by_scene[scene.id]))
    value, reason, share = aggregate(scenes)
    # A scene whose prose has no words is left out of the counts (it still counts as prose for no_prose).
    counts = Counter('unknown' if s is None else share_value(*s) for s in scenes if s != (0, 0))
    return {'value': value, 'reason': reason, 'scenes': dict(counts), 'ai_share': shown_share(value, share)}
