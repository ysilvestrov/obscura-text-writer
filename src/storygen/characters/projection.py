"""Scene scoped character directions, never a source of proven memory facts."""
from dataclasses import dataclass

UNMARKED_SOURCE_WARNING='Описи персонажів не розмічено. Через це текст сцени може містити спойлери.'
EMPTY_CAST_WARNING='Склад сцени порожній; описи персонажів не передаються. Додайте учасників у план або параметри сцени.'
UNMARKED_NAMES_SHOWN=10  # with the name cap, keeps the warning under the 6000-character limit of diagnostic() translation
UNMARKED_NAME_CHARS=100


def unmarked_warning(names):
    """Names the characters whose unmarked (unclassified) details reach the request: at most ten names of at most
    100 characters, then a language-neutral «(+N)», so one catalog pattern translates every list."""
    shown=', '.join(name if len(name)<=UNMARKED_NAME_CHARS else name[:UNMARKED_NAME_CHARS]+'…' for name in names[:UNMARKED_NAMES_SHOWN])
    rest=len(names)-UNMARKED_NAMES_SHOWN
    more=f' (+{rest})' if rest>0 else ''
    return f'Не розмічено відомості про персонажів: {shown}{more}. Через це текст сцени може містити спойлери.'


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
    warnings=[EMPTY_CAST_WARNING] if cards and not scene.character_ids else [];included=[];excluded=0;sections=[];unmarked=[]
    labels={key:label('character_'+key,language) for key in ('timeless','from_scene','unclassified')}
    for card in cards:
        if card.id not in scene.character_ids:continue
        groups={key:[] for key in labels};layers={}
        for entry in effective_card(card,active,scene).entries:
            if not entry_available(entry,active,scene):
                excluded+=1;continue
            included.append(entry.id)
            if entry.inherited:layers.setdefault(layer_heading(entry.inherited,language,calendar),[]).append('— '+entry.text);continue
            groups[entry.availability].append('— '+entry.text)
        body='\n\n'.join([heading+'\n'+'\n'.join(lines) for heading,lines in layers.items()]+[labels[key]+'\n'+'\n'.join(lines) for key,lines in groups.items() if lines])
        if body:
            # CHARACTER-NAMES: the name current in this scene and the earlier names available here.
            from .names import scene_name
            current,earlier=scene_name(card,active,scene)
            if groups['unclassified']:unmarked.append(current)
            also=label('character_also',language,names=', '.join(earlier)) if earlier else ''
            sections.append(label('character',language)+current+also+'\n'+body)
    if unmarked:warnings.append(unmarked_warning(unmarked))
    missing=set(scene.character_ids)-{card.id for card in cards}
    if missing:warnings.append('Для частини персонажів сцени немає карток; перевірте список персонажів.')
    return CharacterProjection('\n\n'.join(sections),warnings,included,excluded)
