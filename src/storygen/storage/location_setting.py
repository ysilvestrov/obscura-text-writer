"""LOCATION-ENTRIES (stage `place_setting`, design §4.1–§4.3): the stage key of a scene, the reasons to skip the stage,
the material the model sees and the one-transaction write of its answer into the location cards."""
import hashlib
import secrets
from collections.abc import Mapping, Sequence
from typing import NamedTuple

from ..domain import Scene
from ..location_entries import ENTRIES_PER_CARD, SINGLE_ASPECTS, current_entries
from ..location_setting import (SettingItem, leave_places, live_conflicts, rerun_setting, retract_reopened,
                                retract_scene)
from ..locations import canonical
from .locations import (StoryLocation, _canonical_chain, load_locations, quote_check, transaction_texts, view_locations,
                        write_cards_in_transaction, _write as store_card)

SKIP_NO_PLACES, SKIP_NO_PROSE, SKIP_FLASHBACK, SKIP_BIBLE, SKIP_UNCHANGED = (
    'no_places', 'no_prose', 'flashback', 'bible', 'unchanged')


def setting_key(scene: Scene) -> str | None:
    """sha256 of the prose head and the sorted place ids; None without a prose head or places."""
    prose_id=scene.heads.get('prose')
    if not prose_id or not scene.location_ids:return None
    return hashlib.sha256((prose_id+'\n'+','.join(sorted(scene.location_ids))).encode('utf-8')).hexdigest()


def waiting_scene_ids(view, story, scene_ids=None) -> list[str]:
    """Active scenes of the book, in book order, whose `place_setting` runs now (`setting_skip` gives None); with
    `scene_ids`, only those of them (a gone or trashed one is left out). The plan of the separate run
    (`generation.setting_plan`) and the count on the «Локації» page (`locations_view`) both read this list."""
    scenes = view.list_scenes(story.id)
    wanted = None if scene_ids is None else set(scene_ids)
    return [s.id for s in scenes if (wanted is None or s.id in wanted) and setting_skip(view, story, s) is None]


def setting_skip(view, story, scene: Scene) -> str | None:
    """Why the stage does not run for the scene, checked in this order, or None when it runs. A flashback and a world
    bible scene are told apart as the `memory` stage does (`is_flashback`, `story.series_bible`)."""
    from ..memory.story_time import is_flashback
    if not scene.location_ids:return SKIP_NO_PLACES
    if not scene.heads.get('prose'):return SKIP_NO_PROSE
    if is_flashback(scene):return SKIP_FLASHBACK
    if story.series_bible:return SKIP_BIBLE
    if scene.place_setting_key==setting_key(scene):return SKIP_UNCHANGED
    return None


class SceneGone(KeyError):
    """The scene of the stage is in the trash or gone by the time its answer is applied."""


class SettingMaterial(NamedTuple):
    places: dict[str,str]   # l<N> -> canonical card id
    refs: dict[str,str]     # e<N> -> entry id
    places_text: str
    prose: str
    scene_places: list[str]   # paths of the scene's own places (canonical cards), in the scene's order


def _subtree(cards: Mapping[str,StoryLocation], location_ids) -> list[str]:
    """Canonical cards under the top places of the scene (the roots of its places, through merges), by path."""
    merged={c.id:c.merged_into for c in cards.values()}
    chain=lambda id:_canonical_chain(cards,merged,id)
    roots={chain(id)[-1] for id in location_ids if chain(id)}
    found=[c for c in cards.values() if not c.merged_into and any(id in roots for id in chain(c.id))]
    return [c.id for c in sorted(found,key=lambda c:(c.path,c.id))]


def scene_subtree(cards: Mapping[str,StoryLocation], location_ids) -> set[str] | None:
    """The canonical cards an entry found in a scene with these places may stand on; None when the scene has no place to
    check it by."""
    return set(_subtree(cards,location_ids)) or None


