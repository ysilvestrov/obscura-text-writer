"""Author markers in character cards: protagonist and pre-story acquaintances; pure, no IO."""
import re
from dataclasses import dataclass,field
from ..scene_description import split_participants,resolve_participants,name_key,without_parentheticals
from .projection import entry_available
from .models import load_characters
from ..generation.models import WritersBrief

UNKNOWN_NAME_WARNING='У картці «{card}» позначка «Знайомий з:» називає «{name}», але картки з таким іменем немає; виправте ім’я в позначці або назву картки.'
AMBIGUOUS_NAME_WARNING='У картці «{card}» позначка «Знайомий з:» називає «{name}», але так названо кілька карток; перейменуйте одну з них, щоб ім’я було однозначним.'
DUPLICATE_PROTAGONIST_WARNING='Позначку протагоніста мають кілька карток; використано першу за порядком.'
PROTAGONIST=re.compile(r'(?i)^(?:протагоніст(?:ка)?|головний\s+герой|головна\s+героїня|protagonist|main\s+character|lead\s+character)$')
ROLE=re.compile(r'(?i)^(?:роль(?:\s+у\s+творі)?|role(?:\s+in\s+the\s+story)?)\s*:\s*(.*)$')
KNOWN=re.compile(r'(?i)^(?:(?:знайомий|знайома|знайомі|знайм)\s+з|knows|acquainted\s+with)\s*:\s*(.*)$')


from .names import plain_line


def is_protagonist_line(line):
    text=plain_line(line)
    role=ROLE.match(text)
    if role:  # template form «Роль у творі: Головна героїня, …»: the first listed role decides
        text=re.split(r'[,;.(—–]',role.group(1),maxsplit=1)[0]
    return bool(PROTAGONIST.match(text.rstrip('.:!;, ').strip()))


def known_names_line(line):
    match=KNOWN.match(plain_line(line))
    if not match:return None
    # A placeholder such as «—», «-» or «…» means "nobody": only entries with a letter or digit are names.
    return [name for name in split_participants(match.group(1)) if any(char.isalnum() for char in name)]


def protagonist(cards,scenes):
    from .layers import effective_card
    marked=[card.id for card in cards if any(is_protagonist_line(line) for entry in effective_card(card).entries for line in entry.text.splitlines())]
    if marked:return marked[0],([DUPLICATE_PROTAGONIST_WARNING] if len(marked)>1 else [])
    for scene in sorted((scene for scene in scenes if not scene.trashed_at),key=lambda scene:scene.position):
        if scene.character_ids:return scene.character_ids[0],[]
    return None,[]


def pre_story_known(cards,scenes,scene_id,hero_id):
    known,warnings=known_entries(cards,scenes,scene_id,hero_id)
    return set(known),warnings


def known_entries(cards,scenes,scene_id,hero_id):
    """({card id: the entries «Знайомий з» that make it an acquaintance of the hero}, warnings)."""
    active={scene.id:scene for scene in scenes if not scene.trashed_at}
    scene=active.get(scene_id)
    if scene is None:raise ValueError('Сцена недоступна')
    from .layers import effective_card
    from .names import name_index
    known={};warnings=[];reported=set();index=name_index(cards)
    for card in cards:
        for entry in effective_card(card,active,scene).entries:
            marked=[names for names in map(known_names_line,entry.text.splitlines()) if names]
            if not marked or not entry_available(entry,active,scene):continue
            for names in marked:
                ids,_=resolve_participants(names,cards,index)
                for name in names:
                    # One warning per card and name as the resolver sees it (case, apostrophes and spacing ignored).
                    if (card.id,name_key(name)) in reported or not resolve_participants([name],cards,index)[1]:continue
                    reported.add((card.id,name_key(name)))
                    template=AMBIGUOUS_NAME_WARNING if _ambiguous(name,cards) else UNKNOWN_NAME_WARNING
                    warnings.append(template.format(card=card.name[:120],name=name[:120]))
                for id in ids if card.id==hero_id else [card.id] if hero_id in ids else []:known.setdefault(id,[]).append(entry)
    known.pop(hero_id,None)
    return known,warnings


def _ambiguous(name,cards):
    """True when the name (or its form without parentheticals) belongs to several cards, i.e. it is ambiguous, not unknown."""
    from .names import name_index
    index=name_index(cards)  # CHARACTER-NAMES: other names count too
    count=lambda value:len(index.get(name_key(value),[]))
    return (count(name) or count(without_parentheticals(name)))>1


LINEAGE_KINDS={'draft','edited','manual','brief'}


@dataclass(frozen=True)
class Acquaintances:
    hero_id: str | None
    known: dict
    warnings: list
    earlier: dict=field(default_factory=dict)  # SERIES-S20: {card id: when they met in an earlier book}


