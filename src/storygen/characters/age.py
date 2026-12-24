"""Pure parsing of character age lines for the minors safeguard; no IO."""
import re
from math import ceil
from typing import Literal

AgeVerdict=Literal['adult','minor','unknown']

AGE_LINE=re.compile(r'(?im)^[ \t]*[\W_]*(вік|age)[*_ \t]*:[ \t]*([^\r\n]*)$')
ADULT_WORDS=frozenset({'дорослий','доросла','дорослі','доросле','adult'})
# Worst verdict first: minor > unknown > adult.
_SEVERITY={'minor':2,'unknown':1,'adult':0}


def worst(verdicts)->AgeVerdict:
    return max(verdicts,key=_SEVERITY.__getitem__)


def parse_age_value(value: str,years: int | None=0) -> AgeVerdict:
    """`years`: how many years before the age became true the scene is (RATING-002-S04); None — not known."""
    value=value.strip(' \t\r\n*_')  # markdown emphasis around the value
    numbers=[int(item) for item in re.findall(r'\d+',value)]
    if numbers and min(numbers)<18:return 'minor'
    if years is None:return 'unknown'
    if numbers:return 'adult' if min(numbers)-years>=18 else 'unknown'
    if years:return 'unknown'
    word=value.lower().rstrip('.').strip()
    return 'adult' if word in ADULT_WORDS else 'unknown'


def entry_age(text: str,years: int | None=0) -> AgeVerdict | None:
    text=text.replace('\r\n','\n').replace('\r','\n')  # MULTILINE $ only matches before \n
    verdicts=[parse_age_value(match.group(2),years) for match in AGE_LINE.finditer(text)]
    return worst(verdicts) if verdicts else None


def _years_before(entry,before,flashback: bool) -> int | None:
    """Years from the scene to the time the age of an inherited entry is true for, rounded up (a birthday may lie
    between); 0 for an own entry and the world bible, None when the calendar does not know."""
    layer=entry.inherited
    if layer is None or layer.world:return 0
    start,end=(before or {}).get(layer.story_id,(None,None))
    # An age revealed inside a book is certainly true only at the end of that book.
    days=start if layer.revealed is None else end
    if days is None:return None if layer.later or flashback else 0
    return ceil(days/365.25)


def scene_ages(cards,scenes,scene_id: str,before=None) -> dict[str,AgeVerdict]:
    """Age verdict per scene participant. `before` (`series_calendar.age_distances`): {book id: (days from the scene to
    its start, to its end)} for the ages copied from earlier books of the series; without it an age of a later book is
    'unknown'."""
    from ..memory.story_time import is_flashback
    flashback=any(scene.id==scene_id and is_flashback(scene) for scene in scenes)
    return _ages(cards,scenes,scene_id,lambda entry:_years_before(entry,before,flashback))


def recounted_ages(cards,scenes,scene_id: str,before=None) -> dict:
    """Participants 'unknown' only because their age was counted back: id → the layer of that age. Any other cause of
    the verdict excludes the participant."""
    from ..memory.story_time import is_flashback
    from .layers import effective_card
    active={scene.id:scene for scene in scenes if not scene.trashed_at};scene=active[scene_id]
    counted=scene_ages(cards,scenes,scene_id,before);written=_ages(cards,scenes,scene_id,lambda entry:0)
    by_id={card.id:card for card in cards};flashback=is_flashback(scene)
    return {id:next(entry.inherited for entry in effective_card(by_id[id],active,scene).entries
                    if entry.inherited and entry_age(entry.text,_years_before(entry,before,flashback))=='unknown')
            for id,verdict in counted.items() if verdict=='unknown' and written[id]=='adult'}


def aged_books(cards) -> list[str]:
    """The earlier books the cards have an age from."""
    return list(dict.fromkeys(entry.inherited.story_id for card in cards for entry in card.entries
                              if entry.inherited and not entry.inherited.world and entry_age(entry.text) is not None))


def _ages(cards,scenes,scene_id: str,years) -> dict[str,AgeVerdict]:
    """The verdicts with `years(entry)` taken from every age; availability rules mirror project_characters.

    An age entry with an invalid anchor (trashed, missing, other story) is never skipped:
    it raises that participant's verdict to at least 'unknown', because not every
    request path runs the projection that reports the anchor error.
    """
    active={scene.id:scene for scene in scenes if not scene.trashed_at}
    scene=active.get(scene_id)
    if scene is None:raise ValueError('Сцена проєкції недоступна')
    from .layers import effective_card
    by_id={card.id:effective_card(card,active,scene) for card in cards}
    result: dict[str,AgeVerdict]={}
    for character_id in scene.character_ids:
        card=by_id.get(character_id)
        verdict: AgeVerdict='unknown'
        if card is not None:
            anchored: dict[int,list[AgeVerdict]]={};plain: list[AgeVerdict]=[];invalid=False
            for entry in card.entries:
                age=entry_age(entry.text,years(entry))
                if age is None:continue
                if entry.availability=='from_scene':
                    anchor=active.get(entry.available_from_scene_id)
                    if anchor is None or anchor.story_id!=scene.story_id:invalid=True;continue
                    if anchor.position>scene.position:continue
                    anchored.setdefault(anchor.position,[]).append(age)
                else:plain.append(age)
            group=anchored[max(anchored)] if anchored else plain
            if group:verdict=worst(group)
            if invalid:verdict=worst([verdict,'unknown'])
        result[character_id]=verdict
    return result


def later_age_scenes(cards,scenes,scene_id: str) -> dict:
    """Participants whose only age lines sit in entries available from a later scene: id → earliest such scene.

    Explains an 'unknown' verdict of scene_ages; any age line visible at the scene, or one with an invalid anchor,
    excludes the participant, since the verdict then has another cause.
    """
    active={scene.id:scene for scene in scenes if not scene.trashed_at}
    from .layers import effective_card
    scene=active[scene_id];by_id={card.id:effective_card(card,active,scene) for card in cards};result={}
    for character_id in scene.character_ids:
        card=by_id.get(character_id);later=[]
        for entry in card.entries if card else ():
            if entry_age(entry.text) is None:continue
            anchor=active.get(entry.available_from_scene_id) if entry.availability=='from_scene' else None
            if anchor is None or anchor.story_id!=scene.story_id or anchor.position<=scene.position:later=None;break
            later.append(anchor)
        if later:result[character_id]=min(later,key=lambda item:item.position)
    return result
