"""LOCATION-ENTRIES-S16 (stage `place_compare`; design «Суперечності у відомостях місця», §5): the scenes that wait for
the comparison and the one-transaction write of the model's answer: an open contradiction for every pair that cannot
both be true, a mark on every pair that was answered."""
import secrets
from collections.abc import Callable, Mapping, Sequence

from ..domain import Scene
from ..location_entries import Contradiction, EntrySource, LocationConflict, LocationEntry, current_entries, merge_group
from ..location_setting import conflict_sources
from ..place_compare import REASON_LIMIT, CompareItem, Newer, book_pairs, pair_mark, scene_pairs
from .location_contradictions import Cards, convert_conflict, target_of
from .location_setting import SKIP_UNCHANGED, SceneGone, setting_skip
from .locations import (EntryRefused, StoryLocation, _head_texts, load_locations, quote_check, quote_places, transaction_texts,
                        view_locations, write_cards_in_transaction)

SKIP_SETTING, SKIP_NOTHING = 'setting', 'nothing'


def told_by(positions: Mapping[str, int], texts) -> Callable[[LocationConflict], list[EntrySource]]:
    """The scenes that still say the text of an open conflict, each with where its quote is now; none for one of a file."""
    says = quote_check(positions, texts)
    return lambda conflict: quote_places([s for s in conflict_sources(conflict) if says(s.scene_id, s.quote)], positions, texts)


def _ready(view, story, scene: Scene) -> str | None:
    """Why the scene is not compared whatever its texts are, or None. A scene whose own setting waits to be written
    (`setting`) is compared after it: the stage would take back or give anew what is asked about here."""
    reason = setting_skip(view, story, scene)
    return SKIP_SETTING if reason is None else None if reason == SKIP_UNCHANGED else reason


def _asking(view, story, scenes: Sequence[Scene]) -> set[str]:
    """The scenes that can take the stage at all; one whose setting waits is among them, and its texts wait with it."""
    return {s.id for s in scenes if _ready(view, story, s) in (None, SKIP_SETTING)}


def view_pairs(view, scene_id: str | None = None) -> dict[str, list[Newer]]:
    """`book_pairs` of the book on a context view."""
    scenes = view.peek_scenes(view.story.id)
    positions = {s.id: s.position for s in scenes}
    return book_pairs(list(view_locations(view).values()), positions, told_by(positions, _head_texts(view)), scene_id,
                      _asking(view, view.story, scenes))


def compare_skip(view, story, scene: Scene) -> str | None:
    """Why the stage does not run for the scene, or None when it runs: the reasons of `setting_skip`, `setting`, and
    `nothing` when no pair waits."""
    reason = _ready(view, story, scene)
    if reason is not None:
        return reason
    return None if view_pairs(view, scene.id) else SKIP_NOTHING


def waiting_compare(view, story, scene_ids=None) -> dict[str, list[Newer]]:
    """Scene id -> the new texts of it that wait for the comparison, in book order; with `scene_ids`, only those scenes.
    The plan of the separate run and the count on the «Локації» page both read this."""
    pairs = view_pairs(view)
    wanted = pairs.keys() if scene_ids is None else pairs.keys() & set(scene_ids)
    return {s.id: pairs[s.id] for s in view.list_scenes(story.id) if s.id in wanted and _ready(view, story, s) is None}


def _held(cards: Cards, id: str) -> LocationEntry | LocationConflict | None:
    return next((new for card in cards.values() for new in (*card.entries, *card.conflicts) if new.id == id), None)


def _contradict(cards: Cards, new: LocationEntry, older_id: str, reason: str):
    card = next(card for card in cards.values() if new in card.entries)
    card.contradictions = [*card.contradictions, Contradiction(
        id='ct_' + secrets.token_hex(12), aspect=new.aspect, entry_ids=[older_id, new.id], by='model', reason=reason)]