def _numbered(cards: Mapping[str,StoryLocation], positions: Mapping[str,int], scene: Scene):
    """(places, refs, text) of the scene's subtree in the form the probe measured (probe3b): `l<N>: path` per place
    and `  e<N> [aspect key] text` for each entry current for the scene under it; e<N> runs through all places."""
    ids=_subtree(cards,scene.location_ids)
    entries=current_entries(cards,ids,positions,scene.position)
    places={};refs={};lines=[]
    for id in ids:
        label=f'l{len(places)+1}';places[label]=id;lines.append(f'{label}: {cards[id].path}')
        for entry in entries[id]:
            ref=f'e{len(refs)+1}';refs[ref]=entry.id;lines.append(f'  {ref} [{entry.aspect}] {entry.text}')
    return places,refs,'\n'.join(lines)


def _retracted(cards: Mapping[str,StoryLocation], scene_id: str, positions: Mapping[str,int]) -> dict[str,StoryLocation]:
    """The cards as a rerun for the scene sees them: without the traces of its earlier run."""
    return {card.id:card for card in retract_scene(list(cards.values()),scene_id,positions)}


def setting_material(view, scene: Scene) -> SettingMaterial:
    """What the model sees: the scene's prose head and its places' subtree with current entries, numbered on the cards
    without this scene's earlier run. The stage keeps `places` and `refs` for `apply_scene_setting`."""
    positions={s.id:s.position for s in view.peek_scenes(scene.story_id)}
    cards=_retracted(view_locations(view),scene.id,positions)
    places,refs,text=_numbered(cards,positions,scene)
    merged={c.id:c.merged_into for c in cards.values()}
    own=dict.fromkeys(canonical(merged,id) for id in scene.location_ids)
    return SettingMaterial(places,refs,text,view.read_text(scene.heads['prose']),[cards[id].path for id in own if id in cards])


