"""MCP-BRIDGE read model: what an external chat client needs to write a scene draft. No prompts, keys or model calls."""
import hashlib
import json

from ..characters.context import character_material
from ..generation.context import memory_projection, stage_system_text
from ..rating.levels import effective_rating


def _content(view,story,scene,writer) -> dict:
    scenes=view.list_scenes(story.id)
    characters,character_warnings,_=character_material(view,story,scene)
    past,_,hidden,forwarded,tracked,names,projection=memory_projection(view,story,scene,scenes,story.language)
    from ..generation.context import writer_day_change
    plan=view.read_text(scene.heads['plan']) if scene.heads.get('plan') else scene.beats
    brief=view.read_text(scene.heads['brief']) if scene.heads.get('brief') else None
    rating=effective_rating(story,scene)
    instructions,instructions_error=_draft_instructions(view,story,scene,writer)
    from ..generation.context_labels import label
    from ..memory.future import future_block
    future,dropped=future_block(view,story,scene,writer.max_input_chars//8)  # SERIES-S10
    if dropped:future=future+[label('future_more',story.language,count=dropped)]
    from ..narration import narrator_section
    from ..characters.models import load_characters
    narrator,narrator_warnings=narrator_section(scene,load_characters(view.read_text(story.characters_version_id)) if story.characters_version_id else [],story.language,scenes)
    from ..location_entries import kept_rows
    from ..storage.locations import scene_entry_rows
    # LOCATION-ENTRIES: the setting entries shown to the scene (those the prompt keeps under its limit) under their
    # places; a card without shown entries has only its path.
    places=[{'path':path,**({'entries':[{'aspect':e.aspect,'text':e.text} for e in entries]} if entries else {})}
            for path,entries in kept_rows(scene_entry_rows(view,scene))]
    return {'instructions':instructions,'instructions_error':instructions_error,'story_id':story.id,'scene_id':scene.id,'title':scene.title,'position':scene.position,'scene_count':len(scenes),
            'plan':plan,'brief':brief,'characters':characters,'character_warnings':list(character_warnings),'memory':projection.text,
            'day_change':writer_day_change(scene,scenes,tracked,names,story.language,story,
                reader=view,journal=past,hidden=hidden,forwarded=forwarded),
            'rating':rating.model_dump() if rating else None,'language':scene.prose_language or story.language,
            'story_language':story.language,'target_words':scene.target_words,
            # SCENE-NARRATOR: only a scene with a narrator override (or a narrator problem) has the fields.
            **({'narrator':narrator} if narrator else {}),**({'narrator_warnings':narrator_warnings} if narrator_warnings else {}),
            # MEMORY-LOCATIONS-S06: only a scene with locations has the field, so other fingerprints stay the same.
            **({'locations':places} if places else {}),
            # SERIES-S17: only a book whose start snapshot has a calendar has the field, so other fingerprints stay the same.
            **({'calendar':projection.calendar} if projection.calendar else {}),
            # SERIES-S10: only a book with a prequel future has the field, so other fingerprints stay the same.
            **({'future':future} if future else {}),
            # STYLE-SAMPLE-001: the same for the voice sample of the story.
            **({'tone_sample':sample} if (sample:=_tone_sample(view,story)) else {})}


def _tone_sample(view,story) -> str:
    if not story.style_version_id:return ''
    from ..generation.models import StyleProfile
    profile=StyleProfile.model_validate_json(view.read_text(story.style_version_id))
    return profile.tone_sample if profile.tone_sample.strip() else ''


def _draft_instructions(view,story,scene,writer) -> tuple[str | None,str | None]:
    """MCP-BRIDGE-S46: the draft stage system text, as the writer model gets it. A prompt the pipeline would refuse
    leaves the materials readable and says why there are no instructions."""
    try:
        return stage_system_text(view,story,scene,'draft',writer,{},[]),None
    except ValueError as exc:
        return None,str(exc)


def _fingerprint(repo,scene,content: dict) -> str:
    # Lazy: generation.dependencies imports this module for the write-side check.
    from ..generation.dependencies import _manual_snapshot
    payload={'snapshot':_manual_snapshot(repo,scene,'draft',day_selectors=True).model_dump(mode='json'),'content':content}
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()


def _read(repo,scene_id: str):
    scene=repo.get_scene(scene_id)
    view=repo.context_view(scene.story_id)
    story=view.get_story(scene.story_id);scene=view.get_scene(scene_id)
    from .chat_stages import chat_role_settings
    content=_content(view,story,scene,chat_role_settings(repo,story.id,'draft'))
    return scene,content,_fingerprint(repo,scene,content)


def context_fingerprint(repo,scene_id: str) -> str:
    """SHA-256 of everything writing-context returns (except the revision, checked on its own) plus the draft snapshot:
    a story-level change that does not bump the scene revision (cards, rating, story language, earlier memory) changes it."""
    return _read(repo,scene_id)[2]


def writing_context(repo,scene_id: str) -> dict:
    scene,content,fingerprint=_read(repo,scene_id)
    # BUILD-EDITION-001: these are writing instructions for an external model, so the edition limit applies —
    # to the rating of this very snapshot, not to a separate read that a concurrent change could outdate.
    from ..domain import ContentRating
    from ..rating.guard import enforce_rating_limit
    enforce_rating_limit(ContentRating(**content['rating']) if content['rating'] else None)
    # LOCATION-ENTRIES (design §4.1): why the scene has no `place_setting` task now (`setting_skip`), None when it has
    # one; outside the fingerprint, as the revision: `next_steps` reads it and a saved setting does not stale a draft.
    from ..storage.location_setting import setting_skip
    view=repo.context_view(scene.story_id)
    skip=setting_skip(view,view.get_story(scene.story_id),scene)
    return {**content,'revision':scene.revision,'context_fingerprint':fingerprint,'place_setting_skip':skip}


def story_list(repo) -> list[dict]:
    result=[]
    for story in repo.list_stories():
        rating=story.content_rating
        result.append({'id':story.id,'title':story.title,'language':story.language,'rating':rating.model_dump() if rating else None,'writing_mode':story.writing_mode,
                       'scene_count':len(repo.context_view(story.id).list_scenes(story.id))})
    return result


MATERIALS=('plan','brief','draft','prose','memory')
MEMORY_FIELDS=('claim_id','category','text','source_scene','source_title','quote','supporting_quotes','forward','closed',
               'slot_name','slot_owner')  # MEMORY-SELECT-S10: the constant field (a code) and its owner by the name current in the scene


def scene_text(repo,scene_id: str,material: str,offset: int=0,max_chars: int=20000) -> dict:
    """MCP-BRIDGE (#108): one scene material as it is now, with the head version and a hash of the whole text,
    sliced by characters. The hash, not the version, tells parts apart: memory forwarding changes the table without a new version."""
    if material not in MATERIALS:raise ValueError(f'Невідомий матеріал сцени: {material}')
    from ..memory.forwarding import memory_view_from_view
    from ..rating.guard import enforce_rating_limit
    owner=repo.get_scene(scene_id)
    view=repo.context_view(owner.story_id)
    story=view.get_story(owner.story_id);scene=view.get_scene(scene_id)
    # BUILD-EDITION-001: the text goes to an external model, as the writing context does.
    enforce_rating_limit(effective_rating(story,scene))
    head=scene.heads.get(material)
    ref=view.get_version(head) if head else None
    if material=='memory':
        rows=memory_view_from_view(view,scene_id,fact_rows=False)['rows'] if head else []
        text=json.dumps([{key:row[key] for key in MEMORY_FIELDS} for row in rows],ensure_ascii=False,sort_keys=True) if head else ''
    elif material=='plan' and not head:
        text=scene.beats or ''
    else:
        text=view.read_text(head) if head else ''
    total=len(text)
    if offset<0 or offset>total:raise ValueError(f'offset має бути від 0 до {total}')
    end=min(offset+max_chars,total)
    from ..storage.stylist_mode import effective_stylist_mode
    return {'scene_id':scene.id,'story_id':story.id,'material':material,'revision':scene.revision,'version_id':head,
            'kind':ref.kind if ref else None,'content_format':ref.content_format if ref else None,'stale':bool(ref and ref.stale),
            'external_origin':ref.external_origin.model_dump() if ref and ref.external_origin else None,
            # SCENE-OUTLINE-S09: an outline head and a scene written from an outline are visible to the chat.
            **({'draft_form':ref.draft_form if ref else None} if material=='draft' else {}),'outline_mode':scene.outline_mode,
            # STYLIST-MODE-S05: the effective Stylist mode, read only (the author switches it in Obscura).
            'stylist_mode':effective_stylist_mode(scene),
            'text':text[offset:end],'offset':offset,'total_chars':total,'next_offset':end if end<total else None,
            'content_sha256':hashlib.sha256(text.encode('utf-8')).hexdigest()}
