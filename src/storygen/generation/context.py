from ..scene_description import SCENE_HEADING
from ..book.lineage import lineage_numbers, previous_scenes
import hashlib
import json
from dataclasses import dataclass
from typing import Callable

from pydantic import Field

from ..dependency_models import DependencySnapshot, TargetCAS
from ..storage.snapshots import build_dependency_snapshot
from ..domain import DomainModel
from ..memory.service import journal_before
from ..memory.projection import MemoryProjection, project_memory, memory_catalog_v4, memory_items
from ..memory.place_details import SceneDetails, location_lines
from ..memory.selection import SelectionInput, minimal_chars, select_memory
from ..providers.models import RoleSettings
from .models import StyleProfile, default_style_profile
from .role_routing import WRITER_STAGES, settings_for
from .prompts import default_prompt, role_prompt, validate_role_prompt
from .context_labels import label, prose_language_directive
from ..prompt_contracts import memory_wire_version
from ..characters.context import character_material
from ..characters.projection import OTHER_MATERIAL_WARNING
OUTLINE_CUSTOM_PROMPT_WARNING='Конспект пише вбудований промпт: власний промпт Белетриста розрахований на прозу, тому для конспекту його не використано.'
from ..story_horizon import selected_plan_scenes,horizon_future_count,horizon_instructions,HORIZON_LIMIT_WARNING,MISSING_ENDING_WARNING


class ContextOverflow(ValueError):
    def __init__(self,estimated_tokens: int,limit: int,chars: int,memory_chars: int=0,breakdown=None,*,max_input_chars: int | None=None,minimal_memory: bool=False):
        self.breakdown=breakdown
        self.estimated_tokens=estimated_tokens
        self.limit=limit
        self.chars=chars
        contribution=f' Проєкція пам’яті: {memory_chars} символів.' if memory_chars else ''
        if minimal_memory:
            # MEMORY-SELECT-S03: even the core alone (with the timeline note) does not fit; the core is never cut.
            contribution+=' Не вміщається навіть мінімальна пам’ять: ядро й позначка хронології; ядро не обрізається.'
        self.max_input_chars=max_input_chars
        if max_input_chars is None:
            message=f'Контекст завеликий: приблизно {estimated_tokens} токенів, доступно {limit}; {chars} символів. Текст не обрізано.'
        else:
            if estimated_tokens>limit and chars>max_input_chars:
                reason='Перевищено токенний та операційний ліміти входу'
            elif chars>max_input_chars:
                reason='Перевищено операційний ліміт входу'
            else:
                reason='Перевищено токенний ліміт входу'
            message=f'{reason}: {chars} символів, дозволено {max_input_chars}; приблизно {estimated_tokens} токенів, доступно {limit}. Текст не обрізано.'
        super().__init__(message+contribution)


CATALOG_NARROWED_WARNING='Каталог пам’яті звужено: {hidden} записів не показано моделі; оновити їх у цьому запуску неможливо, а повтор уже відомого факту можливий.'
MEMORY_SELECTED_WARNING='Повна пам’ять не вміщається: у запит відібрано {shown} з {total} записів; ядро показано повністю, відкинуте пораховано в статистиці.'


class ContextBundle(DomainModel):
    story_id: str
    scene_id: str | None
    stage: str
    dependency_snapshot: DependencySnapshot | None = None
    target_cas: TargetCAS | None = None
    scene_revision: int | None
    story_revision: int
    settings: RoleSettings
    system_text: str
    user_text: str
    input_refs: list[str]
    accepted_stale_prose_ids: list[str] = Field(default_factory=list)
    fingerprint: str
    estimated_tokens: int
    estimate_method: str = 'approximate_utf8_bytes_div_2_plus_overhead'
    api_request: dict = Field(default_factory=dict)
    token_estimate: dict = Field(default_factory=dict)
    fragments: dict[str,str] = Field(default_factory=dict)
    memory_metrics: dict = Field(default_factory=dict)
    context_warnings: list[str] = Field(default_factory=list)
    context_breakdown: dict = Field(default_factory=dict)
    policy_role: str | None = None
    policy_rating: tuple[int,int,int] | None = None


@dataclass(frozen=True)
class MemorySelector:
    """The literary memory section of a request and how to select it under a budget (MEMORY-SELECT)."""
    index: int                           # position of the memory section in `sections`
    header: str
    full_text: str
    build: Callable[[], SelectionInput]  # lazy: no extra work while the full request fits


SELECTION_STEPS=12
SELECTED_PROJECTION='memory-uk-v4-selected'
SUMMARY_PROJECTION='memory-uk-v4-selected-summary'
# The memory stage's catalog: the same v4 catalog for wire 4 and wire 5 answers (#365), so it does not follow the wire.
CATALOG_PROJECTION='memory-catalog-v4'