def apply_scene_setting(repo, story_id: str, scene_id: str, items: Sequence[SettingItem], key: str,
                        places: Mapping[str,str], refs: Mapping[str,str]) -> dict:
    """One BEGIN IMMEDIATE transaction on fresh state. `key`, `places` and `refs` are those captured when the stage's
    context was built (`setting_key`, `setting_material`): a scene whose key moved since (new prose head or places), or
    that `setting_skip` now skips for another reason than `unchanged` (a flashback, a series bible), is stale — nothing is written and the result says `stale: True`. Otherwise the items are applied over the scene's
    earlier run (`rerun_setting`) with the captured maps, never a re-numbering: an item of a non-single aspect whose
    `same_as` names a captured entry gone since is dropped (a single-aspect item goes on without `same_as`, which the
    rule ignores for it), as is one whose place card is gone. The changed cards and
    `Scene.place_setting_key` are written; a scene whose open conflict went with an entry the rerun purged
    (`reopened_scene_ids`), or an active keyed scene in the merge group of this scene's withdrawn conflict that was not
    raised again (it may have repeated that conflict), gets `place_setting_key=None`, so its stage runs again. The story revision moves on by one only when a card changed; the scene's
    revision and heads stay, nothing is staled and no journal, prose or plan is written. `dependent_scene_ids` as in
    `change_locations`. A changed card over ENTRIES_PER_CARD (the rule never makes one) is refused with ValueError, so
    the stage fails its attempt, and nothing is written."""
    from ..domain import VersionRef
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story=repo._active_story(db,story_id)
        try:scene=repo._active_scene(db,scene_id)
        except KeyError as error:raise SceneGone(*error.args) from None
        if scene.story_id!=story_id:raise KeyError('Сцена належить іншому твору')
        # Stale also when the scene stopped taking the stage since the context (flashback, series bible, no places):
        # the same predicates as `setting_skip` (`unchanged` is not a reason here: the key is checked above it).
        if setting_key(scene)!=key or setting_skip(None,story,scene) not in (None,SKIP_UNCHANGED):
            return {'added':0,'repeats':0,'conflicts':0,'dropped':0,'over_cap':0,'dependent_scene_ids':[],'changed':False,
                    'stale':True}
        ref=repo._get(db,'versions',scene.heads['prose'],VersionRef)
        prose=repo.files.read(ref.relative_path,ref.sha256).decode('utf-8')
        scenes=[Scene.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM scenes WHERE story_id=?',(story_id,))]
        positions={s.id:s.position for s in scenes if not s.trashed_at}
        fresh=load_locations(db,story_id)
        present={entry.id for card in _retracted(fresh,scene_id,positions).values() for entry in card.entries}
        kept=[]
        for item in items:
            if item.same_as in refs and refs[item.same_as] not in present:
                if item.aspect not in SINGLE_ASPECTS:continue
                item=item.model_copy(update={'same_as':None})
            kept.append(item)
        cards,silent=drop_silent_conflicts(repo,db,scenes,list(fresh.values()),scene_id)
        outcome=rerun_setting(cards,scene_id,positions,prose,places,refs,kept,
                              lambda prefix:prefix+secrets.token_hex(12),watchers=_watchers(scenes))
        # A changed card over the cap is a defence behind the rule's cap: nothing is written, the transaction rolls back.
        changed,dependent=write_cards_in_transaction(
            repo,db,story_id,outcome.cards,
            refused=lambda card:f'Картка {card.id} перевищила б межу {ENTRIES_PER_CARD} відомостей')
        repo._save_scene(db,scene.model_copy(update={'place_setting_key':key}))
        _reopen(repo,db,scenes,[id for id in dict.fromkeys([*silent,*outcome.reopened_scene_ids]) if id!=scene_id])
    return {'added':outcome.added,'repeats':outcome.repeats,'conflicts':outcome.conflicts,
            'dropped':outcome.dropped+len(items)-len(kept),'over_cap':outcome.over_cap,
            'dependent_scene_ids':dependent,'changed':bool(changed),'stale':False}


def _watchers(scenes: Sequence[Scene]) -> dict[str,list[str]]:
    """Scene id -> place ids of the active scenes with a key, in book order: the scenes a withdrawn conflict may reopen."""
    return {s.id:list(s.location_ids) for s in sorted(scenes,key=lambda s:(s.position,s.id))
            if not s.trashed_at and s.place_setting_key is not None}


def drop_silent_conflicts(repo, db, scenes: Sequence[Scene], cards: Sequence[StoryLocation],
                          own: str | None = None) -> tuple[list[StoryLocation],list[str]]:
    """`live_conflicts` on the current texts, read on the caller's write transaction: a conflict no scene says any more
    must not silence a new one. The conflicts of the scene `own` stay: its rerun takes them off itself and knows them
    again by their text."""
    positions={s.id:s.position for s in scenes if not s.trashed_at}
    said=quote_check(positions,transaction_texts(repo,db,scenes))
    return live_conflicts(cards,positions,lambda id,quote:id==own or said(id,quote),watchers=_watchers(scenes))


def cards_for_acceptance(repo, db, story_id: str, cards: Sequence[StoryLocation]
                         ) -> tuple[list[StoryLocation],dict[str,set[str] | None]]:
    """The cards an accepted proposal is applied to: without the conflicts no scene says (`drop_silent_conflicts`); the
    scenes whose stage must run again for it lose their key here. Also `scene_subtree` of every scene by its places now. The caller writes the
    cards."""
    scenes=[Scene.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM scenes WHERE story_id=?',(story_id,))]
    cards,silent=drop_silent_conflicts(repo,db,scenes,cards)
    _reopen(repo,db,scenes,silent)
    by_id={card.id:card for card in cards}
    return cards,{s.id:scene_subtree(by_id,s.location_ids) for s in scenes}


def _reopen(repo, db, scenes: Sequence[Scene], scene_ids: Sequence[str]):
    """A scene whose open conflict went with a purged entry loses its key, so its stage runs again (gone scenes and
    those without a key are left as they are)."""
    by_id={s.id:s for s in scenes}
    for id in scene_ids:
        if id in by_id and by_id[id].place_setting_key is not None:
            repo._save_scene(db,by_id[id].model_copy(update={'place_setting_key':None}))


def leave_moved_places(repo, db, story_id: str, scene_ids: Sequence[str]) -> list[str]:
    """LOCATION-ENTRIES (stale setting, §2), on the caller's write transaction, after it saved the scenes with their new
    places: what the stage wrote from each scene goes from the cards outside the scene's subtree (`leave_places`). A
    scene something was taken from loses its key, also when its old places come back before a rerun; so do the scenes
    the rule names. Returns the scenes something was taken from. The caller moves the story revision."""
    if not scene_ids:return []
    scenes={s.id:s for s in (Scene.model_validate_json(r[0]) for r in db.execute(
        'SELECT payload FROM scenes WHERE story_id=?',(story_id,)))}
    positions={s.id:s.position for s in scenes.values() if not s.trashed_at}
    stored=load_locations(db,story_id);cards=dict(stored);left=[];reset=[]
    # Only a scene some card names can leave anything; the others cost no copy of the cards.
    named={s.scene_id for card in cards.values() for e in card.entries for s in e.sources}
    for card in cards.values():
        for c in card.conflicts:named|={c.scene_id,*(s.scene_id for s in c.also or ())}
    watchers=_watchers(list(scenes.values()))
    for scene_id in scene_ids:
        if scene_id not in named:continue
        after,reopened=leave_places(list(cards.values()),scene_id,positions,
                                    set(_subtree(cards,scenes[scene_id].location_ids)),watchers=watchers)
        if after==list(cards.values()):continue
        cards={card.id:card for card in after}
        left.append(scene_id);reset+=[scene_id,*reopened]
    for card in cards.values():
        if card!=stored[card.id]:store_card(db,card)
    _reopen(repo,db,list(scenes.values()),list(dict.fromkeys(reset)))
    return left


def clear_scene_setting(repo, story_id: str, scene_id: str) -> dict:
    """LOCATION-ENTRIES (design §4.2): a scene that had the stage applied (`place_setting_key`) and now skips it with
    `no_places`, `flashback` or `bible` loses its traces as at the start of a rerun (`retract_scene`: its stage sources
    and open stage conflicts — those accepted from the pass stay — entries left without sources with their conflicts). One BEGIN IMMEDIATE transaction on fresh state:
    the changed cards and `place_setting_key=None` are written, also for the other scenes whose open conflicts went with
    a purged entry and the active keyed scenes in the merge group of a withdrawn open stage conflict of this scene
    (`retract_reopened`), so their stage runs again; the story revision moves on by one only when a card
    changed; the scene's revision and heads stay. `dependent_scene_ids` as in `change_locations`."""
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._active_story(db,story_id)
        try:scene=repo._active_scene(db,scene_id)
        except KeyError as error:raise SceneGone(*error.args) from None
        if scene.story_id!=story_id:raise KeyError('Сцена належить іншому твору')
        scenes=[Scene.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM scenes WHERE story_id=?',(story_id,))]
        positions={s.id:s.position for s in scenes if not s.trashed_at}
        fresh=load_locations(db,story_id)
        changed,dependent=write_cards_in_transaction(repo,db,story_id,list(_retracted(fresh,scene_id,positions).values()))
        if scene.place_setting_key is not None:repo._save_scene(db,scene.model_copy(update={'place_setting_key':None}))
        _reopen(repo,db,scenes,retract_reopened(list(fresh.values()),scene_id,positions,watchers=_watchers(scenes)))
    return {'changed':bool(changed),'dependent_scene_ids':dependent}
