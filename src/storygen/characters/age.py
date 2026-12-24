"""Pure parsing of character age lines for the minors safeguard; no IO."""
import re
from typing import Literal

AgeVerdict=Literal['adult','minor','unknown']

AGE_LINE=re.compile(r'(?im)^[ \t]*[\W_]*(вік|age)[*_ \t]*:[ \t]*([^\r\n]*)$')
ADULT_WORDS=frozenset({'дорослий','доросла','дорослі','доросле','adult'})
# Worst verdict first: minor > unknown > adult.
_SEVERITY={'minor':2,'unknown':1,'adult':0}


def worst(verdicts)->AgeVerdict:
    return max(verdicts,key=_SEVERITY.__getitem__)


def parse_age_value(value: str) -> AgeVerdict:
    value=value.strip(' \t\r\n*_')  # markdown emphasis around the value
    numbers=[int(item) for item in re.findall(r'\d+',value)]
    if numbers:return 'adult' if min(numbers)>=18 else 'minor'
    word=value.lower().rstrip('.').strip()
    return 'adult' if word in ADULT_WORDS else 'unknown'


def entry_age(text: str) -> AgeVerdict | None:
    text=text.replace('\r\n','\n').replace('\r','\n')  # MULTILINE $ only matches before \n
    verdicts=[parse_age_value(match.group(2)) for match in AGE_LINE.finditer(text)]
    return worst(verdicts) if verdicts else None


def scene_ages(cards,scenes,scene_id: str) -> dict[str,AgeVerdict]:
    """Age verdict per scene participant; availability rules mirror project_characters.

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
                age=entry_age(entry.text)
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