def _walk(view,scene):
    """Same-scene lineage of the prose head over input_refs and author_lineage; a brief_link stops its branch."""
    head=scene.heads.get('prose')
    if not head:return [],[]
    seen=set();stack=[head];briefs=[];links=[]
    while stack:
        ref_id=stack.pop()
        if ref_id in seen:continue
        seen.add(ref_id)
        try:ref=view.get_version(ref_id)
        except KeyError:continue
        if ref.scene_id!=scene.id or ref.kind not in LINEAGE_KINDS:continue
        if ref.kind=='brief':
            briefs.append(ref);continue
        if ref.brief_link is not None:
            links.append(ref);continue
        stack.extend(ref.input_refs)
        if ref.author_lineage is not None:stack.append(ref.author_lineage.parent_version_id)
    return briefs,links


def lineage_brief(view,scene):
    """Найновіший brief цієї сцени в родоводі голови prose; обхід через input_refs і author_lineage, застарілість не перевіряється."""
    briefs,_=_walk(view,scene)
    return max(briefs,key=lambda ref:ref.created_at) if briefs else None


def lineage_source(view,scene):
    """('link', version з brief_link) | ('brief', brief) | None. Підтвердження автора має перевагу над brief родоводу."""
    briefs,links=_walk(view,scene)
    if links:return 'link',max(links,key=lambda ref:ref.created_at)
    if briefs:return 'brief',max(briefs,key=lambda ref:ref.created_at)
    return None


def introduced_of(view,scene):
    source=lineage_source(view,scene)
    if source is None:return None
    kind,ref=source
    if kind=='link':return list(ref.brief_link.introduced)
    try:return WritersBrief.model_validate_json(view.read_text(ref.id)).introduced
    except (ValueError,KeyError,OSError):return None


def first_meetings(view,scenes,hero):
    """{card id: the first of these scenes where the hero meets it}: `introduced` of the brief, else the cast."""
    met={}
    for past in sorted(scenes,key=lambda item:item.position):
        if not past.heads.get('prose') or hero not in past.character_ids:continue
        cast=set(past.character_ids)
        introduced=introduced_of(view,past)
        names=cast if introduced is None else set(introduced)&cast
        for cid in past.character_ids:
            if cid in names and cid!=hero:met.setdefault(cid,past)
    return met


def acquaintances(view,story,scene):
    if not story.characters_version_id:return Acquaintances(None,{},[])
    cards=load_characters(view.read_text(story.characters_version_id))
    if not cards:return Acquaintances(None,{},[])
    scenes=view.list_scenes(story.id)
    active=[item for item in scenes if not item.trashed_at]
    from ..book.protagonists import scene_hero
    _,warnings=protagonist(cards,active)
    hero=scene_hero(story,cards,active,scene)
    if hero is None:return Acquaintances(None,{},warnings)
    met=first_meetings(view,[item for item in active if item.position<scene.position],hero)  # reading order: the card is revealed so too
    known={cid:past.position+1 for cid,past in met.items()}
    pre,more=known_entries(cards,active,scene.id,hero)
    from .earlier import earlier_meetings
    earlier=earlier_meetings(view,story,scenes,scene,hero,pre)
    for cid in [*pre,*earlier]:known[cid]=None
    return Acquaintances(hero,known,warnings+more,earlier)


WRITING_STAGES={'brief','draft','rewrite'}


def unexpected_introduced(scene,hero_id,introduced):
    """True, якщо brief назвав ID поза складом сцени або самого героя."""
    if not introduced:return False
    allowed=set(scene.character_ids)-{hero_id}
    return any(cid not in allowed for cid in introduced)


def acquaintance_material(view,story,scene,stage):
    """Блок знайомств для brief/draft/rewrite: (текст, попередження); порожній текст, якщо блок не потрібен."""
    if stage not in WRITING_STAGES:return '',[]
    if not story.characters_version_id:return '',[]
    cards=load_characters(view.read_text(story.characters_version_id))
    from ..book.protagonists import scene_hero
    scenes=view.list_scenes(story.id)
    _,warnings=protagonist(cards,scenes) if cards else (None,[])
    hero=scene_hero(story,cards,scenes,scene)
    if hero is None or hero not in scene.character_ids:return '',warnings
    others=[cid for cid in scene.character_ids if cid!=hero]
    if not others:return '',warnings
    result=acquaintances(view,story,scene)
    from .names import scene_names
    names=scene_names(cards,scenes,scene)  # CHARACTER-NAMES: the name current in the scene
    def name(cid):return names.get(cid,cid)
    known=[cid for cid in others if cid in result.known]
    known.sort(key=lambda cid:(result.known[cid] is not None,result.known[cid] or 0))
    unknown=[cid for cid in others if cid not in result.known]
    from ..generation.context_labels import label
    language=story.language
    lines=[label('acquaintance_header',language,name=name(hero))]
    if known:
        lines.append(label('acquaintance_known',language)+'; '.join(f'{name(cid)} ('+(result.earlier.get(cid) or label('acquaintance_before',language) if result.known[cid] is None else label('acquaintance_since',language,number=result.known[cid]))+')' for cid in known))
    if unknown:
        lines.append(label('acquaintance_unknown',language)+'; '.join(name(cid)+(f' [id={cid}]' if stage=='brief' else '') for cid in unknown))
    rule=label('acquaintance_rule',language)
    if stage=='brief':
        rule+=label('acquaintance_brief_rule',language)
    lines.append(rule)
    return '\n'.join(lines),result.warnings
