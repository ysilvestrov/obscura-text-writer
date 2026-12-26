"""Location cards of a story (MEMORY-LOCATIONS): created from «Локація:» lines, merged and described by the author."""
import hashlib
import json
from typing import NamedTuple

from pydantic import Field

from ..domain import DomainModel, now
from ..location_entries import (ASPECTS, ENTRIES_PER_CARD, ENTRY_TEXT_LIMIT, GENERAL_TEXT_LIMIT, SINGLE_ASPECTS,
                               SOURCES_PER_ENTRY, Contradiction, LocationConflict, LocationEntry, anchor_position, available_from, counted_entries,
                               current_entries, holds_from, is_part, kept_rows, merge_disagreements, merge_group,
                               norm, standing)
from ..locations import DESCRIPTION_LIMIT, Place, canonical, duplicate_pairs, location_id, nested_pairs, normalize, parse_locations, prefixes


class Settled(DomainModel):
    """The author's decision on a merge disagreement of one aspect: the entry of the target that is the common text, a
    fingerprint of the other cards' texts the author saw, and the target's own entry before it (None: it had none)."""
    others: str
    entry_id: str
    text: str
    before: LocationEntry | None = None


class StoryLocation(DomainModel):
    id: str
    story_id: str
    path: str                      # the first spelling, for display
    key: str                       # the normalized full path: the identity
    parent_id: str | None = None
    merged_into: str | None = None
    description: str = Field(default='', max_length=DESCRIPTION_LIMIT)
    created_at: str
    # LOCATION-ENTRIES: stable setting of the place; empty lists stay out of the payload (older cards unchanged).
    entries: list[LocationEntry] = Field(default_factory=list,max_length=ENTRIES_PER_CARD,exclude_if=lambda value: not value)
    conflicts: list[LocationConflict] = Field(default_factory=list,exclude_if=lambda value: not value)
    contradictions: list[Contradiction] = Field(default_factory=list,exclude_if=lambda value: not value)
    settled: dict[str,Settled] = Field(default_factory=dict,exclude_if=lambda value: not value)   # aspect -> decision
    # What the author refused of the texts a search offered: (aspect, `norm(text)`). Read over the merge group.
    declined: list[tuple[str,str]] = Field(default_factory=list,exclude_if=lambda value: not value)


def place(card: StoryLocation) -> Place:
    return Place(card.id,card.parent_id,card.merged_into)


def load_locations(db, story_id: str) -> dict[str,StoryLocation]:
    return {c.id:c for c in (StoryLocation.model_validate_json(r[0]) for r in db.execute(
        'SELECT payload FROM story_locations WHERE story_id=? ORDER BY rowid',(story_id,)))}


def _write(db, card: StoryLocation):
    db.execute('INSERT INTO story_locations VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
               (card.id,card.story_id,card.model_dump_json()))


def ensure_locations(db, story_id: str, paths) -> list[str]:
    """Card ids of the given paths in order, creating missing cards and their prefixes (each prefix is a parent)."""
    known=load_locations(db,story_id);leaves=[];stamp=None
    for parts in paths:
        parent=None
        for prefix in prefixes(parts):
            key=normalize(prefix);id=location_id(story_id,key)
            if id not in known:
                stamp=stamp or now()
                known[id]=StoryLocation(id=id,story_id=story_id,path=' / '.join(prefix),key=key,parent_id=parent,created_at=stamp)
                _write(db,known[id])
            parent=id
        leaves.append(parent)
    return leaves