def _select_memory_section(selector,sections,measured,measure,fits,settings):
    """Largest char budget whose whole request passes the same token and char checks (binary search, MEMORY-SELECT-S06).

    Returns None when no smaller section exists, ('minimal', measured, sections) when no probed section fits — the
    sections are the reduced ones the measurement was taken on — otherwise (sections, selection, steps, measured)."""
    inp=selector.build()
    low=minimal_chars(inp)
    high=min(len(selector.full_text)-1,settings.max_input_chars-(measured[1]-len(selector.full_text)))
    def attempt(budget):
        selection=select_memory(inp,budget)
        parts=list(sections);parts[selector.index]=selector.header+selection.text
        result=measure(parts)
        return fits(result),parts,selection,result
    if high<low:
        if low<len(selector.full_text):
            _,parts,_,result=attempt(low)
            return 'minimal',result,parts
        return None
    ok,parts,selection,result=attempt(low)
    if not ok:
        # A verified token profile holds only inside its byte range and the fallback outside it is coarser, so the
        # estimate is not monotonic in the budget: a failing minimum does not prove that nothing fits. Probe the
        # largest budget before giving up.
        top=attempt(high) if high>low else None
        if top is None or not top[0]:return 'minimal',result,parts
        return top[1],top[2],1,top[3]
    best=(parts,selection,result);steps=0
    while low<high and steps<SELECTION_STEPS:
        middle=(low+high+1)//2;steps+=1
        ok,parts,selection,result=attempt(middle)
        if ok:low,best=middle,(parts,selection,result)
        else:high=middle-1
    return best[0],best[1],steps,best[2]


def make_context(repo,story,scene,stage,settings,sections,refs,fragments=None,accepted_prose_ids=(),memory_metrics=None,context_warnings=None,memory_provenance=(),accepted_memory_ids=(),memory_selector=None,memory_narrower=None,rating_guard=True):
    """`rating_guard=False` is for a context no model receives (IMPORT-DOCX proposal): no `enforce_rating`, and no note
    about what the Stylist does in an outline-mode scene."""
    if hasattr(repo, 'context_view'):
        repo=repo.context_view(story.id)
        story=repo.get_story(story.id)
        scene=repo.get_scene(scene.id) if scene else None
    if stage in WRITER_STAGES:settings=settings_for(settings,'writer',story,scene)  # MODEL-001; idempotent after build_context.
    if stage=='edit':
        from .outline_edit import editor_settings_for
        settings=editor_settings_for(scene,settings)  # SCENE-OUTLINE-S06; idempotent after build_context
    if rating_guard:
        from ..rating.guard import enforce_rating
        enforce_rating(repo,story,scene,stage)
    prompt_id=settings.prepare_prompt_version_id if stage=='prepare' else settings.prompt_version_id
    fragments=dict(fragments or {})
    system=stage_system_text(repo,story,scene,stage,settings,fragments,refs)
    warnings=list(context_warnings or [])
    if stage=='edit' and rating_guard and scene is not None and scene.outline_mode:  # an IMPORT-DOCX proposal has no Stylist
        from .outline_edit import OUTLINE_ERRORS_ONLY_WARNING
        warnings.append(OUTLINE_ERRORS_ONLY_WARNING)
    if prompt_id and stage=='draft' and fragments.get('draft_variant')=='outline':
        warnings.append(OUTLINE_CUSTOM_PROMPT_WARNING)
    elif prompt_id and stage in {'brief','draft','edit'} and OTHER_MATERIAL_WARNING not in warnings:
        warnings.append(OTHER_MATERIAL_WARNING)
    return _finish_context(repo,story,scene,stage,settings,sections,refs,fragments,system,warnings,accepted_prose_ids,memory_metrics,memory_provenance,accepted_memory_ids,memory_selector,memory_narrower)


def stage_system_text(repo,story,scene,stage,settings,fragments: dict,refs: list) -> str:
    """The system text of a stage request as the model receives it; MCP-BRIDGE package 3 hands the same text to a chat.
    Mutates `fragments` (`output_content_format`) and `refs` (the custom prompt version) as the request build does."""
    outline=stage=='draft' and fragments.get('draft_variant')=='outline'
    # SCENE-OUTLINE: the outline is always the built-in prompt; a custom writer prompt is a prose contract.
    ref=None if stage=='rewrite' or outline else validate_role_prompt(repo,story.id,stage,settings)
    if outline:
        from .outline_beats import beat_instruction
        system=default_prompt('outliner',story.language)+'\n\n'+beat_instruction(scene.target_words,story.language)
    elif ref:
        system=repo.read_text(ref.id)
        refs.append(ref.id)
        if stage=='brief':
            # The WritersBrief wire (strict schema) requires `introduced`; custom prompts may predate it.
            from ..prompt_contracts import brief_introduced_contract
            system+='\n\n'+brief_introduced_contract(story.language)
    else:
        if stage=='rewrite':
            from ..language import load_prompt
            system=load_prompt('assisted_writer_v1',story.language)
        else:system=role_prompt(stage,settings,story.language)
    if stage in {'draft','edit','rewrite'}:
        source_id=fragments.get('copyedit_draft_id') or fragments.get('rewrite_source_id')
        content_format='markdown' if stage=='draft' else repo.get_version(source_id).content_format if source_id else 'plain'
        fragments['output_content_format']=content_format
        if content_format=='markdown' and not outline:  # the preservation note forbids headings and speaks of prose
            from ..prompt_contracts import markdown_preservation
            system+='\n\n'+markdown_preservation(story.language)
    from ..rating.instructions import rating_instructions
    if stage in {'draft','edit','rewrite'} and scene is not None:
        # STORY-LANGUAGE-S03: a scene whose prose language differs from the story gets one sentence, before the rating block.
        directive=prose_language_directive(story,scene)
        if directive:system+='\n\n'+directive
    if stage=='edit' and scene is not None:
        # EDITOR-NAME-SPELLING: every edit mode and a custom prompt; user_text of patches/diff stays the draft alone.
        from ..characters.context import name_spelling_section
        spelling=name_spelling_section(repo,story,scene)
        if spelling:system+='\n\n'+spelling
    rating_text=rating_instructions(repo,story,scene,stage,settings)
    if rating_text:system+='\n\n'+rating_text
    return system


