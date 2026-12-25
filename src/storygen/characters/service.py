"""Author edits, provenance checks and preview over one captured view."""
import copy
import json
from ..domain import RevisionConflict,new_id
from .models import load_characters
from .projection import project_characters,unmarked_warning,UNMARKED_SOURCE_WARNING
from .names import name_warnings

# CHARACTER-EXTRACT: scene prose (`manual`, `edited`) is a quotable source of a card entry, but never a dependency of the cards.
PROSE_SOURCE_KINDS=frozenset({'manual','edited'})
CARD_SOURCE_KINDS=frozenset({'source_characters','source_plan','character_cards'})|PROSE_SOURCE_KINDS


def _cards(view,story):
    return load_characters(view.read_text(story.characters_version_id)) if story.characters_version_id else []


LAYER_LOCKED='Відомості з попередньої книги в картці «{name}» не редагуються: допишіть свою відомість із тим самим полем або змініть картку в попередній книзі й оновіть знімок'
LAYER_FOREIGN='Позначку попередньої книги в картці «{name}» ставить лише оновлення з попередньої книги'


def _with_layers(before,card,locked):
    """SERIES-S21: the inherited entries stay as the refresh left them while the book has a start snapshot; without one
    an entry the author changes becomes the author's own. Inherited entries come first, in their stored order."""
    old={entry.id:entry for entry in before.entries if entry.inherited} if before else {}
    kept,own=set(),[]
    for entry in card.entries:
        stored=old.get(entry.id)
        if stored is None:
            if entry.inherited:raise ValueError(LAYER_FOREIGN.format(name=card.name))
            own.append(entry)
        elif entry==stored:kept.add(entry.id)
        elif locked:raise ValueError(LAYER_LOCKED.format(name=card.name))
        else:own.append(entry.model_copy(update={'id':new_id(),'inherited':None,'origin':'author'}))
    if locked and len(kept)!=len(old):raise ValueError(LAYER_LOCKED.format(name=card.name))
    return card.model_copy(update={'entries':[entry for id,entry in old.items() if id in kept]+own}) if old else card


def _normalize(view,story,payload):
    if not isinstance(payload,list):raise ValueError('Картки мають бути списком')
    previous={card.id:card for card in _cards(view,story)}
    prepared=copy.deepcopy(payload)
    for card in prepared:
        if not isinstance(card,dict):raise ValueError('Некоректна картка')
        id=card.get('id')
        if id is None:card['id']=new_id()
        elif id not in previous:raise ValueError('Невідомий ID персонажа; новий ID призначає сервер')
        card.setdefault('schema_version',2)
        known={e.id for e in previous[id].entries} if id in previous else set()
        for entry in card.get('entries',[]):
            if not isinstance(entry,dict):raise ValueError('Некоректна відомість')
            if entry.get('id') is None:entry['id']=new_id()
            elif entry['id'] not in known:raise ValueError('Невідомий ID відомості; новий ID призначає сервер')
    cards=load_characters(json.dumps(prepared,ensure_ascii=False,allow_nan=False))
    cards=[_with_layers(previous.get(card.id),card,bool(story.series_start_version_id)) for card in cards]
    active={scene.id for scene in view.list_scenes(story.id)}
    refs=[]
    for card in cards:
        for entry in card.entries:
            if entry.availability=='from_scene' and entry.available_from_scene_id not in active:
                raise ValueError('Перша сцена доступності недоступна або належить іншому твору')
            for citation in entry.sources:
                try:source=view.get_version(citation.version_id)
                except KeyError:raise ValueError('Джерело відомості недоступне або належить іншому твору') from None
                if source.story_id!=story.id or source.kind not in CARD_SOURCE_KINDS or not source.complete:
                    raise ValueError('Невірне джерело відомості персонажа')
                if citation.quote not in view.read_text(source.id):raise ValueError('Цитата відомості відсутня у джерелі')
                if source.kind not in PROSE_SOURCE_KINDS:refs.append(source.id)  # a prose edit must not stale the cards
    return cards,list(dict.fromkeys(refs))


def _projection(view,story,cards,scene_id):
    from ..memory.series_calendar import card_calendar
    scenes=view.list_scenes(story.id);scene=next((s for s in scenes if s.id==scene_id),None)
    return project_characters(cards,scenes,scene_id,story.language,card_calendar(view,story,scenes,scene,cards))


def read_character_material(repo,story_id,scene_id=None):
    view=repo.context_view(story_id);story=view.get_story(story_id);cards=_cards(view,story)
    source=view.active_source(story_id,'source_characters') if not story.characters_version_id else None
    from .earlier import since_records
    from .layers import layer_blocks
    from .outside_plan import outside_plan,unmarked_ids
    scenes=view.list_scenes(story_id)
    unmarked=unmarked_ids(cards);names={c.id:c.name for c in cards}
    warnings=[UNMARKED_SOURCE_WARNING] if source else [unmarked_warning([names[id] for id in unmarked])] if unmarked else []
    warnings+=name_warnings(cards)  # CHARACTER-NAMES-S03
    result={'story_id':story_id,'revision':story.revision,'version_id':story.characters_version_id,
        'cards':[c.model_dump() for c in cards],'layers_locked':bool(story.series_start_version_id),
        'layers':{c.id:blocks for c in cards if (blocks:=layer_blocks(c,scenes))},'since':since_records(view,story),
        'outside_plan':outside_plan(story,cards,scenes),'unmarked':[] if source else unmarked,
        'scenes':[{'id':s.id,'title':s.title,'position':s.position} for s in scenes],
        'source':{'version_id':source.id,'text':view.read_text(source.id)} if source else None,'warnings':warnings}
    if scene_id:
        projection=_projection(view,story,cards,scene_id)
        result['preview']={'text':projection.text,'warnings':projection.warnings,'excluded_count':projection.excluded_count}
    return result