def _replace_file_text(cards: Cards, scene_id: str, conflict: LocationConflict, sources: Sequence[EntrySource],
                       positions: Mapping[str, int], reason: str):
    """The conflict of the prose with the text of a file becomes an entry from this scene and an open contradiction, so
    the prose holds from its scene until the author decides. Left as it is when what it is asked about has changed since
    by another answer, or the card is full."""
    card = next(card for card in cards.values() if any(held.id == conflict.id for held in card.conflicts))
    owner = next((held for held in cards.values() if any(entry.id == conflict.entry_id and entry.origin == 'imported'
                                                         for entry in held.entries)), None)
    if owner is None:
        return
    target = target_of(cards, card.id)
    if all(entry.id != conflict.entry_id for entry in current_entries(cards, [target], positions, positions[scene_id])[target]):
        return
    said = sorted((s for s in sources if s.kind == 'prose' and s.scene_id in positions), key=lambda s: positions[s.scene_id])
    conflict = conflict.model_copy(update={'scene_id': scene_id, 'quote': said[0].quote, 'origin': said[0].by})
    try:
        convert_conflict(cards, card.id, conflict, said, 'open', None, positions, owner.id, owner.id, by='model', reason=reason)
    except EntryRefused:   # a full card, refused before anything is changed: the older text goes on
        return


def _marked(cards: Cards, new: LocationEntry | LocationConflict, marks: Sequence[str]) -> list[str]:
    """The marks of the new text with `marks` added, without those of texts that are not in its place any more."""
    holder = next(card for card in cards.values() if new in card.entries or new in card.conflicts)
    known = {pair_mark(entry.id, entry.text, new.text) for id in merge_group(cards, target_of(cards, holder.id))
             for entry in cards[id].entries}
    return [mark for mark in dict.fromkeys([*new.compared, *marks]) if mark in known]


def _mark(cards: Cards, id: str, marks: Sequence[str]):
    new = _held(cards, id)
    if new is None:
        return
    changed = new.model_copy(update={'compared': _marked(cards, new, marks)})
    for card in cards.values():
        card.entries = [changed if held is new else held for held in card.entries]
        card.conflicts = [changed if held is new else held for held in card.conflicts]


def apply_comparison(repo, story_id: str, scene_id: str, asked: Sequence[Mapping], items: Sequence[CompareItem]) -> dict:
    """One BEGIN IMMEDIATE transaction on fresh state. `asked[n-1]` is the new text `n` of the request: its `id` and the
    `marks` of its older texts in the order they were numbered. A pair counts only while it is still among the pairs of
    the scene (`scene_pairs`), which are worked out once, before the first answer is written: a text changed, deleted or
    decided on since is passed over. Every pair answered gets its mark; `contradicts` also gives an open contradiction
    with each of its targets. When no pair is left, or the scene does not take the stage any more, nothing is written and
    the result says `stale`. The story revision moves on by one only when a card changed."""
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story = repo._active_story(db, story_id)
        try:
            scene = repo._active_scene(db, scene_id)
        except KeyError as error:
            raise SceneGone(*error.args) from None
        if scene.story_id != story_id:
            raise KeyError('Сцена належить іншому твору')
        scenes = [Scene.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM scenes WHERE story_id=?', (story_id,))]
        positions = {s.id: s.position for s in scenes if not s.trashed_at}
        told = told_by(positions, transaction_texts(repo, db, scenes))
        cards = load_locations(db, story_id)
        pairs = {} if _ready(None, story, scene) is not None else {
            new.id: {mark: older_id for older_id, _, mark in new.older} for new in scene_pairs(
                list(cards.values()), scene_id, positions, told, _asking(None, story, [s for s in scenes if not s.trashed_at]))}
        contradictions = compared = 0
        for item, request in zip(items, asked, strict=True):
            fresh = {n: mark for n, mark in enumerate(request['marks'], 1) if mark in pairs.get(request['id'], {})}
            if not fresh:
                continue
            compared += len(fresh)
            for n in (n for n in item.targets if n in fresh and item.relation == 'contradicts'):
                new, reason = _held(cards, request['id']), item.reason.strip()[:REASON_LIMIT]
                if isinstance(new, LocationEntry):
                    _contradict(cards, new, pairs[new.id][fresh[n]], reason)
                    contradictions += 1
                elif new is not None:
                    before = sum(len(card.contradictions) for card in cards.values())
                    _replace_file_text(cards, scene_id, new, told(new), positions, reason)
                    contradictions += sum(len(card.contradictions) for card in cards.values()) - before
            _mark(cards, request['id'], list(fresh.values()))
        checked = [StoryLocation.model_validate(card.model_dump()) for card in cards.values()]
        _, dependent = write_cards_in_transaction(repo, db, story_id, checked)
    return {'contradictions': contradictions, 'compared': compared, 'stale': not compared, 'dependent_scene_ids': dependent}