def _finish_context(repo,story,scene,stage,settings,sections,refs,fragments,system,warnings,accepted_prose_ids,memory_metrics,memory_provenance,accepted_memory_ids,memory_selector,memory_narrower):
    from ..providers.requests import generation_request
    from ..token_budget.service import token_estimate
    from .context_metrics import request_breakdown
    limit=settings.context_tokens-settings.max_output_tokens
    def measure(parts):
        user='\n\n'.join(parts)
        api_request=generation_request(stage,settings,system,user,fragments or {})
        prediction=token_estimate(repo,settings.provider.provider,settings.provider.base_url,api_request)
        return user,len(system)+len(user),api_request,prediction
    fits=lambda result:result[3]['input_tokens']<=limit and result[1]<=settings.max_input_chars
    measured=measure(sections)
    memory_metrics=dict(memory_metrics or {})
    if not fits(measured) and memory_selector is not None:
        # MEMORY-SELECT: only an overflowing request is selected; a fitting one stays byte-identical (S01).
        selected=_select_memory_section(memory_selector,sections,measured,measure,fits,settings)
        if selected and selected[0]=='minimal':
            minimal=selected[1]
            raise ContextOverflow(minimal[3]['input_tokens'],limit,minimal[1],memory_metrics.get('projection_chars',0),
                request_breakdown(minimal[2],selected[2],stage,minimal[3],settings),max_input_chars=settings.max_input_chars,minimal_memory=True)
        if selected:
            sections,selection,steps,measured=selected
            total=sum(selection.layers.values())+sum(selection.dropped.values())
            memory_metrics.update({'projection_version':SUMMARY_PROJECTION if selection.summaries else SELECTED_PROJECTION,'projection_chars':len(selection.text),
                'selection':{'layers':selection.layers,'dropped':selection.dropped,'selected_claim_ids':list(selection.selected_claim_ids),
                    'timeline_note':selection.timeline_note,'char_budget':selection.char_budget,'steps':steps}})
            if selection.summaries:
                # MEMORY-SUMMARY: the request depends on the summary versions it shows.
                memory_metrics['selection']['summaries']=[{'block_key':key,'version_id':id} for key,id in selection.summaries]
                refs.extend(id for _,id in selection.summaries)
            warnings.append(MEMORY_SELECTED_WARNING.format(shown=len(selection.selected_claim_ids),total=total))
            warnings.extend(selection.warnings)
    if not fits(measured) and memory_narrower is not None:
        # MEMORY-SELECT-S07: one narrowed memory-stage catalog with matching schema bounds; no search, no further cuts.
        sections,updates,metrics,warning=memory_narrower()
        fragments.update(updates);memory_metrics.update(metrics);warnings.append(warning)
        measured=measure(sections)
    user,chars,api_request,prediction=measured
    estimate=prediction['input_tokens']
    breakdown=request_breakdown(api_request,sections,stage,prediction,settings)
    if not fits(measured):
        raise ContextOverflow(estimate,limit,chars,memory_metrics.get('projection_chars',memory_metrics.get('catalog_chars',0)),breakdown,max_input_chars=settings.max_input_chars)
    from ..storage.context_view import version_and_stale
    # PERF-001: kind and stale only, so no deep copy (the stale call order is the one of get_version).
    accepted_stale=[id for id in dict.fromkeys(accepted_prose_ids) if id in refs and (pair:=version_and_stale(repo,id))[1] and pair[0].kind in {'edited','manual'}]
    # PERF-001: one dependency snapshot serves the fingerprint and the context (it was built twice, identically).
    snapshot=build_dependency_snapshot(repo,scene.id if scene else None,stage,settings,refs)
    fingerprint=hashlib.sha256(json.dumps({'system':system,'user':user,'settings':settings.model_dump(exclude={'low_rating_variant','edit_pass_limit'}),'refs':refs,'accepted_stale_prose_ids':accepted_stale,'order':snapshot.scene_order},ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    from ..dependency_models import MemoryReuseApproval
    snapshot.memory_provenance=[MemoryReuseApproval.model_validate(p) for p in memory_provenance]
    snapshot.accepted_stale_memory_ids=list(accepted_memory_ids)
    if 'selection' in memory_metrics and scene:
        # MEMORY-SELECT-S08 (I8): author marks stale only versions whose request was built with selection.
        from ..dependency_models import DependencySelector
        # Computed here, not via memory_selector: a rewrite re-enters make_context with the base metrics and no selector.
        from ..memory.kinds import kind_overrides
        snapshot.selectors.append(DependencySelector(kind='scene',owner_id=scene.id,field='memory_kind_overrides',expected=kind_overrides(repo,scene.id)))
        used=memory_metrics['selection'].get('summaries')
        if used:
            # MEMORY-SUMMARY: a new head of a used block makes this text stale even when the old version is not.
            snapshot.selectors.append(DependencySelector(kind='story',owner_id=story.id,field='timeline_summary_heads',
                expected={item['block_key']:item['version_id'] for item in used}))
    if scene and ('selection' in memory_metrics or 'narrow' in memory_metrics):
        # MEMORY-ENTITIES-S07 (Р8): the overlay stales only versions built with selection or a narrowed catalog; computed here
        # for the same reason as memory_kind_overrides (a rewrite re-enters make_context with the base metrics).
        from ..dependency_models import DependencySelector
        from ..storage.memory_entities import entities_value
        snapshot.selectors.append(DependencySelector(kind='scene',owner_id=scene.id,field='memory_entities',
            expected=entities_value(repo if hasattr(repo,'peek_scene') else repo.context_view(story.id),scene.id)))
    if memory_provenance:
        fingerprint=hashlib.sha256((fingerprint+snapshot.model_dump_json()).encode()).hexdigest()
    head={'brief':'brief','draft':'draft','edit':'prose','memory':'memory','rewrite':'draft'}.get(stage)
    target=TargetCAS(scene_id=scene.id,head=head,version_id=scene.heads.get(head),head_revision=scene.head_revisions.get(head,0)) if scene and head else None
    return ContextBundle(context_breakdown=breakdown,api_request=api_request,token_estimate=prediction,estimate_method=prediction['method'],dependency_snapshot=snapshot,target_cas=target,story_id=story.id,scene_id=scene.id if scene else None,stage=stage,scene_revision=scene.revision if scene else None,story_revision=story.revision,settings=settings,system_text=system,user_text=user,input_refs=list(dict.fromkeys(refs)),accepted_stale_prose_ids=accepted_stale,fingerprint=fingerprint,estimated_tokens=estimate,fragments=fragments or {},memory_metrics=memory_metrics,context_warnings=list(dict.fromkeys(warnings)))


def memory_projection(repo,story,scene,scenes,language,past=None,place_details=False):
    """Memory of the preceding scenes as the writing stages see it (shared by build_context and MCP-BRIDGE writing-context).
    `past` is an already read previous journal (the auditor reads it without the freshness checks of journal_before).
    `place_details` (LOCATION-DETAILS; only the request and MCP pass it, never the auditor): the details shown under the scene's
    places leave the projection and come back as projection.place_details."""
    if past is None:past=journal_before(repo,scene.id)
    raw_past=past
    from ..memory.story_time import flashback_mode, is_flashback
    flashback=is_flashback(scene)
    if flashback and flashback_mode(story,scenes)=='simple':
        # STORY-TIME: a short-prose flashback receives no memory at all.
        return past,{},set(),set(),[],{},MemoryProjection('',{'projection_version':'flashback-none','projection_chars':0})
    if flashback:
        from ..memory.flashbacks import present_only_journal
        past=present_only_journal(past)
    from ..memory.forwarding import hidden_before,forwarded_before
    from ..book.protagonists import scene_tracked
    from ..characters.models import load_characters
    scene_numbers={s.id:s.position+1 for s in previous_scenes(story,scenes,scene)}
    cards=load_characters(repo.read_text(story.characters_version_id)) if story.characters_version_id else []
    from ..memory.series_start import source_number
    from ..storage.context_view import version_and_stale
    # PERF-001: source_number reads kind and scene_id only.
    source_numbers={id:source_number(version_and_stale(repo,id)[0],scene_numbers) for id in past.source_prose_ids}
    hidden,forwarded=hidden_before(repo,scene.id),forwarded_before(repo,scene.id)
    from ..characters.names import scene_names
    tracked=[] if flashback else scene_tracked(story,cards,scenes,scene);names=scene_names(cards,scenes,scene)  # CHARACTER-NAMES
    from ..memory.story_time import day_key
    # CONTEXT-002-S07: days of the source scenes date the clothing worn earlier the same day.
    details=None
    if place_details:
        from ..storage.locations import scene_cards,view_locations
        if scene_cards(view_locations(repo),scene.location_ids):
            from ..storage.location_details import scene_place_details
            details=scene_place_details(repo if hasattr(repo,'peek_scene') else repo.context_view(story.id),story,scene,scenes,raw_past,language)
    projection=project_memory(past,scene.character_ids,source_numbers,hidden_claim_ids=hidden,forwarded_claim_ids=forwarded,tracked=tracked,names=names,language=language,
        scene_day=day_key(scene),source_days=source_days(story,scenes,scene),place=scene_place(repo,scene),
        exclude_claim_ids=details.claim_ids if details else frozenset())
    if details:
        metrics=details.metrics()
        projection=MemoryProjection(projection.text,{**projection.metrics,'place_details':metrics} if metrics else projection.metrics,details)
    return past,source_numbers,hidden,forwarded,tracked,names,projection


def scene_place(repo,scene):
    """MEMORY-LOCATIONS: the scene's location neighbourhood (ids of its places, ancestors, descendants and merged cards)."""
    from ..storage.locations import scene_neighbourhood, view_locations
    return frozenset(scene_neighbourhood(view_locations(repo),scene.location_ids)) if scene.location_ids else frozenset()


def story_match_names(repo,story,scenes,scene):
    """CHARACTER-NAMES: every name of each card available in the scene, for finding mentions in memory text."""
    from ..characters.models import load_characters
    from ..characters.names import scene_match_names
    cards=load_characters(repo.read_text(story.characters_version_id)) if story.characters_version_id else []
    return scene_match_names(cards,scenes,scene)


def source_days(story,scenes,scene):
    from ..memory.story_time import day_key
    return {s.position+1:day_key(s) for s in previous_scenes(story,scenes,scene)}


def writer_day_change(scene,scenes,tracked,names,language,story=None):
    """«ЗМІНИВСЯ ДЕНЬ» for the writing stages: tracked characters in the scene's cast whose day differs from their last scene
    (the same day_change as the memory stage); None when there is none."""
    from ..memory.story_time import comparison_scene, day_change, day_key, day_label, is_flashback
    if is_flashback(scene):return None
    notes=[label('writer_day_changed',language,before=day_label(day_key(comparison_scene(scenes,scene,cid,story)),language),
        after=day_label(day_key(scene),language),name=names.get(cid) or label('memory_protagonist',language))
        for cid in tracked if cid in scene.character_ids and day_change(scenes,scene,cid,story)]
    return '\n\n'.join(notes) or None


STALE_CONTEXT='Контекст містить застарілий матеріал; потрібне оновлення'
# VALID-LINKS: a head refused because its incoming link does not hold names its scene and what the author can do.
# One full sentence per case with only the title as {p0}, so the UI catalog translates the whole text.
STALE_LINK={
    ('brief','unchecked'):'Сцена «{p0}»: завдання не перевірено проти плану й пам’яті попередньої сцени — затвердьте завдання або оновіть його',
    ('prose','unchecked'):'Сцена «{p0}»: прозу не перевірено — затвердьте відповідність завданню або прийміть прозу як авторську',
    ('memory','unchecked'):'Сцена «{p0}»: пам’ять не перевірено проти прози — затвердьте пам’ять або оновіть її',
    'discrepancy':'Сцена «{p0}»: у зв’язках знайдено розбіжність — перегляньте її перед запуском',
    'unavailable':'Сцена «{p0}»: немає пам’яті попередньої сцени — спершу оновіть її',
    # MEMORY-CARRY: the memory head of a scene the carry has not reached, or could not carry.
    ('memory','carry_pending'):'Сцена «{p0}»: пам’ять переноситься на нову пам’ять попередньої сцени — дочекайтеся завершення переносу',
    ('memory','carry_failed'):'Сцена «{p0}»: пам’ять не вдалося перенести на нову пам’ять попередньої сцени — створіть нову пам’ять цієї сцени',
}


def stale_material_message(view,ref) -> str:
    """The refusal text for a stale material: the scene and action when the head is stale only because its link does not
    hold (snapshots.freshness reasons link_*), the general text otherwise."""
    if not ref.complete or not ref.scene_id or not hasattr(view,'freshness_cache'):
        return STALE_CONTEXT
    from ..storage.snapshots import freshness, HEAD_LINK
    reasons={reason.reason for reason in freshness(view,ref.id).reasons}
    if not reasons or not all(reason.startswith('link_') for reason in reasons):
        return STALE_CONTEXT
    status=next(s for s in ('discrepancy','unavailable','unchecked') if 'link_'+s in reasons)
    text=None
    if status=='unavailable' and HEAD_LINK.get(ref.kind)=='memory':
        from ..storage.links import link_state
        text=STALE_LINK.get(('memory',link_state(view,ref.scene_id,'memory').reason))
    text=text or STALE_LINK.get(status) or STALE_LINK.get((HEAD_LINK.get(ref.kind),status))
    if text is None:
        return STALE_CONTEXT
    return text.replace('{p0}',view.get_scene(ref.scene_id).title)


def _refuse_outline(repo,version_id):
    """SCENE-OUTLINE-S04: an outline never goes to the editor, by any edit mode or the chat's stage task."""
    from ..storage.outline import OUTLINE_NOT_PROSE,is_outline
    if is_outline(repo.get_version(version_id)):raise ValueError(OUTLINE_NOT_PROSE)


def build_context(repo,scene_id: str,stage: str,settings: RoleSettings,*,editor_source_id: str | None=None,memory_approval: str | None=None,view=None,draft_variant: str | None=None) -> ContextBundle:
    if memory_approval is not None and stage!='memory':
        raise ValueError('Підтвердження пам’яті дозволено лише для її оновлення')
    outline=draft_variant=='outline'
    if outline and stage!='draft':
        raise ValueError('Конспект пишеться лише етапом чернетки')
    if stage not in {'brief','draft','edit','memory','rewrite'}:
        raise ValueError('Невідомий етап сцени')
    if view is not None:
        repo=view
        scene=repo.get_scene(scene_id)
    else:
        scene=repo.get_scene(scene_id)
        if hasattr(repo, 'context_view'):
            repo=repo.context_view(scene.story_id)
            scene=repo.get_scene(scene_id)
    story=repo.get_story(scene.story_id)
    # MODEL-001: route before the memory and context budgets below are computed from the settings.
    if stage in WRITER_STAGES:settings=settings_for(settings,'writer',story,scene)
    if stage=='edit':
        from .outline_edit import editor_settings_for
        settings=editor_settings_for(scene,settings)  # SCENE-OUTLINE-S06: the edit branch below depends on edit_mode
    from ..characters.context import validate_scene_participants
    validate_scene_participants(repo,story,scene)
    scenes=repo.list_scenes(story.id)
    refs=[]
    language=story.language
    sections=[label('scene_header',language,number=scene.position+1,total=len(scenes),title=scene.title,words=scene.target_words)]
    def add(label,id):
        ref=repo.get_version(id)
        if (ref.stale and not (stage=='memory' and ref.kind in {'edited','manual'}) and not (stage=='rewrite' and id==editor_source_id)) or not ref.complete:
            raise ValueError(stale_material_message(repo,ref))
        refs.append(id)
        sections.append(f'{label} [version_id={id}]\n'+repo.read_text(id))
    if stage=='memory':
        from ..memory.reuse import memory_for_update, provenance_warnings
        past,approval,provenance=memory_for_update(repo,scene.id,memory_approval)
        reuse={'memory_provenance':provenance,'accepted_memory_ids':[approval['memory_id']] if approval else [],'context_warnings':provenance_warnings(provenance)}
        previous=previous_scenes(story,scenes,scene)
        prose_id=scene.heads.get('prose')
        if not prose_id:raise ValueError('Спершу виберіть завершену прозу')
        if repo.get_version(prose_id).kind not in {'edited','manual'}:
            raise ValueError('Пам’ять може спиратися лише на вибрану прозу')
        refs.extend(past.source_prose_ids)
        from ..memory.previous import previous_memory
        before=previous_memory(repo,scene)
        if before.memory_id and before.memory_id not in refs:refs.append(before.memory_id)
        expected=past.source_prose_ids+[prose_id]
        from .evidence import render_fragments
        from ..characters.models import load_characters
        from ..book.protagonists import scene_tracked
        from ..memory.story_time import comparison_scene, day_change, day_key, day_label
        from ..memory.wire_v4 import schema_bounds_v4
        add(label('current_prose',language),prose_id)
        # The built-in prompt answers in wire v5, a custom /4 prompt in v4; /2 and /3 contracts are rejected before any request.
        wire=memory_wire_version(validate_role_prompt(repo,story.id,'memory',settings))
        cards=load_characters(repo.read_text(story.characters_version_id)) if story.characters_version_id else []
        everyone=scene_tracked(story,cards,scenes,scene)
        from ..memory.story_time import flashback_mode, is_flashback
        # STORY-TIME: a flashback decides no core and sees no day change; in short prose it gets no catalog either.
        # SERIES-BIBLE: a world bible scene uses the facts-only bounds of a flashback with its own limit.
        bible=bool(story.series_bible)
        flashback=is_flashback(scene) or bible
        simple=flashback and not bible and flashback_mode(story,scenes)=='simple'
        tracked=[] if flashback else [cid for cid in everyone if cid in scene.character_ids]
        changed={cid:day_change(scenes,scene,cid,story) for cid in tracked}
        from ..characters.names import scene_names,scene_match_names
        # CHARACTER-NAMES: the catalog shows the current name; narrowing finds mentions of every name available here.
        names=scene_names(cards,scenes,scene);match_names=scene_match_names(cards,scenes,scene)
        prose_text=repo.read_text(prose_id)
        dump=lambda value:json.dumps(value,ensure_ascii=False,separators=(',',':'))
        from ..storage.locations import scene_cards, view_locations
        # MEMORY-LOCATIONS-S04: the scene's places and their ancestors; nothing at all for a scene without locations.
        location_cards=view_locations(repo);places=scene_cards(location_cards,scene.location_ids)
        # LOCATION-DETAILS: the setting instruction rides on the header line, not for flashbacks and bible scenes.
        v5='_v5' if wire==5 else ''  # wire v5 names entity_ids; a custom /4 prompt keeps the v4 field names
        place_head=label('allowed_location_ids'+v5,language)+('' if flashback else ' '+label('place_setting_rule'+v5,language))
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
                if changed[cid]:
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
                {id:source_number(repo.get_version(id),numbers) for id in past.source_prose_ids},lineage_numbers(story,scenes,scene),
                place=scene_place(repo,scene),entities=entity_resolver(repo if hasattr(repo,'peek_scene') else repo.context_view(story.id),story))
            small,_,small_bounds,small_sections=catalog_sections(set(narrow.keep))
            return (small_sections,{'memory_schema_bounds':json.dumps(small_bounds,ensure_ascii=False)},
                {'projection_version':f'{CATALOG_PROJECTION}-narrow','catalog_chars':len(small),
                 'narrow':{'hidden':narrow.hidden,'mutable_shown':narrow.mutable_shown,'immutable_shown':narrow.immutable_shown}},
                CATALOG_NARROWED_WARNING.format(hidden=narrow.hidden))
        return make_context(repo,story,scene,stage,settings,sections,refs,{'previous_memory':past.model_dump_json(),'expected_source_prose_ids':json.dumps(expected),
            'memory_allowed_character_ids':json.dumps(scene.character_ids),'memory_wire_version':str(wire),
            'memory_schema_bounds':json.dumps(bounds,ensure_ascii=False),'memory_tracked':json.dumps(tracked,ensure_ascii=False)},accepted_prose_ids=expected,**reuse,
            memory_metrics={'projection_version':CATALOG_PROJECTION,'journal_chars':len(past.model_dump_json()),'catalog_chars':len(catalog),'event_count':len(past.events)},
            memory_narrower=None if simple else narrower)
    if stage=='edit' and settings.edit_mode in {'patches','diff'}:
        from .evidence import render_fragments
        draft_id=editor_source_id or scene.heads.get('draft')
        if not draft_id:raise ValueError('Спершу створіть чернетку')
        _refuse_outline(repo,draft_id)
        add(label('draft',language),draft_id)
        sections=[repo.read_text(draft_id)] if settings.edit_mode=='diff' else [label('draft_fragments',language,id=draft_id)+'\n'+render_fragments(repo.read_text(draft_id))]
        return make_context(repo,story,scene,stage,settings,sections,refs,{'copyedit_draft_id':draft_id})
    profile=default_style_profile(story.language)
    warnings=[]
    if story.style_version_id:
        add(label('style',language),story.style_version_id)
        profile=StyleProfile.model_validate_json(repo.read_text(story.style_version_id))
        if profile.ending_goal.strip() or profile.tone_sample.strip():
            # Both go in their own sections (CONTEXT-005, STYLE-SAMPLE-001); a profile without them keeps its text as saved.
            sections[-1]=label('style',language)+f' [version_id={story.style_version_id}]\n'+profile.model_dump_json(exclude={'ending_goal','tone_sample'})
        if profile.tone_sample.strip() and stage in {'draft','rewrite','edit'} and not outline:  # SCENE-OUTLINE: an outline is not prose
            # STYLE-SAMPLE-001: only the stages that write prose hear the voice; edit here is the full rewrite (patches/diff returned above).
            sections.append(label('tone_sample',language)+'\n'+profile.tone_sample)
    # SCENE-NARRATOR: right after the style it replaces point_of_view of; nothing at all without an override.
    from ..narration import narrator_section
    from ..characters.models import load_characters
    narrator_text,narrator_warnings=narrator_section(scene,load_characters(repo.read_text(story.characters_version_id)) if story.characters_version_id else [],language,scenes)
    if narrator_text:sections.append(narrator_text)
    warnings.extend(narrator_warnings)
    if story.canon_version_id:
        add(label('canon',language),story.canon_version_id)
        warnings.append(OTHER_MATERIAL_WARNING)
    character_text,character_warnings,character_refs=character_material(repo,story,scene)
    if character_text:sections.append(character_text)
    from ..storage.locations import shown_locations, view_locations
    # MEMORY-LOCATIONS-S06: author descriptions of the scene's places for the planner and the writer (never memory).
    shown=shown_locations(view_locations(repo),scene.location_ids)
    locations_index=len(sections)
    if shown:sections.append('')  # LOCATION-DETAILS: written after the projection, which decides which details stand here
    warnings.extend(character_warnings);refs.extend(character_refs)
    from ..characters.acquaintance import acquaintance_material
    acquaintance_text,acquaintance_warnings=acquaintance_material(repo,story,scene,stage)
    if acquaintance_text:sections.append(acquaintance_text)
    warnings.extend(acquaintance_warnings)
    source_plan=repo.active_source(story.id,'source_plan')
    if source_plan:
        text=repo.read_text(source_plan.id)
        from ..plan_sections import split_plan
        preamble=split_plan(text)[0].strip()
        if preamble:
            warnings.append(OTHER_MATERIAL_WARNING)
            refs.append(source_plan.id)
            sections.append(label('global_notes',language)+f' [version_id={source_plan.id}]\n'+preamble)
    # Author plans are explicitly future intentions, never evidence of completed events.
    future_plans=0
    for item in selected_plan_scenes(scenes,scene,settings):
        future_plans+=item.position>scene.position
        if item.heads.get('plan'):
            add(label('future_plan',language,number=item.position+1),item.heads['plan'])
        else:
            sections.append(label('future_plan',language,number=item.position+1)+f'\n{item.beats}')
    count=horizon_future_count(settings)
    if count is not None:
        warnings.append(HORIZON_LIMIT_WARNING)
        sections.append(horizon_instructions(scene,len(scenes),language))
        if count==0 and not profile.ending_goal.strip():
            warnings.append(MISSING_ENDING_WARNING)
    if profile.ending_goal.strip():
        sections.append(label('ending_goal',language)+'\n'+profile.ending_goal)
        if count is None:sections.append(horizon_instructions(scene,len(scenes),language))
    elif count is None and future_plans:
        # CONTEXT-005-S06 (#231): the «all» horizon shows later plans too, so the request still limits the scene to its own beats.
        sections.append(horizon_instructions(scene,len(scenes),language))
    if stage in {'brief','draft','edit','rewrite'}:
        from ..memory.future import future_section
        future=future_section(repo,story,scene,language,settings.max_input_chars//8)  # SERIES-S10
        if future:sections.append(future)
    from ..memory.reuse import provenance_before, provenance_warnings
    inherited_provenance=provenance_before(repo,scene.id)
    warnings.extend(provenance_warnings(inherited_provenance))
    past,source_numbers,hidden,forwarded,tracked,names,projection=memory_projection(repo,story,scene,scenes,language,place_details=True)
    place_details=projection.place_details or SceneDetails.EMPTY
    if shown:
        from ..storage.locations import scene_cards
        cards=view_locations(repo)
        rows=[(id,cards[id].path,cards[id].description) for id in scene_cards(cards,scene.location_ids)]
        sections[locations_index]=label('scene_locations',language)+'\n'+'\n'.join(location_lines(rows,place_details,language))
    memory_header=label('memory_header',language)+'\n'
    memory_index=len(sections)
    no_memory=projection.metrics.get('projection_version')=='flashback-none'
    if not no_memory:sections.append(memory_header+projection.text)
    # A section of its own after the memory: MEMORY-SELECT replaces only sections[memory_index].
    day_note=writer_day_change(scene,scenes,tracked,names,language,story)
    if day_note:sections.append(day_note)
    # STORY-TIME «Минуле інших арок»: nothing at all without visible foreign flashbacks (the request stays the same).
    from ..memory.flashbacks import foreign_flashbacks, foreign_section
    foreign=foreign_flashbacks(repo,story,scenes,scene,language)
    foreign_text,foreign_warning=foreign_section(foreign,language)
    if foreign_text:sections.append(foreign_text)
    refs.extend(item.memory_id for item in foreign)
    if foreign_warning:warnings.append(foreign_warning)
    def selection_input():
        from ..memory.story_time import day_key
        items,_=memory_items(past,scene.character_ids,source_numbers,hidden_claim_ids=hidden,forwarded_claim_ids=forwarded,tracked=tracked,names=names,language=language,
            scene_day=day_key(scene),source_days=source_days(story,scenes,scene),place=scene_place(repo,scene),
            exclude_claim_ids=place_details.claim_ids)
        # MEMORY-ENTITIES: the overlay only on overflow (this closure runs only then); the projection filter above stays as it is.
        from ..storage.memory_entities import entity_resolver
        items=entity_resolver(repo if hasattr(repo,'peek_scene') else repo.context_view(story.id),story).items(items)
        # FTS query: the scene's own plan (already in refs) and, where it is a required input, its brief.
        query=[repo.read_text(scene.heads['plan']) if scene.heads.get('plan') else scene.beats]
        if stage in {'draft','edit'} and scene.heads.get('brief'):query.append(repo.read_text(scene.heads['brief']))
        from ..memory.summaries import usable_summaries
        summaries,stale=usable_summaries(repo,story,scenes,scene.position+1,language)
        return SelectionInput(tuple(items),scene.id,scene.position+1,tuple(scene.character_ids),tuple(tracked),names,'\n'.join(query),kinds(),
            day_key(scene),{s.position+1:day_key(s) for s in previous_scenes(story,scenes,scene)},language,tuple(summaries),tuple(stale),
            lineage_numbers(story,scenes,scene),story_match_names(repo,story,scenes,scene),scene_place(repo,scene))
    def kinds():
        from ..memory.kinds import kind_overrides
        return kind_overrides(repo if hasattr(repo,'peek_scene') else repo.context_view(story.id),scene.id)
    memory_selector=None if no_memory else MemorySelector(memory_index,memory_header,projection.text,selection_input)
    previous=previous_scenes(story,scenes,scene)
    fragments={}
    if not previous and past.source_prose_ids:
        refs.extend(past.source_prose_ids)  # SERIES: the start snapshot a first scene of a series book extends
    if previous:
        refs.extend(past.source_prose_ids)
        from ..memory.previous import previous_memory
        refs.append(previous_memory(repo,scene).memory_id)
        tail=repo.read_text(previous[-1].heads['prose'])[-profile.previous_tail_chars:] if profile.previous_tail_chars else ''
        fragments['previous_prose_tail']=tail
        sections.append(label('previous_tail',language)+'\n'+tail)
    if outline:fragments['draft_variant']='outline'
    if stage=='rewrite':
        fragments['rewrite_source_id']=editor_source_id
        add(label('rewrite_source',language),editor_source_id)
    required={'rewrite':[],'brief':[],'draft':['brief'],'edit':['brief','draft'],'memory':['prose']}[stage]
    for head in required:
        version_id=editor_source_id if stage=='edit' and head=='draft' and editor_source_id else scene.heads.get(head)
        if not version_id:
            raise ValueError('Спершу завершіть попередній етап: '+head)
        if stage=='edit' and head=='draft':
            _refuse_outline(repo,version_id)
            fragments['copyedit_draft_id']=version_id
        add(label('head_'+head,language),version_id)
    return make_context(repo,story,scene,stage,settings,sections,refs,fragments,accepted_prose_ids=past.source_prose_ids,memory_metrics=projection.metrics,context_warnings=warnings,memory_provenance=inherited_provenance,memory_selector=memory_selector)