def _active_positions(db, story_id: str) -> dict[str,int]:
    from ..domain import Scene
    scenes=[Scene.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM scenes WHERE story_id=?',(story_id,))]
    return {s.id:s.position for s in scenes if not s.trashed_at}


def import_entries(db, story_id: str, markdown: str, name: str | None = None):
    """LOCATION-ENTRIES (import): the cards of the file's paths (`ensure_locations`) and its entries and conflicts on
    their canonical cards and its conflicts on the cards holding their entries (`merge_places`), on the caller's write
    transaction; `name` is the file they say they came from. Returns the `ImportMerge`."""
    from ..locations_import import merge_places, parse_locations, place_parts
    merge=merge_places(load_locations(db,story_id),story_id,markdown,name,_active_positions(db,story_id),now())
    ensure_locations(db,story_id,[parts for parts in (place_parts(p.path) for p in parse_locations(markdown)) if parts])
    cards=load_locations(db,story_id)
    for card_id in sorted(merge.entries.keys()|merge.conflicts.keys()):
        card=cards[card_id]
        _write(db,card.model_copy(update={'entries':[*card.entries,*merge.entries.get(card_id,[])],
                                          'conflicts':[*card.conflicts,*merge.conflicts.get(card_id,[])]}))
    return merge


def catalogue_cards(cards: dict[str,StoryLocation]) -> list[StoryLocation]:
    """Canonical (unmerged) cards in creation order: the location catalogue of CHARACTER-EXTRACT (R-51, spec 2, 3.1)."""
    return [card for card in cards.values() if not card.merged_into]


def cards_digest(cards: dict[str,StoryLocation]) -> str:
    """sha256 of every card's id, path and merge target: a new card, a merge or a split changes it."""
    import hashlib
    rows=[[card.id,card.path,card.merged_into] for card in cards.values()]
    return hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()


PLACE_TRASHED, PLACE_PROSE_CHANGED, PLACE_NOT_AUTHOR, PLACE_PLANNED, PLACE_NOTHING = (
    'trashed', 'prose_changed', 'not_author', 'planned', 'nothing')


def apply_places_in_transaction(repo, db, story_id: str, items) -> tuple[dict[str,str|None], list[str]]:
    """Places accepted from a CHARACTER-EXTRACT proposal (spec 2, 4.3) on the caller's write transaction. `items` are
    (scene id, prose version read by the run, paths in order). Returns ({scene id: skip code or None when written}, the
    location cards created). Scenes are read from the transaction, so a cast written just before keeps its revision. A
    path whose canonical card the scene already holds is dropped; the rest get their cards from `ensure_locations` (a
    merged card's path gives that card, which `canonical` leads to its target)."""
    from ..domain import Scene,VersionRef
    from ..scene_plan_template import plan_fields
    from .scene_cast import AUTHOR_PROSE
    from .scene_metadata import stale_scene_material
    before=set(load_locations(db,story_id));outcome={}
    for scene_id,version_id,paths in items:
        row=db.execute('SELECT payload FROM scenes WHERE id=? AND story_id=?',(scene_id,story_id)).fetchone()
        scene=Scene.model_validate_json(row[0]) if row is not None else None
        prose_id=scene.heads.get('prose') if scene is not None else None
        if scene is None or scene.trashed_at:outcome[scene_id]=PLACE_TRASHED;continue
        if not prose_id or prose_id!=version_id:outcome[scene_id]=PLACE_PROSE_CHANGED;continue
        if repo._get(db,'versions',prose_id,VersionRef).kind!=AUTHOR_PROSE:outcome[scene_id]=PLACE_NOT_AUTHOR;continue
        if plan_fields(scene.beats).get('location'):outcome[scene_id]=PLACE_PLANNED;continue  # the plan line always wins
        merged={card.id:card.merged_into for card in load_locations(db,story_id).values()}
        held={canonical(merged,id) for id in scene.location_ids};new=[]
        for path in paths:
            parts=tuple(part.strip() for part in path.split('/') if part.strip())
            card=canonical(merged,location_id(story_id,normalize(parts)))
            if card not in held:held.add(card);new.append(parts)
        if not new:outcome[scene_id]=PLACE_NOTHING;continue
        scene.location_ids=list(dict.fromkeys([*scene.location_ids,*ensure_locations(db,story_id,new)]))
        scene.location_source='model'
        stale_scene_material(repo,db,scene)
        scene.revision+=1
        repo._save_scene(db,scene)
        outcome[scene_id]=None
    if any(code is None for code in outcome.values()):repo._touch_story(db,story_id)
    return outcome,[id for id in load_locations(db,story_id) if id not in before]


def transaction_texts(repo, db, scenes):
    """texts(scene id) -> {'prose': …, 'plan': …} of the current heads of `scenes`, read on the caller's transaction; an
    empty text for a missing one."""
    from ..domain import VersionRef
    by_id={s.id:s for s in scenes}

    def texts(scene_id: str) -> dict[str,str]:
        result={}
        for kind in ('prose','plan'):
            version_id=by_id[scene_id].heads.get(kind)
            ref=repo._get(db,'versions',version_id,VersionRef) if version_id else None
            result[kind]=repo.files.read(ref.relative_path,ref.sha256).decode('utf-8') if ref is not None else ''
        return result
    return texts


def quote_check(positions, texts):
    """says(scene id, quote): the quote of a conflict is still in the scene's prose or plan. A scene that is not active
    or has no text cannot deny it. The texts of a scene are read once, when first asked."""
    known={}

    def says(scene_id: str, quote: str) -> bool:
        if scene_id not in positions:return True
        if scene_id not in known:known[scene_id]=[norm(text) for text in texts(scene_id).values() if text]
        return not known[scene_id] or any(norm(quote) in text for text in known[scene_id])
    return says


def quote_places(sources, positions, texts) -> list:
    """The scenes of a conflict with `kind` naming the text that holds the quote now. A conflict does not record where its
    quote was, so one found only in the plan would pass for prose; a quote found in neither keeps what it had."""
    result=[]
    for source in sources:
        held=texts(source.scene_id) if source.scene_id in positions else {}
        kinds=[kind for kind in ('prose','plan') if norm(source.quote) in norm(held.get(kind,''))]
        result.append(source if source.kind in kinds or not kinds else source.model_copy(update={'kind':kinds[0]}))
    return result


def entries_material_in_transaction(repo, db, story_id: str):
    """LOCATION-ENTRIES §5 (accepting entries and conflicts of a proposal), read on the caller's write transaction:
    (positions of the active scenes, the location cards, texts(scene id) -> {'prose': …, 'plan': …} of the scene's
    current heads, an empty text for a missing one)."""
    from ..domain import Scene
    scenes=[Scene.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM scenes WHERE story_id=?',(story_id,))]
    return ({s.id:s.position for s in scenes if not s.trashed_at},list(load_locations(db,story_id).values()),
            transaction_texts(repo,db,scenes))


def _over_cap(card: StoryLocation) -> str:
    return f'Картка «{card.path}»: понад {ENTRIES_PER_CARD} відомостей; пропозицію не прийнято'


def write_cards_in_transaction(repo, db, story_id: str, cards, refused=_over_cap) -> tuple[list[str], list[str]]:
    """LOCATION-ENTRIES: the cards that differ from the stored ones are written on the caller's write transaction (the
    stage `place_setting`, accepting entries and conflicts of a proposal). Returns (the changed card ids in the given
    order, `dependent_scene_ids` as in `change_locations`). The story revision moves on by one only when a card
    changed. A changed card over ENTRIES_PER_CARD is refused with ValueError(`refused(card)`) before anything is
    written (the caller's transaction rolls back)."""
    stored=load_locations(db,story_id)
    changed=[card for card in cards if card!=stored.get(card.id)]
    if not changed:return [],[]
    over=next((card for card in changed if len(card.entries)>ENTRIES_PER_CARD),None)
    if over is not None:
        raise ValueError(refused(over))
    before=_shown_by_scene(db,story_id)
    for card in changed:_write(db,card)
    after=_shown_by_scene(db,story_id)
    repo._touch_story(db,story_id)
    return [card.id for card in changed],[id for id in after if after[id]!=before.get(id)]


def cards_and_shown(db, story_id: str) -> tuple[dict[str,StoryLocation], dict]:
    """The stored cards and what every scene is shown of them, to compare with later (`changes_since`)."""
    return load_locations(db,story_id),_shown_by_scene(db,story_id)


def changes_since(db, story_id: str, before) -> tuple[list[str], list[str]]:
    """(changed card ids, `dependent_scene_ids` as in `change_locations`) of several writes of one transaction."""
    (cards,shown),(now,after)=before,cards_and_shown(db,story_id)
    return [id for id in now if now[id]!=cards.get(id)],[id for id in after if after[id]!=shown.get(id)]


def remove_scene_place(repo, db, story_id: str, id: str, scene_id: str):
    """MEMORY-LOCATIONS-S08: the author removes a place a model gave the scene (R-51, spec 2, amendment 2), on the
    transaction of `change_locations`, which moves the story revision. Every scene id whose card leads to the same
    canonical card goes; a scene left without places reads as `plan` again. A place from the plan line is changed in
    the plan."""
    from ..domain import Scene
    from .scene_metadata import stale_scene_material
    cards=load_locations(db,story_id)
    if id not in cards:raise ValueError('Невідома локація')
    row=db.execute('SELECT payload FROM scenes WHERE id=? AND story_id=?',(scene_id,story_id)).fetchone()
    scene=Scene.model_validate_json(row[0]) if row is not None else None
    if scene is None or scene.trashed_at:raise ValueError('Невідома сцена')
    if scene.location_source!='model':raise ValueError('Місце сцени з плану: змініть рядок «Локація:»')
    merged={card.id:card.merged_into for card in cards.values()};target=canonical(merged,id)
    kept=[item for item in scene.location_ids if canonical(merged,item)!=target]
    if len(kept)==len(scene.location_ids):raise ValueError('Сцена не має цього місця')
    scene.location_ids=kept
    if not kept:scene.location_source='plan'
    stale_scene_material(repo,db,scene)
    scene.revision+=1
    repo._save_scene(db,scene)
    from .location_setting import leave_moved_places
    leave_moved_places(repo,db,story_id,[scene_id])


def story_glues(db, story_id: str) -> list[str]:
    """Story.location_glues read on the caller's connection (a write transaction sees its own changes)."""
    row=db.execute('SELECT payload FROM stories WHERE id=?',(story_id,)).fetchone()
    return list(json.loads(row[0]).get('location_glues',[])) if row is not None else []


def plan_location_ids(db, story_id: str, text: str) -> list[str]:
    from ..scene_plan_template import plan_fields
    return ensure_locations(db,story_id,parse_locations(plan_fields(text).get('location',''),story_glues(db,story_id)))


def _card(db, story_id, id) -> StoryLocation:
    card=load_locations(db,story_id).get(id)
    if card is None:raise ValueError('Невідома локація')
    return card


def merge_location(db, story_id: str, id: str, into: str, nested: bool = False):
    """`nested`: the places inside both cards with one name go together with them (`nested_pairs`), in the same direction."""
    cards=load_locations(db,story_id)
    if id not in cards or into not in cards:raise ValueError('Невідома локація')
    merged={c.id:c.merged_into for c in cards.values()}
    if canonical(merged,into)==id or into==id:raise ValueError('Локацію не можна злити саму в себе')
    target=canonical(merged,into)   # the places inside a merged card hang under its target
    pairs=nested_pairs(cards,id,target,_dismissed(db,story_id)) if nested and not cards[id].merged_into else []
    for source,dest in [(id,into),*pairs]:
        _write(db,cards[source].model_copy(update={'merged_into':dest}))


def split_location(db, story_id: str, id: str):
    """Only this card leaves; a common text of the target goes with the last card that disagreed (`_unsettle`)."""
    cards=load_locations(db,story_id)
    if id not in cards:raise ValueError('Невідома локація')
    target=canonical({c.id:c.merged_into for c in cards.values()},id)
    _write(db,cards[id].model_copy(update={'merged_into':None}))
    if target!=id:_unsettle(db,story_id,target)


def _unsettle(db, story_id: str, id: str):
    """Takes back the common texts of the card whose aspect no other card of its group has any more: the entry it was
    before returns, or the one made for it goes. A text the author changed since stays, and so does one whose old entry
    another entry of the card now repeats."""
    cards=load_locations(db,story_id);card=cards[id]
    from .location_contradictions import drop_entries,forget_records,save
    held={e.aspect for gid in merge_group(cards,id)[1:] for e in cards[gid].entries}
    dropped=set();entries,settled=list(card.entries),dict(card.settled)
    for aspect,done in card.settled.items():
        if aspect in held:continue
        del settled[aspect]
        index=next((n for n,e in enumerate(entries) if e.id==done.entry_id),None)
        if index is None or entries[index].aspect!=aspect or norm(entries[index].text)!=norm(done.text):continue
        if done.before is None:
            dropped.add(done.entry_id);continue
        try:_entry_unique(card.model_copy(update={'entries':entries}),done.before.model_dump(),done.entry_id)
        except EntryRefused:continue
        forget_records(cards,entries[index],aspect,done.before.text)
        entries[index]=done.before
    card.entries,card.settled=[e for e in entries if any(e.id==left.id for left in card.entries)],settled
    drop_entries(cards,dropped)
    save(db,story_id,cards)


def backfill_entries(db):
    """Migration 008: a description becomes one `general` entry (timeless, the author's, its text stripped) and the
    description is emptied; a whitespace-only description is only emptied (no entry); a card without a description
    is not rewritten."""
    import hashlib
    for row in db.execute('SELECT payload FROM story_locations ORDER BY rowid').fetchall():
        card=StoryLocation.model_validate_json(row[0])
        if not card.description:continue
        text=card.description.strip()
        if not text:
            _write(db,card.model_copy(update={'description':''}));continue
        id='le_'+hashlib.sha256((card.id+':description').encode('utf-8')).hexdigest()[:24]
        entry=LocationEntry(id=id,aspect='general',text=text,availability='timeless',origin='author')
        _write(db,card.model_copy(update={'description':'','entries':[entry,*card.entries]}))


GLUE_LIMIT, GLUE_MIN, GLUE_MAX = 500, 3, 200


def _plan_scenes(db, story_id: str, active_only: bool = False):
    """Scenes whose places come from a non-empty «Локація:» line, in book order (trashed ones too unless active_only)."""
    from ..domain import Scene
    from ..scene_plan_template import plan_fields
    for row in db.execute('SELECT payload FROM scenes WHERE story_id=? ORDER BY position,id',(story_id,)).fetchall():
        scene=Scene.model_validate_json(row[0])
        if active_only and scene.trashed_at:continue
        value=plan_fields(scene.beats).get('location','')
        if value and scene.location_source=='plan':yield scene,value


def _recompute_plan_places(repo, db, story_id: str, old_glues, new_glues) -> list[tuple[list[str],list[str]]]:
    """MEMORY-LOCATIONS-S10: plan scenes whose line parses differently under the new glues than under the old ones get
    the new places; a changed scene stales its material and moves its revision, like a plan save. A scene the glue
    change does not touch keeps its stored places even when they hold an older parse (no reparse migration). Returns
    (ids before, ids after) of the changed scenes."""
    from .location_setting import leave_moved_places
    from .scene_metadata import stale_scene_material
    changed=[];moved=[]
    for scene,value in list(_plan_scenes(db,story_id)):
        paths=parse_locations(value,new_glues)
        if paths==parse_locations(value,old_glues):continue
        before=list(scene.location_ids);after=ensure_locations(db,story_id,paths)
        if after==before:continue
        scene.location_ids=after
        stale_scene_material(repo,db,scene)
        scene.revision+=1
        repo._save_scene(db,scene)
        changed.append((before,after));moved.append(scene.id)
    leave_moved_places(repo,db,story_id,moved)  # after every save: a scene of this loop may lose its key here
    return changed


def _with_ancestors(cards: dict[str,StoryLocation], ids) -> set[str]:
    out=set()
    for id in ids:
        while id and id in cards and id not in out:
            out.add(id);id=cards[id].parent_id
    return out


def _write_glues(repo, db, story_id: str, glues: list[str]):
    story=repo._active_story(db,story_id)
    repo._save_story(db,story.model_copy(update={'location_glues':glues}))


def glue_location(repo, db, story_id: str, phrase: str):
    """«Склеїти»: the phrase becomes a story glue, plan scenes are recomputed and the suggestions between the new cards
    and the cards the changed scenes held before (with their ancestors) are dismissed."""
    from ..locations import glue_key
    phrase=' '.join((phrase or '').split())
    glues=story_glues(db,story_id)
    if '/' in phrase:raise ValueError('Склеїти можна лише фразу без «/»')
    if not GLUE_MIN<=len(phrase)<=GLUE_MAX:raise ValueError(f'Фраза має бути від {GLUE_MIN} до {GLUE_MAX} знаків')
    if glue_key(phrase) in {glue_key(g) for g in glues}:raise ValueError('Цю назву вже склеєно')
    if len(parse_locations(phrase,glues))<2:raise ValueError('Фраза не охоплює жодного розрізу')
    if len(glues)>=GLUE_LIMIT:raise ValueError(f'Склеєних назв може бути не більше {GLUE_LIMIT}')
    known=set(load_locations(db,story_id))
    _write_glues(repo,db,story_id,[*glues,phrase])
    changed=_recompute_plan_places(repo,db,story_id,glues,[*glues,phrase])
    cards=load_locations(db,story_id);new=set(cards)-known
    old=set()
    for before,after in changed:old|=_with_ancestors(cards,before)-_with_ancestors(cards,after)
    for a in new:
        for b in old:
            if a!=b:dismiss_pair(db,story_id,a,b)


def unglue_location(repo, db, story_id: str, key: str):
    """«Розклеїти»: the glue goes and plan scenes are recomputed; cards and merges stay."""
    from ..locations import glue_key
    glues=story_glues(db,story_id);kept=[g for g in glues if glue_key(g)!=key]
    if len(kept)==len(glues):raise ValueError('Невідома склеєна назва')
    _write_glues(repo,db,story_id,kept)
    _recompute_plan_places(repo,db,story_id,glues,kept)


def glue_candidates(db, story_id: str) -> list[dict]:
    """Every cut between neighbouring paths in the «Локація:» lines of active plan scenes, one per phrase key, with the
    existing leaf cards on both sides of every occurrence and the scenes, in book order. A cut whose cards do not exist
    (a line stored under an older parse) offers nothing: the panel hangs the action on a card."""
    from ..locations import glue_cuts, glue_key
    glues=story_glues(db,story_id);found={};cards=set(load_locations(db,story_id))
    for scene,value in _plan_scenes(db,story_id,active_only=True):
        for phrase,left,right in glue_cuts(value,glues):
            ids=[id for id in (location_id(story_id,normalize(left)),location_id(story_id,normalize(right))) if id in cards]
            if not ids:continue
            item=found.setdefault(glue_key(phrase),{'phrase':phrase,'key':glue_key(phrase),'card_ids':[],'scene_ids':[]})
            for id in ids:
                if id not in item['card_ids']:item['card_ids'].append(id)
            if scene.id not in item['scene_ids']:item['scene_ids'].append(scene.id)
    return list(found.values())


def dismiss_pair(db, story_id: str, a: str, b: str):
    a,b=sorted((a,b))
    db.execute('INSERT OR IGNORE INTO location_dismissals VALUES(?,?,?)',(story_id,a,b))


def _dismissed(db, story_id: str) -> set[tuple[str,str]]:
    """The pairs the author called different places, each with its ids sorted."""
    return {(r[0],r[1]) for r in db.execute('SELECT a,b FROM location_dismissals WHERE story_id=? ORDER BY a,b',(story_id,))}


def suggestions(db, story_id: str) -> list[tuple[str,str]]:
    """The `duplicate_pairs` of the story the author did not dismiss."""
    dismissed=_dismissed(db,story_id)
    return [pair for pair in duplicate_pairs(load_locations(db,story_id)) if tuple(sorted(pair)) not in dismissed]


def view_locations(view) -> dict[str,StoryLocation]:
    """Cards of the view's story; every ContextView loads them with the rest of its snapshot."""
    return view.locations


def scene_neighbourhood(cards: dict[str,StoryLocation], location_ids, aliases=None) -> list[str]:
    """`aliases` (SERIES, `ContextView.location_aliases`): foreign place ids of inherited records, each merged into its
    place of this book."""
    from ..locations import neighbourhood
    places={id:Place(id,None,target) for id,target in (aliases or {}).items()}
    return neighbourhood({**places,**{id:place(c) for id,c in cards.items()}},location_ids)


def scene_cards(cards: dict[str,StoryLocation], location_ids) -> list[str]:
    """Card ids of the scene locations and their ancestors, ancestors first, merged cards as their target."""
    merged={c.id:c.merged_into for c in cards.values()};out=[]
    for id in location_ids:
        chain=[];id=canonical(merged,id)
        while id in cards and id not in chain:
            chain.append(id);parent=cards[id].parent_id
            id=canonical(merged,parent) if parent else None
        out+=[item for item in reversed(chain) if item not in out]
    return out


def entry_rows(cards: dict[str,StoryLocation], scenes, scene):
    """[(path, entries)] of scene_cards: the setting entries available to the scene (LOCATION-ENTRIES) under each place.
    `scenes` are the active scenes of the book: their positions place the anchors of entries."""
    from ..location_entries import current_entries
    ids=scene_cards(cards,scene.location_ids)
    entries=current_entries(cards,ids,{s.id:s.position for s in scenes},scene.position)
    return [(cards[id].path,entries[id]) for id in ids]


def scene_entry_rows(view, scene):
    return entry_rows(view_locations(view),view.peek_scenes(scene.story_id),scene)


def entries_value(rows) -> dict[str,list[list[str]]]:
    """The `scene/location_entries` selector value: path -> sorted [aspect, text] of the shown entries, those the
    prompt keeps under its 2000-character limit (`kept_rows`); a card whose entries were all cut is `path: []`."""
    return {path:sorted([entry.aspect,entry.text] for entry in entries) for path,entries in kept_rows(rows)}


def backfill(db):
    """Migration 007: location cards and Scene.location_ids of every scene, the trashed ones too; no revision moves."""
    for row in db.execute('SELECT id,story_id,payload FROM scenes').fetchall():
        data=json.loads(row['payload'])
        data['location_ids']=plan_location_ids(db,row['story_id'],data.get('beats',''))
        db.execute('UPDATE scenes SET payload=? WHERE id=?',(json.dumps(data,ensure_ascii=False),row['id']))


def _head_texts(view):
    """texts(scene id) -> {'prose': …, 'plan': …} of the scene's current heads on a context view."""
    def texts(scene_id):
        heads=view.peek_scene(scene_id).heads
        return {kind:view.read_text(heads[kind]) if heads.get(kind) else '' for kind in ('prose','plan')}
    return texts


def live_cards(view, cards, positions) -> list[StoryLocation]:
    """The cards with only the open conflicts some scene still says (LOCATION-ENTRIES, stale setting §3), read on a
    context view. Nothing is written: the next stage, acceptance or change of places takes a silent one off."""
    from ..location_setting import live_conflicts
    return live_conflicts(list(cards),positions,quote_check(positions,_head_texts(view)),watchers={})[0]


def locations_view(repo, story_id: str) -> dict:
    """MEMORY-LOCATIONS-S07: cards of a story with the active scenes that name each card (merged names count for the
    target; `source` says whether the scene's places come from its plan or a model) and the open suggestions; the story
    revision guards every change."""
    view=repo.context_view(story_id)
    story=view.get_story(story_id);cards=view_locations(view)
    merged={c.id:c.merged_into for c in cards.values()}
    scenes={id:[] for id in cards}
    for scene in sorted(view.list_scenes(story_id),key=lambda s:s.position):
        for id in dict.fromkeys(canonical(merged,id) for id in scene.location_ids):
            if id in scenes:scenes[id].append({'id':scene.id,'position':scene.position,'title':scene.title,
                                               'source':scene.location_source})
    nested={id:[] for id in cards}
    for id,own in scenes.items():
        for above in _canonical_chain(cards,merged,id)[1:]:
            held={scene['id'] for scene in scenes[above]}
            nested[above]+=[{'id':scene['id'],'position':scene['position'],'title':scene['title'],'path':cards[id].path}
                            for scene in own if scene['id'] not in held]
    from ..locations import glue_key
    positions={scene.id:scene.position for scene in view.peek_scenes(story_id)}
    titles={scene.id:scene.title for scene in view.peek_scenes(story_id)}
    from ..location_setting import conflict_sources
    from .location_setting import waiting_scene_ids  # lazy: location_setting imports this module
    from .location_sources import GivenReader
    waiting=waiting_scene_ids(view,story)
    conflicts={c.id:[x for x in c.conflicts if x.status=='open'] for c in live_cards(view,cards.values(),positions)}
    from .location_contradictions import entries_of,entry_state,records_view
    stands={};contradictions={}
    for id in (c.id for c in cards.values() if not c.merged_into):
        found,held=standing(cards,id,positions),entries_of(cards,id)
        for gid in merge_group(cards,id):
            contradictions[gid]=records_view(cards[gid],found,held,positions)
            stands[gid]={e.id:entry_state(e.id,e,found,positions) for e in cards[gid].entries}
    disagreements={c.id:[] if c.merged_into else _disagreement_view(cards,c.id,positions) for c in cards.values()}
    reached={id for id in cards if scenes[id] or nested[id]}   # a scene is there or in a place inside it
    with repo.db.connection() as db:
        candidates=glue_candidates(db,story_id);dismissed=sorted(_dismissed(db,story_id))
        # A described place no scene reaches, next to a look-alike the scenes use: its description goes nowhere.
        pairs=[(a,b,_lost(cards,reached,a,b)) for a,b in suggestions(db,story_id)]
        given=GivenReader(view,db,story,cards)
        sources={item.id:given.of(c.id,item) for c in cards.values() for item in (*c.entries,*conflicts[c.id])}
        deciding={canonical(merged,id) for id,open in conflicts.items() if open}|{
            canonical(merged,id) for id,found in contradictions.items() if any(x['decision']=='open' for x in found)}|{id for id,found in disagreements.items() if found}|{
            a if lost=='a' else b for a,b,lost in pairs if lost}
        outside={c.id for c in cards.values() if reached and not c.merged_into and c.id not in reached and c.id not in deciding
                 and given.in_books(c) and all(e.origin=='imported' and any(s['kind']=='book' for s in sources[e.id])
                                               for gid in merge_group(cards,c.id) for e in cards[gid].entries)}
    dates={scene.id:view.versions[scene.heads['prose']].created_at for scene in view.peek_scenes(story_id) if scene.heads.get('prose')}
    return {'story_revision':story.revision,'story_title':story.title,
            'prose_dates':dates,   # scene id -> when its present prose was written
            # LOCATION-ENTRIES (§4.1): the scenes the separate `place_setting` run would write now, as its plan lists them;
            # the ids are what MCP `next_steps` names to a chat that writes them task by task.
            'waiting_scenes':len(waiting),'waiting_scene_ids':waiting,
            'glues':[{'key':glue_key(phrase),'phrase':phrase} for phrase in story.location_glues],
            'glue_candidates':candidates,
            'dismissed':[list(pair) for pair in dismissed],
            'locations':[{'id':c.id,'path':c.path,'key':c.key,'parent_id':c.parent_id,'merged_into':c.merged_into,
                          'target_path':cards[canonical(merged,c.id)].path if c.merged_into else None,
                          'scenes':scenes[c.id],
                          # The scenes of the cards under this one that it does not hold itself, with their place.
                          'nested_scenes':sorted(nested[c.id],key=lambda scene:(scene['position'],scene['path'])),
                          'entries':_entry_view(c,positions,waiting,titles,sources,stands[c.id]),
                          'contradictions':contradictions[c.id],
                          # An inherited place no scene of the book reaches and nothing of this book describes.
                          'outside_plan':c.id in outside,
                          'conflicts':[{'id':x.id,'aspect':x.aspect,'entry_id':x.entry_id,'text':x.text,'quote':x.quote,
                                        'origin':x.origin,'scene_id':x.scene_id,'scene_title':titles.get(x.scene_id),
                                        'waiting_scene_ids':[id for id in waiting if id==x.scene_id],
                                        'given':sources[x.id],
                                        'sources':_source_view(quote_places(conflict_sources(x),positions,_head_texts(view)),positions,titles),
                                        'actions':conflict_actions(x,_conflict_entry(cards,c.id,x.entry_id),positions)}
                                       for x in conflicts[c.id]],
                          'disagreements':disagreements[c.id],
                          # Aspects whose merge disagreement the author settled: the writer gets the text of this card.
                          'settled':[aspect for aspect in ASPECTS if not c.merged_into and _is_settled(cards,c.id,aspect,positions)]}
                         for c in cards.values()],
            'suggestions':[{'a':a,'b':b,'a_path':cards[a].path,'b_path':cards[b].path,'lost':lost,
                            # The names of the places inside both that a merge with `nested` takes along.
                            'nested':[cards[id].path.rsplit(' / ',1)[-1] for id,_ in nested_pairs(cards,a,b,set(dismissed))]}
                           for a,b,lost in sorted(pairs,key=lambda pair:pair[2] is None)]}


def _lost(cards, reached: set[str], a: str, b: str) -> str | None:
    """Which card of the pair has entries (its own or of a card merged into it) that no scene reaches, while the scenes
    use the other one."""
    if (a in reached)==(b in reached):return None
    side,id=('b',b) if a in reached else ('a',a)
    return side if any(cards[gid].entries for gid in merge_group(cards,id)) else None


def _others(cards, id: str, aspect: str, positions: dict[str,int]) -> str:
    """A fingerprint of what the other cards of the group say on the aspect (`counted_entries`): a settled disagreement
    holds while it does."""
    counted=counted_entries(cards,id,standing(cards,id,positions))
    said=sorted([gid,norm(e.text)] for gid,entries in counted.items() if gid!=id for e in entries if e.aspect==aspect)
    return hashlib.sha256(json.dumps(said,ensure_ascii=False).encode('utf-8')).hexdigest()


def _is_settled(cards, id: str, aspect: str, positions: dict[str,int]) -> bool:
    """The author's common text is still there, in force from an active scene, and the other cards say what they did."""
    done=cards[id].settled.get(aspect)
    if done is None or done.others!=_others(cards,id,aspect,positions):return False
    stands=standing(cards,id,positions)
    return any(e.id==done.entry_id and e.aspect==aspect and e.id not in stands.gone and holds_from(e,stands,positions) is not None
               for e in cards[id].entries)


class _Common(NamedTuple):
    own: LocationEntry | None      # the target's own entry in force at the last scene: the one the text goes to
    used: list[LocationEntry]      # the entries the text was made of
    availability: str
    scene_id: str | None


def _common_text(cards, id: str, aspect: str, text: str, positions: dict[str,int]) -> _Common:
    """What the common `text` of a merge disagreement rests on and where it starts. It is made of the variant it repeats,
    else of those that are its parts, else of all, and starts at the earliest of them. An own entry of the card between
    that start and the present one (the floor before a renovation) keeps the start where it is."""
    stands=standing(cards,id,positions);counted=counted_entries(cards,id,stands);at=lambda e:holds_from(e,stands,positions)
    owned=[e for e in counted[id] if e.aspect==aspect and at(e) is not None]
    own=max(owned,key=lambda e:(at(e),e.id),default=None)
    every=[*owned,*(e for gid in merge_group(cards,id)[1:] for e in _in_order(counted[gid],positions) if e.aspect==aspect)]
    used=[e for e in every if norm(e.text)==norm(text)] or [e for e in every if is_part(e.text,text)] or every
    if own is not None and norm(own.text)==norm(text):return _Common(own,used,*available_from(own,stands,positions))
    start=min((e for e in used if at(e) is not None),key=at,default=own)
    if own is not None and any(e is not own and at(start)<=at(e)<=at(own) for e in owned):start=own
    if start is None:return _Common(own,used,'timeless',None)   # every variant starts at a scene in the trash
    return _Common(own,used,*available_from(start,stands,positions))


def _disagreement_view(cards, id: str, positions: dict[str,int]) -> list[dict]:
    """Each merge disagreement of an unmerged card the author has not settled: the texts of the group (the card's own
    first, a repeat once, an own entry anchored in the trash left out, as `merge_disagreements` reads them) and the entry
    the last active scene gets. `start_scene_id` is where a text would start as the common one (None: the beginning),
    `both_start_scene_id` — where the texts joined would."""
    found=merge_disagreements(cards,id,positions)
    if not found:return []
    last=current_entries(cards,[id],positions,max(positions.values(),default=-1))[id]
    stands=standing(cards,id,positions);counted=counted_entries(cards,id,stands)
    group=set(merge_group(cards,id))-{id}   # shown in the order the cards appeared, not by id
    result=[]
    for aspect in (a for a in ASPECTS if a in found and not _is_settled(cards,id,a,positions)):
        options={}
        for gid in [id,*(g for g in cards if g in group)]:
            for entry in _in_order(counted[gid],positions):
                if entry.aspect==aspect and (gid!=id or holds_from(entry,stands,positions) is not None):
                    options.setdefault(norm(entry.text),{'entry_id':entry.id,'card_id':gid,'text':entry.text,
                                       'start_scene_id':_common_text(cards,id,aspect,entry.text,positions).scene_id})
        both='; '.join(option['text'] for option in options.values())
        result.append({'aspect':aspect,'current_entry_id':next((e.id for e in last if e.aspect==aspect),None),
                       'options':list(options.values()),
                       'both_start_scene_id':_common_text(cards,id,aspect,both,positions).scene_id})
    return result


def settle_disagreement(db, story_id: str, card_id: str, aspect: str, text: str):
    """The author gives the cards of a merge group one text of a single-valued aspect. It becomes the target's own entry,
    the one the scenes read while the cards differ; the entries of the other cards stay, so a split brings them back.
    `settled` keeps what the author decided on (`_is_settled`) and the entry the target had before the first decision."""
    import secrets
    from .location_contradictions import forget_records,free_starts,save
    cards=load_locations(db,story_id)
    if card_id not in cards:raise EntryRefused('Невідома локація',404)
    positions=_active_positions(db,story_id)
    card=cards[card_id]
    if card.merged_into or aspect not in merge_disagreements(cards,card_id,positions) or _is_settled(cards,card_id,aspect,positions):
        raise EntryRefused("Розбіжність уже розв'язано або видалено",404)
    text=entry_text(aspect,text);common=_common_text(cards,card_id,aspect,text,positions);own=common.own
    entries,conflicts=list(card.entries),card.conflicts
    if own is not None and norm(own.text)==norm(text):entry=own
    else:
        fields={'aspect':aspect,'text':text,'availability':common.availability,'available_from_scene_id':common.scene_id}
        own_id=own.id if own is not None else None
        _entry_unique(card,fields,own_id,free_starts(cards,card_id,positions,own_id))
        if own is None and len(entries)>=ENTRIES_PER_CARD:raise EntryRefused(f'У картці вже {ENTRIES_PER_CARD} відомостей')
        said={}   # one source per scene, as `both` of a conflict keeps them
        for source in (s for e in common.used for s in e.sources):said.setdefault(source.scene_id,source)
        first,*others=_all_given(*common.used) or [None]
        entry=LocationEntry(id=own.id if own is not None else 'le_'+secrets.token_hex(12),origin='author',
                            sources=list(said.values())[:SOURCES_PER_ENTRY],given=first,given_also=others[:SOURCES_PER_ENTRY],**fields)
        entries=[entry if e.id==entry.id else e for e in entries] if own is not None else [*entries,entry]
        conflicts=[c for c in conflicts if c.entry_id!=entry.id or norm(c.text)!=norm(text)]   # as in `edit_entry`
    known=card.settled.get(aspect)
    before=known.before if known is not None and known.entry_id==entry.id else own
    if own is not None:forget_records(cards,own,aspect,text)
    left={e.id for c in cards.values() for e in c.entries}   # a hidden text goes with the open record of the old one
    card.entries,card.conflicts=[e for e in entries if e.id in left or e.id==entry.id],conflicts
    card.settled={**card.settled,aspect:Settled(others=_others(cards,card_id,aspect,positions),entry_id=entry.id,text=entry.text,
                                                before=before)}
    save(db,story_id,cards)


def _all_given(*items) -> list:
    """The books and files of the texts, each once, in order."""
    return list({(g.kind,g.story_id,g.name):g for item in items for g in (item.given,*getattr(item,'given_also',())) if g}.values())


def _canonical_chain(cards, merged, id: str) -> list[str]:
    """The canonical card of `id` and those above it, the nearest first."""
    seen=[];id=canonical(merged,id)
    while id in cards and id not in seen:
        seen.append(id);parent=cards[id].parent_id
        id=canonical(merged,parent) if parent else None
    return seen


def _rereadable(entry: LocationEntry, waiting) -> list[str]:
    """The waiting scenes whose stage gave the entry: only those a rerun can change it from."""
    if entry.origin not in ('model','memory'):return []
    given={s.scene_id for s in entry.sources if s.by=='memory'}
    return [id for id in waiting if id in given]


def _in_order(entries, positions: dict[str,int]) -> list[LocationEntry]:
    """Entries in ASPECTS order, then by anchor (timeless first, an anchor in the trash or gone last), then by id."""
    def key(entry):
        anchor=anchor_position(entry,positions)
        return (ASPECTS.index(entry.aspect),anchor is None,anchor or 0,entry.id)
    return sorted(entries,key=key)


def _entry_view(card: StoryLocation, positions: dict[str,int], waiting, titles: dict[str,str], given: dict, states: dict) -> list[dict]:
    """The card's own entries `_in_order`; `anchor_trashed` marks a from_scene entry whose anchor is not an active scene
    of the story, `sources` are the active scenes that say it in book order, `given` the book or the file it came from, `state`
    what the author's decisions change for it (`entry_state`). A joined text undone since is not shown."""
    return [{'id':e.id,'aspect':e.aspect,'text':e.text,'availability':e.availability,
             'available_from_scene_id':e.available_from_scene_id,'origin':e.origin,
             'waiting_scene_ids':_rereadable(e,waiting),
             'anchor_trashed':anchor_position(e,positions) is None,'given':given[e.id],
             'sources':_source_view(e.sources,positions,titles),'state':states[e.id]}
            for e in _in_order(card.entries,positions) if (states[e.id] or {}).get('gone')!='undone']


def _source_view(sources, positions: dict[str,int], titles: dict[str,str]) -> list[dict]:
    """The active scenes that say a text, in book order, each with its quote and `kind` (prose or plan)."""
    return [{'scene_id':s.scene_id,'scene_title':titles[s.scene_id],'position':positions[s.scene_id],'quote':s.quote,'kind':s.kind}
            for s in sorted((s for s in sources if s.scene_id in positions),key=lambda s:positions[s.scene_id])]


class EntryRefused(ValueError):
    """A refused entry change (LOCATION-ENTRIES): the route answers `status` with the text as it is in the catalog."""
    def __init__(self, text: str, status: int = 400):
        super().__init__(text);self.status=status


def entry_text(aspect: str, text: str | None) -> str:
    text=(text or '').strip()
    if not text:raise EntryRefused('Порожня відомість')
    if len(text.splitlines())>1:raise EntryRefused('Відомість — один рядок')
    if aspect not in ASPECTS:raise EntryRefused('Невідомий аспект')
    if len(text)>(GENERAL_TEXT_LIMIT if aspect=='general' else ENTRY_TEXT_LIMIT):raise EntryRefused('Відомість задовга')
    return text


def _entry_fields(db, story_id: str, aspect: str, text: str, availability: str, scene_id: str | None) -> dict:
    """Checked fields of an entry the author writes; raises EntryRefused before anything is written."""
    text=entry_text(aspect,text)
    if availability=='timeless':
        scene_id=None   # a timeless entry has no anchor; a sent one is dropped
    else:
        from ..domain import Scene
        row=db.execute('SELECT payload FROM scenes WHERE id=? AND story_id=?',(scene_id or '',story_id)).fetchone()
        if row is None or Scene.model_validate_json(row[0]).trashed_at:raise EntryRefused('Сцена недоступна')
    return {'aspect':aspect,'text':text,'availability':availability,'available_from_scene_id':scene_id}


def _entry_card(db, story_id: str, card_id: str) -> StoryLocation:
    cards=load_locations(db,story_id)
    if card_id not in cards:raise EntryRefused('Невідома локація',404)
    return cards[card_id]


def _entry_unique(card: StoryLocation, fields: dict, entry_id: str | None = None, free: set[str] = frozenset()):
    """Refuses an entry that repeats another of the card (same aspect, `norm(text)` and start) and a single-valued
    aspect the card already has from the same start: one of the two would win only by its id. The entries `free`
    (`free_starts`) do not count."""
    same=[e for e in card.entries if e.id!=entry_id and e.id not in free and e.aspect==fields['aspect']
          and e.available_from_scene_id==fields['available_from_scene_id']]
    if any(norm(e.text)==norm(fields['text']) for e in same):raise EntryRefused('Така відомість уже є')
    if same and fields['aspect'] in SINGLE_ASPECTS:
        raise EntryRefused('Для цього аспекту вже є відомість із тим самим початком; змініть її')


def add_entry(db, story_id: str, card_id: str, aspect: str, text: str, availability: str, scene_id: str | None) -> str:
    """LOCATION-ENTRIES: a new author entry without sources on an unmerged card; returns its id."""
    import secrets
    card=_entry_card(db,story_id,card_id)
    if card.merged_into:raise EntryRefused('Картку злито')
    from .location_contradictions import free_starts
    fields=_entry_fields(db,story_id,aspect,text,availability,scene_id)
    _entry_unique(card,fields,None,free_starts(load_locations(db,story_id),card_id,_active_positions(db,story_id)))
    if len(card.entries)>=ENTRIES_PER_CARD:raise EntryRefused(f'У картці вже {ENTRIES_PER_CARD} відомостей')
    entry=LocationEntry(id='le_'+secrets.token_hex(12),origin='author',**fields)
    _write(db,card.model_copy(update={'entries':[*card.entries,entry]}))
    cards=load_locations(db,story_id);pair=(entry.aspect,norm(entry.text))   # the author wants it after all
    for held in (cards[id] for id in merge_group(cards,card_id)):
        if pair in held.declined:_write(db,held.model_copy(update={'declined':[p for p in held.declined if p!=pair]}))
    return entry.id


def _entry_index(card: StoryLocation, entry_id: str) -> int:
    for index,entry in enumerate(card.entries):
        if entry.id==entry_id:return index
    raise EntryRefused('Відомість не знайдено',404)


def edit_entry(db, story_id: str, card_id: str, entry_id: str, aspect: str, text: str, availability: str,
               scene_id: str | None):
    """The author's edit keeps the entry's id, sources and `given` and makes it the author's; it drops the entry's conflicts on
    another aspect or with the new text, and its contradictions as `forget_records` says."""
    from .location_contradictions import forget_records,free_starts,save
    card=_entry_card(db,story_id,card_id);index=_entry_index(card,entry_id)
    old=card.entries[index]
    fields=_entry_fields(db,story_id,aspect,text,availability,scene_id);cards=load_locations(db,story_id)
    _entry_unique(card,fields,entry_id,free_starts(cards,card_id,_active_positions(db,story_id),entry_id))
    forget_records(cards,old,aspect,fields['text']);card=cards[card_id];index=_entry_index(card,entry_id)
    entries=list(card.entries);entries[index]=LocationEntry(id=old.id,origin='author',sources=old.sources,given=old.given,given_also=old.given_also,**fields)
    # A conflict of the entry on another aspect no longer applies to it, and one with the new text is settled by the
    # author's edit: both are dropped, open or kept. Conflicts on other entries stay.
    conflicts=[c for c in card.conflicts if c.entry_id!=entry_id
               or (c.aspect==fields['aspect'] and norm(c.text)!=norm(fields['text']))]
    card.entries,card.conflicts=entries,conflicts
    save(db,story_id,cards)


def delete_entry(db, story_id: str, card_id: str, entry_id: str):
    """Removes the entry, every conflict on it, open or kept (spec 4.2: a conflict whose entry is gone is dropped), and its
    contradictions (`remove_entry`: one not chosen goes without a change in what the scenes get)."""
    from .location_contradictions import remove_entry,save
    _entry_index(_entry_card(db,story_id,card_id),entry_id)
    cards=load_locations(db,story_id)
    remove_entry(cards,_active_positions(db,story_id),card_id,entry_id)
    save(db,story_id,cards)


def resolve_raised(repo, db, story_id: str, card_id: str, conflict_id: str, action: str, text: str | None) -> str | None:
    """One of several decisions of an accepted proposal, on its transaction: `resolve_conflict` of a conflict just raised.
    Returns None when it is settled (also by an earlier decision), else the reason of the refusal, and then nothing of
    this decision is written."""
    if not any(c.id==conflict_id and c.status=='open' for c in load_locations(db,story_id)[card_id].conflicts):return None
    db.execute('SAVEPOINT resolve_raised')
    try:
        resolve_conflict(repo,db,story_id,card_id,conflict_id,action,text)
        return None
    except EntryRefused as refused:
        db.execute('ROLLBACK TO resolve_raised')
        return str(refused)
    finally:db.execute('RELEASE resolve_raised')


def _conflict_owner(cards: dict[str,StoryLocation], card_id: str, entry_id: str) -> StoryLocation | None:
    """The card holding a conflict's entry: the conflict's own card, then the cards of its merge group."""
    merged={c.id:c.merged_into for c in cards.values()}
    return next((cards[id] for id in dict.fromkeys([card_id,*merge_group(cards,canonical(merged,card_id))])
                 if any(e.id==entry_id for e in cards[id].entries)),None)


def _conflict_entry(cards: dict[str,StoryLocation], card_id: str, entry_id: str) -> LocationEntry | None:
    owner=_conflict_owner(cards,card_id,entry_id)
    return None if owner is None else owner.entries[_entry_index(owner,entry_id)]


def _from_scene_refusal(conflict: LocationConflict, entry: LocationEntry, positions: dict[str,int]) -> str | None:
    """Why «Змінилось зі сцени» is refused for the conflict (design §6), or None: a conflict from a file (the import
    writes it with `origin='imported'` and no scene; either one refuses) has no scene,
    its scene is in the trash or gone (not among the active `positions`), or it is the anchor scene of the existing entry."""
    if conflict.origin=='imported' or conflict.scene_id is None:return 'Для розбіжності з файлу немає сцени'
    if conflict.scene_id not in positions:return 'Сцени розбіжності немає'
    if positions[conflict.scene_id]==anchor_position(entry,positions):return 'Сцена розбіжності не пізніша за наявну відомість'
    return None


def conflict_actions(conflict: LocationConflict, entry: LocationEntry | None, positions: dict[str,int]) -> list[str]:
    """The actions `resolve_conflict` takes for an open conflict (design §6, PR 3: the page shows only these): `keep`
    always; `replace`, `both` and `from_scene` need the existing entry; `from_scene` also needs no `_from_scene_refusal`. A
    refusal that depends on the rest of the card (a repeat, a full card) is still given when the author acts."""
    if entry is None:return ['keep']
    return ['keep','replace','both']+([] if _from_scene_refusal(conflict,entry,positions) else ['from_scene'])


def resolve_conflict(repo, db, story_id: str, card_id: str, conflict_id: str, action: str,
                     text: str | None = None):
    """LOCATION-ENTRIES: the author settles an open conflict of the card (design «Суперечності», §4). Its text becomes an
    entry of its own next to the existing one and the action a decision on the two (`convert_conflict`), so the author can
    change it later: `keep` chooses the existing one, `replace` the new one, `both` joins them into `text`, `from_scene`
    dates the change by the later of the two. The entry is looked for on the card and then in its merge group.
    `keep` only closes the conflict (stored as kept) when its entry is gone or the card has no room for one more.
    The conflict is taken as the page shows it: with the scenes that still say it, and gone when none does."""
    from ..location_setting import conflict_sources, live_conflicts
    from .location_contradictions import convert_conflict, save
    cards=load_locations(db,story_id)
    if card_id not in cards:raise EntryRefused('Невідома локація',404)
    card=cards[card_id]
    positions,_,texts=entries_material_in_transaction(repo,db,story_id)
    [shown],_=live_conflicts([card],positions,quote_check(positions,texts),watchers={})
    conflict=next((c for c in shown.conflicts if c.id==conflict_id and c.status=='open'),None)
    if conflict is None:raise EntryRefused("Розбіжність уже розв'язано або видалено",404)
    owner=_conflict_owner(cards,card_id,conflict.entry_id)
    if action=='keep' and (owner is None or len(owner.entries)>=ENTRIES_PER_CARD):
        card.conflicts=[conflict.model_copy(update={'status':'kept'}) if c.id==conflict_id else c for c in card.conflicts]
        save(db,story_id,cards);return
    if owner is None:raise EntryRefused('Відомість не знайдено',404)
    holder=owner
    if action=='from_scene':
        refusal=_from_scene_refusal(conflict,owner.entries[_entry_index(owner,conflict.entry_id)],positions)
        if refusal:raise EntryRefused(refusal)
        # The entry goes where `current_entries` reads the aspect: the canonical card when it has its own entry of the aspect
        # (split group; an anchor in the trash does not count), else the card holding the existing entry.
        canon=cards[canonical({c.id:c.merged_into for c in cards.values()},card_id)]
        if any(e.aspect==conflict.aspect and anchor_position(e,positions) is not None for e in canon.entries):holder=canon
        if any(e.aspect==conflict.aspect and e.available_from_scene_id==conflict.scene_id and norm(e.text)==norm(conflict.text)
               for gid in merge_group(cards,canon.id) for e in cards[gid].entries):raise EntryRefused('Така відомість уже є')
    convert_conflict(cards,card_id,conflict,quote_places(conflict_sources(conflict),positions,texts),action,text,positions,
                     owner.id,holder.id)
    save(db,story_id,cards)


def change_locations(repo, story_id: str, expected_revision: int, action) -> dict:
    """Applies action(db) to the cards of a story under CAS on its revision, which moves on by one."""
    from ..domain import RevisionConflict
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story=repo._active_story(db,story_id)
        if story.revision!=expected_revision:
            raise RevisionConflict('Твір уже змінено. Оновіть локації; зміну не збережено.')
        before=_shown_by_scene(db,story_id)
        action(db)
        after=_shown_by_scene(db,story_id)
        story=repo._active_story(db,story_id)  # re-read: an action may write the story (glues)
        repo._save_story(db,story.model_copy(update={'revision':expected_revision+1}))
    # VALID-LINKS rule (г): the panel asks the author whether to uncheck these scenes; the change alone moves no link.
    return {**locations_view(repo,story_id),'dependent_scene_ids':[id for id in after if after[id]!=before.get(id)]}


def _shown_by_scene(db, story_id: str) -> dict[str,tuple]:
    """{scene id: («ЛОКАЦІЇ СЦЕНИ» entries per place, location neighbourhood)} of the active scenes in book order: a scene depends on
    a location change when what its context shows changes (its own card, a merge target or an ancestor's description)
    or the neighbourhood that selects nearby memory changes (a card merged into one of its places). Only scenes with a
    brief: without one Z1 and Z2 are missing and the invalidation would write nothing."""
    from ..domain import Scene
    cards=load_locations(db,story_id)
    scenes=[Scene.model_validate_json(r[0]) for r in db.execute(
        'SELECT payload FROM scenes WHERE story_id=? ORDER BY position,id',(story_id,))]
    active=[scene for scene in scenes if not scene.trashed_at]
    return {scene.id:(entries_value(entry_rows(cards,active,scene)),sorted(scene_neighbourhood(cards,scene.location_ids)))
            for scene in active if scene.heads.get('brief')}
