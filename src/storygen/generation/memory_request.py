"""The memory-stage request over any previous memory: the sections, schema bounds and fragments built from `past`.

`build_context` gives it the journal before the scene and keeps what depends on where that journal came from: the author's
approval, the provenance, the refs and the prose check. It reads the story's context view but never writes, and adds no refs.
"""
import json
from dataclasses import dataclass
from typing import Callable

from ..memory.journal import MemoryJournal
from ..memory.projection import memory_catalog_v4
from .context import CATALOG_NARROWED_WARNING, CATALOG_PROJECTION, scene_place
from .context_labels import label


@dataclass(frozen=True)
class MemoryStageParts:
    sections: list[str]
    fragments: dict[str, str]
    metrics: dict
    # (sections, fragment updates, metric updates, warning) of the one narrowed catalog; None for a flashback of short prose.
    narrower: Callable[[], tuple[list[str], dict, dict, str]] | None


def memory_stage_parts(view, story, scene, scenes, past: MemoryJournal, *, wire: int) -> MemoryStageParts:
    from .evidence import render_fragments
    from ..characters.models import load_characters
    from ..book.protagonists import scene_tracked
    from ..memory.story_time import comparison_scene, day_change, day_key, day_label
    from ..memory.wire_v4 import schema_bounds_v4
    prose_id=scene.heads['prose']
    expected=past.source_prose_ids+[prose_id]
    language=story.language
    cards=load_characters(view.read_text(story.characters_version_id)) if story.characters_version_id else []
    everyone=scene_tracked(story,cards,scenes,scene)
    from ..memory.story_time import flashback_mode, is_flashback
    # STORY-TIME: a flashback decides no core and sees no day change; in short prose it gets no catalog either.
    # SERIES-BIBLE: a world bible scene uses the facts-only bounds of a flashback with its own limit.
    bible=bool(story.series_bible)
    flashback=is_flashback(scene) or bible
    simple=flashback and not bible and flashback_mode(story,scenes)=='simple'
    tracked=[] if flashback else [cid for cid in everyone if cid in scene.character_ids]
    from ..memory.series_calendar import gap_text, series_gap
    gaps={cid:series_gap(view,story,scenes,scene,cid,past) for cid in tracked}  # the first scene of a hero after an earlier book
    changed={cid:bool(gaps[cid]) or day_change(scenes,scene,cid,story) for cid in tracked}
    from ..characters.names import scene_names,scene_match_names
    # CHARACTER-NAMES: the catalog shows the current name; narrowing finds mentions of every name available here.
    names=scene_names(cards,scenes,scene);match_names=scene_match_names(cards,scenes,scene)
    prose_text=view.read_text(prose_id)
    dump=lambda value:json.dumps(value,ensure_ascii=False,separators=(',',':'))
    from ..storage.locations import scene_cards, view_locations
    # MEMORY-LOCATIONS-S04: the scene's places and their ancestors; nothing at all for a scene without locations.
    location_cards=view_locations(view);places=scene_cards(location_cards,scene.location_ids)
    v5='_v5' if wire==5 else ''  # wire v5 names entity_ids; a custom /4 prompt keeps the v4 field names
    place_head=label('allowed_location_ids'+v5,language)
    place_section=[place_head+'\n'+dump({id:location_cards[id].path for id in places})] if places else []
    # MEMORY-ENTITIES: every card of the story may take part in a record; nothing at all for a story without cards.
    participants={card.id:names.get(card.id,card.name) for card in cards}
    participant_section=[label('allowed_participant_ids'+v5,language)+'\n'+dump(participants)] if participants else []
    def catalog_sections(keep=None):
        catalog=memory_catalog_v4(past,tracked,names,all_tracked=everyone,keep=keep)
        parts=json.loads(catalog)
        from ..memory.wire_v4 import BIBLE_FACT_LIMIT
        bounds=schema_bounds_v4(past,prose_text,scene.character_ids,everyone,changed,keep=keep,flashback=flashback,
                                fact_limit=BIBLE_FACT_LIMIT if bible else None,location_ids=places,participant_ids=list(participants))
        return catalog,parts,bounds,stage_sections(parts)
    def stage_sections(parts):
        if bible:
            return [label('bible_facts',language),
                label('memory_claims',language)+'\n'+dump({'mutable':parts['mutable'],'immutable':parts['immutable']}),
                label('allowed_ids',language)+'\n'+json.dumps(scene.character_ids,ensure_ascii=False),*place_section,*participant_section,
                label('prose_fragments',language,id=prose_id)+'\n'+render_fragments(prose_text)]
        sections=[] if simple else [label('memory_core',language)+'\n'+dump({'names':parts['names'],'core':parts['core']}),
            label('memory_threads',language)+'\n'+dump(parts['threads']),
            label('memory_claims',language)+'\n'+dump({'mutable':parts['mutable'],'immutable':parts['immutable']})]
        for cid in tracked:
            if gap:=gaps[cid]:
                sections.append(label('series_gap',language,number=gap.number,distance=gap_text(gap,language),name=parts['names'][cid]))
            elif changed[cid]:
                sections.append(label('day_changed',language,before=day_label(day_key(comparison_scene(scenes,scene,cid,story)),language),
                    after=day_label(day_key(scene),language),name=parts['names'][cid]))
        sections+=[label('allowed_ids',language)+'\n'+json.dumps(scene.character_ids,ensure_ascii=False),*place_section,*participant_section,
            label('prose_fragments',language,id=prose_id)+'\n'+render_fragments(prose_text)]
        return sections
    catalog,parts,bounds,sections=catalog_sections()
    def narrower():
        from ..memory.selection import narrow_catalog
        from ..storage.memory_entities import entity_resolver
        from ..memory.series_start import source_number
        numbers={s.id:s.position+1 for s in scenes}
        from ..book.lineage import lineage_numbers
        narrow=narrow_catalog(past,scene.character_ids,everyone,match_names,prose_text,scene.position+1,
            {id:source_number(view.get_version(id),numbers) for id in past.source_prose_ids},lineage_numbers(story,scenes,scene),
            place=scene_place(view,scene),entities=entity_resolver(view,story))
        small,_,small_bounds,small_sections=catalog_sections(set(narrow.keep))
        return (small_sections,{'memory_schema_bounds':json.dumps(small_bounds,ensure_ascii=False)},
            {'projection_version':f'{CATALOG_PROJECTION}-narrow','catalog_chars':len(small),
             'narrow':{'hidden':narrow.hidden,'mutable_shown':narrow.mutable_shown,'immutable_shown':narrow.immutable_shown}},
            CATALOG_NARROWED_WARNING.format(hidden=narrow.hidden))
    fragments={'previous_memory':past.model_dump_json(),'expected_source_prose_ids':json.dumps(expected),
        'memory_allowed_character_ids':json.dumps(scene.character_ids),'memory_wire_version':str(wire),
        'memory_schema_bounds':json.dumps(bounds,ensure_ascii=False),'memory_tracked':json.dumps(tracked,ensure_ascii=False)}
    metrics={'projection_version':CATALOG_PROJECTION,'journal_chars':len(past.model_dump_json()),'catalog_chars':len(catalog),'event_count':len(past.events)}
    return MemoryStageParts(sections,fragments,metrics,None if simple else narrower)