def preview_character_material(repo,story_id,cards,scene_id):
    view=repo.context_view(story_id);story=view.get_story(story_id)
    normalized,_=_normalize(view,story,cards)
    projection=_projection(view,story,normalized,scene_id)
    return {'text':projection.text,'warnings':projection.warnings+name_warnings(normalized),'excluded_count':projection.excluded_count,'revision':story.revision}


def _save_cards(repo,db,story_id,cards,expected_revision):
    """Validate, write and publish the cards on the caller's open write transaction; returns (version, changed, dependent)."""
    story=repo.story_in_transaction(db,story_id)
    if story.revision!=expected_revision:raise RevisionConflict('Твір змінено. Перезавантажте картки після збереження власних правок окремо.')
    view=repo.view_in_transaction(db,story_id)
    normalized,refs=_normalize(view,story,cards)
    changed=changed_character_ids(_cards(view,story),normalized)
    dependent=dependent_scene_ids(view.list_scenes(story_id),changed)  # casts before the save: a removed card still counts
    version=repo.save_version_in_transaction(db,story_id,'character_cards',json.dumps([c.model_dump() for c in normalized],ensure_ascii=False),refs)
    repo.publish_story_material_in_transaction(db,story_id,'characters_version_id',version.id,expected_revision)
    return version,changed,dependent


def save_cards_in_transaction(repo,db,story_id,cards_payload,expected_revision):
    """The transactional core of `save_character_material` for a caller that already holds `BEGIN IMMEDIATE` on `db`."""
    return _save_cards(repo,db,story_id,cards_payload,expected_revision)[0]


def save_character_material(repo,story_id,cards,expected_revision):
    with repo.write_transaction() as db:
        _,changed,dependent=_save_cards(repo,db,story_id,cards,expected_revision)
    # VALID-LINKS rule (г): the editor asks the author whether to uncheck these scenes; saving alone changes no link.
    return {**read_character_material(repo,story_id),'changed_character_ids':changed,'dependent_scene_ids':dependent}


def check_character_material(repo,story_id,cards,expected_revision):
    """R-52: the save checks of `save_character_material` without a write, plus the places where a card name would stop
    resolving (MCP-BRIDGE `update_characters` preview and its confirm)."""
    view=repo.context_view(story_id);story=view.get_story(story_id)
    if story.revision!=expected_revision:raise RevisionConflict('Твір змінено. Перезавантажте картки після збереження власних правок окремо.')
    normalized,_=_normalize(view,story,cards)
    previous=_cards(view,story);scenes=view.list_scenes(story_id)
    changed=changed_character_ids(previous,normalized)
    return {'revision':story.revision,'cards':[c.model_dump() for c in normalized],'changed_character_ids':changed,
            'dependent_scene_ids':dependent_scene_ids(scenes,changed),'warnings':name_warnings(normalized),
            'unresolved_scenes':unresolved_names(previous,normalized,scenes)}


def _name_problems(cards,scenes):
    """{place: [problems]} for every place a card name resolves: the plan cast and narrator lines of an active scene
    (`scene.beats`, as `validate_scene_participants` reads it) and the «Знайомий з:» lines of a card."""
    from ..scene_description import parse_scene_description,resolve_participants
    from ..narration import narrator_line,parse_narrator
    from .acquaintance import known_names_line
    places={}
    for scene in sorted((s for s in scenes if not s.trashed_at),key=lambda s:s.position):
        problems=[]
        names=parse_scene_description(scene.beats or '').participants
        if names:problems+=resolve_participants(names,cards)[1]
        value=narrator_line(scene.beats)
        if value is not None:
            problem=parse_narrator(value,cards)[1]
            if problem:problems.append(problem)
        places[('scene',scene.id)]=(scene.title,problems)
    for card in cards:
        problems=[]
        for entry in card.entries:
            for line in entry.text.splitlines():
                names=known_names_line(line)
                if names:problems+=resolve_participants(names,cards)[1]
        places[('card',card.id)]=(card.name,problems)
    return places


def unresolved_names(previous,current,scenes) -> list[dict]:
    """Places whose names resolve with the previous cards but not with the new ones; problems that exist already are
    not this change's doing and are left out."""
    before=_name_problems(previous,scenes);result=[]
    for (kind,id),(title,problems) in _name_problems(current,scenes).items():
        new=[problem for problem in problems if problem not in before.get((kind,id),('',[]))[1]]
        if new:result.append({('scene_id' if kind=='scene' else 'character_id'):id,'title':title,'problems':list(dict.fromkeys(new))[:5]})
    return result


def changed_character_ids(previous,current) -> list[str]:
    """Cards compared by ID: any field changed, added (new cards first, in their order), removed."""
    before={card.id:card.model_dump() for card in previous}
    after={card.id:card.model_dump() for card in current}
    return [id for id in after if before.get(id)!=after[id]]+[id for id in before if id not in after]


def dependent_scene_ids(scenes,character_ids) -> list[str]:
    """Active scenes, in book order, with one of these characters in the cast or as the narrator. Only scenes with a
    brief: without one Z1 and Z2 are missing and the invalidation would write nothing (the dialog counts real marks)."""
    ids=set(character_ids)
    if not ids:return []
    return [scene.id for scene in sorted(scenes,key=lambda s:s.position) if scene.heads.get('brief') and (
            ids.intersection(scene.character_ids) or (scene.narrator is not None and scene.narrator.character_id in ids))]


def prepare_character_material(view,story,cards):
    """Validate authoring payloads without publishing; CAS belongs to the caller."""
    normalized,refs=_normalize(view,story,cards)
    return [card.model_dump() for card in normalized],refs
