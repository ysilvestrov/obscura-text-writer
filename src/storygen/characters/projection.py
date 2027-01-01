"""Scene scoped character directions, never a source of proven memory facts."""
from dataclasses import dataclass

EMPTY_CAST_WARNING='Склад сцени порожній; описи персонажів не передаються. Додайте учасників у план або параметри сцени.'


@dataclass(frozen=True)
class CharacterProjection:
    text: str
    warnings: list[str]
    included_entry_ids: list[str]
    excluded_count: int


def entry_available(entry,active_scenes,scene):
    if entry.availability!='from_scene':return True
    anchor=active_scenes.get(entry.available_from_scene_id)
    if anchor is None or anchor.story_id!=scene.story_id:
        raise ValueError('Сцена доступності відомості персонажа недоступна або належить іншому твору')
    return anchor.position<=scene.position


def layer_heading(layer,language,calendar=None):
    """SERIES-S20: what an inherited entry is and how old it is; the time only from the calendar of the series."""
    from ..generation.context_labels import label
    if layer.world:return label('character_layer_world',language)
    if layer.number is None:return label('character_layer_unknown',language)
    if layer.revealed is not None:return label('character_layer_revealed',language,number=layer.number)
    if layer.later:return label('character_layer_later',language,number=layer.number)
    from ..memory.series_calendar import elapsed_text
    days=calendar.book_elapsed(layer.story_id) if calendar else None
    return label('character_layer_start',language,number=layer.number,elapsed='' if days is None else f' ({elapsed_text(days,language)})')


def project_characters(cards,scenes,scene_id,language='uk',calendar=None):
    from ..generation.context_labels import label
    from .layers import effective_card
    active={scene.id:scene for scene in scenes if not scene.trashed_at}
    scene=active.get(scene_id)
    if scene is None:raise ValueError('Сцена проєкції недоступна')
    warnings=[EMPTY_CAST_WARNING] if cards and not scene.character_ids else [];included=[];excluded=0;sections=[]
    labels={key:label('character_'+key,language) for key in ('timeless','book_start')}
    for card in cards:
        if card.id not in scene.character_ids:continue
        groups={key:[] for key in labels};layers={};anchored={}
        for entry in effective_card(card,active,scene).entries:
            if not entry_available(entry,active,scene):
                excluded+=1;continue
            included.append(entry.id)
            if entry.inherited:layers.setdefault(layer_heading(entry.inherited,language,calendar),[]).append('— '+entry.text);continue
            if entry.availability=='from_scene':anchored.setdefault(active[entry.available_from_scene_id].position,[]).append('— '+entry.text);continue
            groups[entry.availability].append('— '+entry.text)
        # From the oldest to the newest: each heading outweighs the ones above it.
        parts=[*layers.items(),*((labels[key],lines) for key,lines in groups.items() if lines),
               *((label('character_from_scene',language,number=position+1),anchored[position]) for position in sorted(anchored))]
        body='\n\n'.join(heading+'\n'+'\n'.join(lines) for heading,lines in parts)
        if body:
            # CHARACTER-NAMES: the name current in this scene and the earlier names available here.
            from .names import scene_name
            current,earlier=scene_name(card,active,scene)
            also=label('character_also',language,names=', '.join(earlier)) if earlier else ''
            sections.append(label('character',language)+current+also+'\n'+body)
    missing=set(scene.character_ids)-{card.id for card in cards}
    if missing:warnings.append('Для частини персонажів сцени немає карток; перевірте список персонажів.')
    return CharacterProjection('\n\n'.join(sections),warnings,included,excluded)
