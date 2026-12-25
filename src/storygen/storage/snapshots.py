"""Finite selectors for actual semantic inputs, never SQL or executable expressions."""
from ..dependency_models import DependencySnapshot, DependencySelector, DependencyChange, FreshnessResult
from ..story_horizon import selected_plan_scenes, horizon_future_count
from ..book.lineage import previous_scenes
from ..rating.levels import effective_rating, from_wire, is_lower, to_wire

# Generation scopes limited by the scene's effective content rating; author text and memory are not.
RATING_SCOPES = frozenset({'brief', 'draft', 'prose_edit', 'patches', 'author_rewrite'})
# Scopes whose result is prose of the scene (STORY-LANGUAGE-S04): a brief and memory do not depend on the prose language.
PROSE_LANGUAGE_SCOPES = frozenset({'draft', 'prose_edit', 'patches', 'author_rewrite'})
# MEMORY-LOCATIONS: scopes whose memory selection uses the scene's location neighbourhood, and those whose request
# carries «ЛОКАЦІЇ СЦЕНИ». Both selectors are written only when non-empty, so snapshots of scenes without locations
# stay byte for byte the same; a missing selector is never compared.
LOCATION_SCOPES = frozenset({'memory', 'brief', 'draft', 'prose_edit', 'author_text', 'author_rewrite'})
LOCATION_CONTEXT_SCOPES = frozenset({'brief', 'draft', 'prose_edit', 'author_rewrite'})
# A snapshot saved before LOCATION-ENTRIES may carry scene/location_details or scene/location_context; they are never
# written or compared any more.


def location_selectors(view, scene, scope, select):
    from .locations import entries_value, scene_entry_rows, scene_neighbourhood, view_locations
    near=scene_neighbourhood(view_locations(view),scene.location_ids,view.location_aliases)
    if near:select('scene',scene.id,'location_neighbourhood',near)
    shown=entries_value(scene_entry_rows(view,scene)) if scope in LOCATION_CONTEXT_SCOPES else {}
    if shown:select('scene',scene.id,'location_entries',shown)  # path -> sorted [aspect, text]


def location_value(view, owner, field):
    from .locations import entries_value, scene_entry_rows, scene_neighbourhood, view_locations
    scene=view.peek_scene(owner)
    if field=='location_ids':return list(scene.location_ids)
    if field=='location_neighbourhood':return scene_neighbourhood(view_locations(view),scene.location_ids,view.location_aliases)
    return entries_value(scene_entry_rows(view,scene))


# SCENE-NARRATOR: the scopes whose request carries «ОПОВІДАЧ СЦЕНИ» (an external MCP draft adds it in _manual_snapshot).
NARRATOR_SCOPES = frozenset({'brief', 'draft', 'prose_edit', 'author_rewrite'})


def build_dependency_snapshot(
    view,
    scene_id: str | None,
    stage: str,
    settings,
    input_refs: list[str],
    journal=None,
) -> DependencySnapshot:
    """`journal`: the previous memory the request was built on: of the memory stage, or when the author consented to it
    (EDITOR-CARRY); without it the same-day selectors read the memory themselves."""
    story = view.get_story(view.story.id)
    scene = view.get_scene(scene_id) if scene_id else None
    scenes = view.list_scenes(story.id)
    scope = (
        'patches'
        if stage == 'edit' and settings.edit_mode in {'patches', 'diff'}
        else 'prose_edit' if stage == 'edit' else 'author_rewrite' if stage=='rewrite' else stage
    )
    selectors = []
    order = []
    def select(kind, owner, field, value):
        selectors.append(DependencySelector(kind=kind, owner_id=owner, field=field, expected=value))
    def head(item, name):
        select('head', item.id, name, item.heads.get(name))
    if scope == 'prepare':
        select('story',story.id,'characters_version_id',story.characters_version_id)
        for kind in (['source_plan'] if story.characters_version_id else ['source_plan','source_characters']):
            ref = view.active_source(story.id, kind)
            select('source', story.id, kind, ref.id if ref else None)
    elif scope == 'patches':
        head(scene, 'draft')
    elif scope == 'memory':
        if settings.memory_mode=='evidence_delta':
            select('scene',scene.id,'character_ids',scene.character_ids)
            # MEMORY-LOCATIONS: memory never selects its own plan head, so the parsed locations are its input.
            select('scene',scene.id,'location_ids',list(scene.location_ids))
            memory_core_selectors(view,story,scene,scenes,select)
            character_names_selector(view,story,scene,scenes,select)
            series_gap_selector(view,story,scene,scenes,select,journal)
        prefix = previous_scenes(story, scenes, scene) + [scene]
        order = [s.id for s in prefix]
        select('order', scene.id, 'prefix', order)
        for item in prefix:
            head(item, 'prose')
        if len(prefix) > 1:
            previous_memory_selector(view, story, scene, select, head)
    else:
        plans=selected_plan_scenes(scenes,scene,settings)
        count=horizon_future_count(settings)
        if count is None:
            order = [s.id for s in scenes]
            select('order', story.id, 'all', order)
        else:
            order=[s.id for s in previous_scenes(story,scenes,scene)]+[s.id for s in plans]
            selectors.append(
                DependencySelector(
                    kind='order',
                    owner_id=scene.id,
                    field='narrative_window',
                    expected=order,
                    future_count=count,
                )
            )
            select('story',story.id,'scene_count',len(scenes))
        for field in ['style_version_id', 'canon_version_id', 'characters_version_id']:
            select('story', story.id, field, getattr(story, field))
        if not story.characters_version_id:
            ref = view.active_source(story.id, 'source_characters')
            select('source', story.id, 'source_characters', ref.id if ref else None)
        # Absence of a global preamble is meaningful too.
        ref = view.active_source(story.id, 'source_plan')
        select('source', story.id, 'source_preamble', source_preamble(view,ref))
        for field in ['title', 'target_words', 'character_ids']:
            select('scene', scene.id, field, getattr(scene, field))
        from ..memory.forwarding import projection_policy
        select('scene',scene.id,'memory_projection_policy',projection_policy(view,scene.id))
        selected_ids={item.id for item in plans}
        previous = previous_scenes(story, scenes, scene)
        earlier_ids = {s.id for s in previous}
        for item in scenes:
            if item.id in selected_ids:
                head(item, 'plan')
                if not item.heads.get('plan'):
                    select('scene', item.id, 'beats', item.beats)
            elif item.id in earlier_ids:
                head(item, 'prose')
        if previous:
            previous_memory_selector(view, story, scene, select, head)
        for name in {'brief': [], 'draft': ['brief'], 'prose_edit': ['brief', 'draft'], 'author_text': [],'author_rewrite': []}[scope]:
            head(scene, name)
        # CONTEXT-002-S05: these stages see «ЗМІНИВСЯ ДЕНЬ», so a change of the parsed day is a change of their input.
        memory_core_selectors(view,story,scene,scenes,select)
        same_day_selectors(view,story,scene,scenes,select,selectors,journal)
    if scope in SERIES_SCOPES:
        from ..memory.series_start import scene_series_start
        start = scene_series_start(story, scenes, scene)
        # SERIES: written only for a first scene of a series book, so other snapshots stay byte for byte the same.
        if start:select('scene', scene.id, 'series_start', start)
    if scope in RATING_SCOPES:
        select('scene', scene.id, 'content_rating', to_wire(effective_rating(story, scene)))
    from ..memory.story_time import is_flashback
    if scope in FLASHBACK_SCOPES and is_flashback(scene):
        # STORY-TIME: written only for a flashback, so snapshots of a book without flashbacks stay byte for byte the same.
        select('scene', scene.id, 'flashback', True)
    if scope in BIBLE_SCOPES and getattr(story, 'series_bible', False):
        # SERIES-BIBLE: written only for a world bible, so other snapshots stay byte for byte the same.
        select('scene', scene.id, 'series_bible', True)
    if scope in FOREIGN_FLASHBACK_SCOPES:
        from ..memory.flashbacks import flashback_facts_value
        value=flashback_facts_value(view,story,scenes,scene)
        if value:select('scene', scene.id, 'flashback_facts', value)
    if scope in FUTURE_SCOPES:
        from ..memory.future import future_value
        value=future_value(view,story)
        # SERIES-S10: written only for a book with a future section, so other snapshots stay byte for byte the same.
        if value:select('scene', scene.id, 'series_future', value)
        from ..memory.series_calendar import series_moment
        dated,offset=series_moment(view,story,scenes,scene)
        # SERIES-S17: the days from the first scene of the book date every record of earlier books; written only with a
        # calendar. A snapshot without the selector stays fresh when a refresh adds the calendar.
        if dated:select('scene', scene.id, 'series_moment', offset)
    if scope in MET_SCOPES:
        from ..characters.earlier import met_value
        value=met_value(view,story,scenes,scene)
        # SERIES-S20: written only when the acquaintance block tells of an earlier book; like the moment, a version
        # without the selector stays fresh.
        if value:select('scene', scene.id, 'series_met', value)
    if scope in PROSE_LANGUAGE_SCOPES:
        from ..language import prose_language
        select('scene', scene.id, 'prose_language', prose_language(story, scene))
    if scope in NARRATOR_SCOPES:
        narrator_selector(view, story, scene, select)
    if scene is not None and scope in LOCATION_SCOPES:
        location_selectors(view, scene, scope, select)
    # PERF-001: only scalar fields of the versions are read, so no deep copy; the stale call order is the one of get_version.
    from .context_view import version_and_stale
    def ref(id):
        return version_and_stale(view, id)[0]
    def stale(id):
        return version_and_stale(view, id)[1]
    return DependencySnapshot(
        scope=scope,
        frozen_author_source_id=next((id for id in input_refs if ref(id).scene_id==scene_id and ref(id).kind=='draft'),None) if scope=='author_rewrite' else None,
        selectors=selectors,
        refs={id: ref(id).sha256 for id in dict.fromkeys(input_refs)},
        ref_baselines={
            id: view.acceptances[id].id if id in view.acceptances else None
            for id in input_refs
        },
        scene_order=order,
        accepted_stale_prose_ids=[
            id for id in input_refs
            if (scope == 'memory' or stale(id))
            and ref(id).kind in {'edited', 'manual'}
        ] if scope != 'patches' else [],
    )


# STORY-TIME: the scopes whose input depends on the scene being a flashback (memory and every writing stage).
FLASHBACK_SCOPES={'memory','brief','draft','prose_edit','author_text','author_rewrite'}
# SERIES-BIBLE: the scopes whose input depends on the book being a world bible (facts-only memory).
BIBLE_SCOPES={'memory'}
# SERIES: the scopes whose input includes the start snapshot of a series book.
SERIES_SCOPES={'memory','brief','draft','prose_edit','author_rewrite'}
# STORY-TIME: the scopes whose request carries «Минуле інших арок».
FOREIGN_FLASHBACK_SCOPES={'brief','draft','prose_edit','author_rewrite'}
# SERIES-S10: the scopes whose request carries the future section of a prequel (every scene of the book).
FUTURE_SCOPES={'brief','draft','prose_edit','author_rewrite'}
# SERIES-S20: the scopes whose request may carry the acquaintance block.
MET_SCOPES={'brief','draft','author_rewrite'}


def core_cards(view,story):
    if not story.characters_version_id:return []
    ref=view.peek_version(story.characters_version_id)  # no deep copy: planning counts them
    return parsed_cards(view,ref.id,lambda:view.read_blob(ref.relative_path,ref.sha256).decode('utf-8'))


def parsed_cards(view,version_id,raw):
    """PERF-001-S05: the cards of a version, parsed once per view; a new list of shared, read-only cards."""
    from ..characters.models import load_characters
    from .context_view import memo
    return list(memo(view,('cards',version_id),lambda:load_characters(raw())))


def view_inferred_tracked(view):
    """The inferred protagonist of the view's book (story tracked_characters), once per view; a new list."""
    from ..memory.core import tracked_characters
    from .context_view import memo
    return list(memo(view,('inferred_tracked',),lambda:tracked_characters(core_cards(view,view.story),view.peek_scenes(view.story.id))))


def view_scene_tracked(view,scene):
    """scene_tracked of a view scene over the view's own cards and scenes, once per scene; a new list."""
    from ..book.protagonists import scene_tracked
    from .context_view import memo
    return list(memo(view,('tracked',scene.id),lambda:scene_tracked(view.story,core_cards(view,view.story),view.peek_scenes(view.story.id),scene,
        inferred=view_inferred_tracked(view))))


def narrator_selector(view, story, scene, select):
    from ..narration import effective_narrator, narrator_value
    select('scene', scene.id, 'narrator', narrator_value(effective_narrator(scene, core_cards(view, story))[0]))


def memory_core_selectors(view,story,scene,scenes,select):
    from ..book.protagonists import has_explicit_protagonists, scene_tracked
    from ..memory.story_time import comparison_scene,day_key
    tracked=scene_tracked(story,core_cards(view,story),scenes,scene)
    # BOOK-LINEAGE-S04: a book without an explicit arc protagonist keeps the story selector (same snapshots as before).
    if has_explicit_protagonists(story):select('scene',scene.id,'tracked_characters',tracked)
    else:select('story',story.id,'tracked_characters',tracked)
    owners=[scene]+[item for item in (comparison_scene(scenes,scene,hero,story) for hero in tracked) if item]
    for item in dict((item.id,item) for item in owners).values():
        select('scene',item.id,'memory_day_key',day_key(item))


def character_names_value(view,story,scene,scenes,tracked=None):
    """CHARACTER-NAMES: {id: 'current, earlier…'} of the cast and tracked characters, as the memory request names them."""
    from ..book.protagonists import scene_tracked
    from ..characters.names import scene_name
    cards=core_cards(view,story)
    wanted=set(scene.character_ids)|set(scene_tracked(story,cards,scenes,scene) if tracked is None else tracked)
    active={item.id:item for item in scenes if not item.trashed_at}
    return {card.id:', '.join([current,*earlier]) for card in cards if card.id in wanted for current,earlier in [scene_name(card,active,scene)]}


def character_names_selector(view,story,scene,scenes,select):
    # The memory snapshot tracks no cards: a changed name of a character in its request must stale it. Only a scene whose
    # characters have other names gets the selector, so stories without markers keep their snapshots and fingerprints
    # (a snapshot taken without it stays fresh when a marker is added later).
    value=character_names_value(view,story,scene,scenes)
    plain={card.id:card.name for card in core_cards(view,story)}
    if any(names!=plain.get(id) for id,names in value.items()):
        select('scene',scene.id,'character_names',value)


def series_gap_selector(view,story,scene,scenes,select,journal):
    """#707: the memory request tells how long ago an earlier book ended, so the moment of the scene is its input. Written
    only with that section, so other snapshots stay byte for byte the same; `journal`: the memory the request extends."""
    from ..memory.series_calendar import series_gap, series_moment
    from ..memory.story_time import is_flashback
    if journal is None or is_flashback(scene) or story.series_bible:return
    from ..book.protagonists import scene_tracked
    if any(series_gap(view,story,scenes,scene,hero,journal) for hero in scene_tracked(story,core_cards(view,story),scenes,scene)):
        select('scene',scene.id,'series_moment',series_moment(view,story,scenes,scene)[1])


def same_day_selectors(view,story,scene,scenes,select,selectors,journal=None):
    """CONTEXT-002-S08: the day of each scene that set a clothing value of a tracked character dates the «earlier this day»
    hint, so a change of that day is a change of the writing input. Snapshots taken before carry none and stay fresh."""
    from ..book.lineage import previous_scenes
    from ..book.protagonists import scene_tracked
    from ..memory.service import journal_before
    from ..memory.projection import same_day_source_ids
    from ..memory.story_time import day_key, is_flashback
    if is_flashback(scene):return
    earlier={s.id:s for s in previous_scenes(story,scenes,scene)}
    if not earlier:return
    tracked=scene_tracked(story,core_cards(view,story),scenes,scene)
    if not tracked:return
    if journal is None:
        try:journal=journal_before(view,scene.id)
        except ValueError:return  # memory awaiting confirmation: the writing context has no core to date either
    have={s.owner_id for s in selectors if s.kind=='scene' and s.field=='memory_day_key'}
    for id in same_day_source_ids(journal,tracked):
        owner=earlier.get(view.get_version(id).scene_id)
        if owner and owner.id not in have:
            have.add(owner.id);select('scene',owner.id,'memory_day_key',day_key(owner))


def previous_memory_selector(view, story, scene, select, head):
    """The selector of the memory a scene extends: the memory head of its one head scene, or for a scene after a merge
    point story/memory_merge_heads of its key (MEMORY-MERGE). Returns the version id (or None)."""
    from ..memory.previous import previous_memory
    before = previous_memory(view, scene, require=False)
    if before.merge_key:
        select('story', story.id, 'memory_merge_heads', {before.merge_key: before.memory_id or ''})
    elif before.ancestors:
        head(before.ancestors[-1], 'memory')
    return before.memory_id


def selector_value(view, selector: DependencySelector):
    kind, owner, field = selector.kind, selector.owner_id, selector.field
    if kind=='scene' and field=='memory_day_key':
        from ..memory.story_time import day_key
        return day_key(view.peek_scene(owner))
    if kind=='story' and owner==view.story.id and field=='tracked_characters':
        view.peek_story(owner)
        return view_inferred_tracked(view)
    if kind=='scene' and field=='tracked_characters':
        scene=view.peek_scene(owner)
        view.peek_story(scene.story_id)
        return view_scene_tracked(view,scene)
    if kind=='scene' and field=='memory_projection_policy':
        from ..memory.forwarding import projection_policy
        return projection_policy(view,owner)
    if kind=='story' and owner==view.story.id and field in {'timeline_summary_heads','memory_merge_heads'}:
        heads=getattr(view.peek_story(owner),field)
        return {key:heads.get(key,'') for key in sorted(selector.expected or {})}
    if kind=='scene' and field=='memory_kind_overrides':
        from ..memory.kinds import kind_overrides
        return kind_overrides(view,owner)
    if kind=='scene' and field=='memory_entities':
        from .memory_entities import entities_value
        return entities_value(view,owner)
    if kind=='scene' and field=='flashback':
        from ..memory.story_time import is_flashback
        return is_flashback(view.peek_scene(owner))
    if kind=='scene' and field=='series_bible':
        return bool(view.peek_story(view.story.id).series_bible)
    if kind=='scene' and field=='flashback_facts':
        from ..memory.flashbacks import flashback_facts_value
        return flashback_facts_value(view,view.peek_story(view.story.id),view.peek_scenes(view.story.id),view.peek_scene(owner))
    if kind=='scene' and field=='series_future':
        from ..memory.future import future_value
        return future_value(view,view.peek_story(view.story.id))
    if kind=='scene' and field=='series_moment':
        from ..memory.series_calendar import series_moment
        return series_moment(view,view.peek_story(view.story.id),view.peek_scenes(view.story.id),view.peek_scene(owner))[1]
    if kind=='scene' and field=='series_met':
        from ..characters.earlier import met_value
        return met_value(view,view.peek_story(view.story.id),view.peek_scenes(view.story.id),view.peek_scene(owner))
    if kind=='scene' and field=='series_start':
        from ..memory.series_start import scene_series_start
        return scene_series_start(view.peek_story(view.story.id), view.peek_scenes(view.story.id), view.peek_scene(owner))
    if kind=='scene' and field=='character_names':
        from .context_view import memo
        story=view.peek_story(view.story.id);scene=view.peek_scene(owner)
        # PERF-001-S05: the view's own story, cards and scenes; once per scene.
        return dict(memo(view,('character_names',owner),lambda:character_names_value(view,story,scene,view.peek_scenes(story.id),
            tracked=view_scene_tracked(view,scene))))
    if kind=='scene' and field=='narrator':
        from ..narration import effective_narrator, narrator_value
        return narrator_value(effective_narrator(view.peek_scene(owner), core_cards(view, view.peek_story(view.story.id)))[0])
    if kind=='scene' and field in {'location_ids','location_neighbourhood','location_entries'}:
        return location_value(view, owner, field)
    if kind=='scene' and field=='prose_language':
        from ..language import prose_language
        return prose_language(view.peek_story(view.story.id), view.peek_scene(owner))
    if kind=='scene' and field=='content_rating':
        return to_wire(effective_rating(view.peek_story(view.story.id), view.peek_scene(owner)))
    if kind == 'story' and owner == view.story.id and field in {
        'style_version_id',
        'canon_version_id',
        'characters_version_id'
    }:
        return getattr(view.peek_story(owner), field)
    if kind=='story' and owner==view.story.id and field=='scene_count':
        return len(view.peek_scenes(owner))
    if kind == 'scene' and field in {'title', 'target_words', 'character_ids', 'beats'}:
        value = getattr(view.peek_scene(owner), field)
        # A new list: DependencyChange.current must never alias the view's scene.
        return list(value) if isinstance(value, list) else value
    if kind == 'head' and field in {'plan', 'brief', 'draft', 'prose', 'memory'}:
        return view.peek_scene(owner).heads.get(field)
    if kind == 'source' and owner == view.story.id and field in {'source_plan', 'source_characters', 'source_preamble'}:
        ref = view.active_source(owner, 'source_plan' if field=='source_preamble' else field)
        return source_preamble(view,ref) if field=='source_preamble' else ref.id if ref else None
    if kind == 'order':
        scenes = view.peek_scenes(view.story.id)
        if field == 'all' and owner == view.story.id:
            return [s.id for s in scenes]
        if field == 'prefix':
            scene = view.peek_scene(owner)
            return [s.id for s in previous_scenes(view.peek_story(view.story.id), scenes, scene)] + [scene.id]
        if field=='narrative_window':
            scene=view.peek_scene(owner)
            future=[s for s in scenes if s.position>=scene.position][:selector.future_count+1]
            return [s.id for s in previous_scenes(view.peek_story(view.story.id), scenes, scene)]+[s.id for s in future]
    raise ValueError('Невідомий селектор залежностей')


def rating_fallback(view, snapshot: DependencySnapshot) -> tuple[bool, DependencySelector | None]:
    """Whether the snapshot's rating input comes from the story's initial rating, and that baseline selector.

    Old snapshots predate the rating, and a recorded None means the story was not rated yet: either way the story's
    first rating is their baseline, so setting it stales nothing. (True, None) means the snapshot's own rating
    selectors are dropped and no baseline exists yet (story not rated, or no owner to attach it to).
    """
    rating=[s for s in snapshot.selectors if s.field=='content_rating']
    if snapshot.scope not in RATING_SCOPES or any(s.expected is not None for s in rating):return False,None
    initial=view.peek_story(view.story.id).initial_content_rating
    owner_field=('head','draft') if snapshot.scope=='patches' else ('scene','title')
    owner=rating[0].owner_id if rating else next((s.owner_id for s in snapshot.selectors if (s.kind,s.field)==owner_field),None)
    if not owner or initial is None:return True,None
    return True,DependencySelector(kind='scene',owner_id=owner,field='content_rating',expected=to_wire(initial))


def legacy_selectors(snapshot: DependencySnapshot, selectors: list) -> list:
    """Implicit selectors of snapshots recorded before a selector existed (STORY-LANGUAGE-S04 for prose language); a retired
    selector (scene/location_details of LOCATION-DETAILS, scene/location_context) is dropped, so an old version is not made stale by it."""
    selectors=[s for s in selectors if not (s.kind=='scene' and s.field in {'location_details','location_context'})]
    if snapshot.scope in PROSE_LANGUAGE_SCOPES and not any(s.field=='prose_language' for s in selectors):
        # Snapshots from before #32 were all built for Ukrainian prose; patches record only the scene's draft head.
        owner=next((s.owner_id for s in selectors if s.kind=='scene' and s.field=='title'),None) or next(
            (s.owner_id for s in selectors if s.kind=='head' and s.field=='draft'),None)
        if owner:selectors.append(DependencySelector(kind='scene',owner_id=owner,field='prose_language',expected='uk'))
    return selectors


def snapshot_scene(selectors: list) -> str | None:
    """The scene a snapshot was built for: the owner of scene/title or of the order prefix/narrative_window selector."""
    return next((s.owner_id for s in selectors if s.kind=='scene' and s.field=='title'),None) or next(
        (s.owner_id for s in selectors if s.kind=='order' and s.field in {'prefix','narrative_window'}),None)


def current_value(view, selector: DependencySelector, owner_scene: str | None):
    """BOOK-LINEAGE-S04: the story tracked-characters selector compares with the tracked characters of the snapshot's
    own scene, so a protagonist given to a later arc stales only that arc's written scenes. The stored selector stays
    as it is (a book without explicit protagonists gets the same value and the same report as before)."""
    if selector.kind=='story' and selector.field=='tracked_characters' and owner_scene and owner_scene in getattr(view,'scenes',()):
        return selector_value(view,DependencySelector(kind='scene',owner_id=owner_scene,field='tracked_characters',expected=None))
    return selector_value(view,selector)


def language_only(result) -> bool:
    """Stale only because the scene now wants prose in another language or from another narrator (SCENE-NARRATOR-S04):
    its facts did not change."""
    return bool(result.reasons) and all(r.reason=='selector_changed' and r.selector is not None
        and r.selector.field in {'prose_language','narrator'} for r in result.reasons)


# STYLE-SAMPLE-001: the scopes with a style selector whose requests never carry the voice sample.
SAMPLE_BLIND_SCOPES = frozenset({'brief', 'evaluation'})
from ..style_sample import sample_only_change  # noqa: E402  (re-exported for storage callers)


def compare_snapshot(view, snapshot: DependencySnapshot | dict) -> list[DependencyChange]:
    snapshot = DependencySnapshot.model_validate(snapshot)
    changes = []
    selectors=list(snapshot.selectors)
    if snapshot.scope in {'brief','draft','prose_edit','author_text','author_rewrite'} and not any(s.field=='memory_projection_policy' for s in selectors):
        owner=next((s.owner_id for s in selectors if s.kind=='scene' and s.field=='title'),None)
        if owner:selectors.append(DependencySelector(kind='scene',owner_id=owner,field='memory_projection_policy',expected=[]))
    if snapshot.scope in FLASHBACK_SCOPES and not any(s.field=='flashback' for s in selectors):
        # STORY-TIME-S06: a missing flashback selector means «not a flashback»; a flag set later stales the version.
        owner=snapshot_scene(selectors)
        if owner:selectors.append(DependencySelector(kind='scene',owner_id=owner,field='flashback',expected=False))
    if snapshot.scope in BIBLE_SCOPES and not any(s.field=='series_bible' for s in selectors):
        # SERIES-BIBLE: a missing selector means «not a world bible»; the flag set later stales the memory.
        owner=snapshot_scene(selectors)
        if owner:selectors.append(DependencySelector(kind='scene',owner_id=owner,field='series_bible',expected=False))
    if snapshot.scope in FOREIGN_FLASHBACK_SCOPES and not any(s.field=='flashback_facts' for s in selectors):
        # STORY-TIME-S06: a missing selector means no visible foreign flashback; a new one stales the version.
        owner=snapshot_scene(selectors)
        if owner:selectors.append(DependencySelector(kind='scene',owner_id=owner,field='flashback_facts',expected=[]))
    if snapshot.scope in FUTURE_SCOPES and not any(s.field=='series_future' for s in selectors):
        # SERIES-S10: a missing selector means no future section; one that appears later stales the version.
        owner=snapshot_scene(selectors)
        if owner:selectors.append(DependencySelector(kind='scene',owner_id=owner,field='series_future',expected=None))
    if snapshot.scope in SERIES_SCOPES and not any(s.field=='series_start' for s in selectors):
        # SERIES: a missing selector means «no start snapshot»; one taken later stales a first scene's version.
        owner=snapshot_scene(selectors)
        if owner:selectors.append(DependencySelector(kind='scene',owner_id=owner,field='series_start',expected=None))
    selectors=legacy_selectors(snapshot,selectors)
    replace,fallback=rating_fallback(view,snapshot)
    if replace:
        selectors=[s for s in selectors if s.field!='content_rating']+([fallback] if fallback else [])
    owner_scene=snapshot_scene(selectors)
    for selector in selectors:
        try:
            current = current_value(view, selector, owner_scene)
            if selector.field=='content_rating':
                # Asymmetric: only a rating lower than expected on some axis changes the input.
                changed=is_lower(from_wire(current),from_wire(selector.expected))
            else:
                changed=current != selector.expected
            if changed and selector.kind=='head' and selector.field=='memory':
                # MEMORY-CARRY: a carried memory is the same component (same own events and digest).
                from ..memory.carry import carried_to
                changed=not carried_to(view, selector.expected, current)
            if changed and selector.field=='flashback_facts':
                from ..memory.flashbacks import same_flashback_facts
                changed=not same_flashback_facts(view, selector.expected, current)
            if (changed and selector.field=='style_version_id' and snapshot.scope in SAMPLE_BLIND_SCOPES
                    and sample_only_change(view.read_text, selector.expected, current)):
                changed=False
            if changed:
                changes.append(DependencyChange(selector=selector, expected=selector.expected, current=current, reason='selector_changed'))
        except (KeyError, ValueError):
            changes.append(DependencyChange(selector=selector, expected=selector.expected, reason='selector_unavailable'))
    foreign_memories={entry.split('|',2)[1] for s in selectors if s.field=='flashback_facts' for entry in s.expected or []}
    for id, sha in snapshot.refs.items():
        try:
            ref = view.peek_version(id)
            # Evaluated here, as get_version did, so freshness_cache holds id before the cycle check below.
            stale = view.is_stale(id)
            view.read_blob(ref.relative_path, sha)
            if ref.sha256 != sha or not ref.complete:
                raise ValueError('Пошкоджене джерело')
            source_result=view.freshness_cache.get(id)
            if source_result and any(c.reason=='dependency_cycle' for c in source_result.reasons):
                _met_cycle(view)
                changes.append(DependencyChange(version_id=id,reason='dependency_cycle'))
            if id in view.resolving:
                _met_cycle(view)
                changes.append(DependencyChange(version_id=id,reason='dependency_cycle'))
            actual_baseline=view.acceptances[id].id if id in view.acceptances else None
            if actual_baseline!=snapshot.ref_baselines.get(id):
                changes.append(DependencyChange(version_id=id,expected=snapshot.ref_baselines.get(id),current=actual_baseline,reason="source_baseline_changed"))
            approved_memory=(snapshot.scope in {'memory','prose_edit'} and ref.kind=='memory'
                             and id in snapshot.accepted_stale_memory_ids
                             and any(p.memory_id==id for p in snapshot.memory_provenance))
            frozen=(snapshot.scope=='author_rewrite' and id==snapshot.frozen_author_source_id and ref.kind=='draft'
                    and ref.story_id==view.story.id and any(s.kind=='scene' and s.owner_id==ref.scene_id and s.field=='title' for s in snapshot.selectors))
            if snapshot.scope=='author_rewrite' and id==snapshot.frozen_author_source_id and not frozen:
                raise ValueError('Невідповідне історичне джерело')
            if stale and ref.kind=='memory':
                # MEMORY-CARRY: a memory carried since is read through its carried head (Z3 of the scene).
                from ..memory.carry import carry_successor
                successor=carry_successor(view, id)
                if successor is not None:
                    stale=view.is_stale(successor)
            if stale and snapshot.scope in {'draft','author_rewrite'} and ref.kind=='memory' and ref.scene_id:
                # EDITOR-CARRY: a memory that only waits for the carry (or that the carry could not apply) is not a changed
                # input of the draft; the inputs themselves are still compared through the selectors above.
                from .links import CARRY_REASONS, link_state
                if link_state(view,ref.scene_id,'memory').reason in CARRY_REASONS:
                    stale=False
            if stale and id in foreign_memories:
                # EDITOR-CARRY: «Минуле інших арок» keeps a memory that only waits for the carry, so in every scope that
                # shows it the memory is no changed input either; the flashback_facts selector above tells a new one.
                from .links import only_waits_for_carry
                if only_waits_for_carry(view,ref.scene_id):
                    stale=False
            if stale and language_only(view.freshness_cache.get(id) or freshness(view,id)):
                # STORY-LANGUAGE-S03: the source's facts are unchanged; only its own scene must be rewritten.
                stale=False
            if snapshot.scope!='author_text' and not frozen and stale and id not in snapshot.accepted_stale_prose_ids and not approved_memory:
                changes.append(DependencyChange(version_id=id,reason='source_stale'))
        except (KeyError, ValueError, OSError):
            changes.append(DependencyChange(version_id=id, expected=sha, reason='source_unavailable'))
    return changes


def build_evaluation_snapshot(view, scene_id, case, mode):
    story = view.get_story(view.story.id)
    selectors = []
    def select(kind, owner, field, expected):
        selectors.append(DependencySelector(kind=kind, owner_id=owner, field=field, expected=expected))
    for field in ['canon_version_id', 'style_version_id', 'characters_version_id']:
        select('story', story.id, field, getattr(story, field))
    if not story.characters_version_id:
        ref = view.active_source(story.id, 'source_characters')
        select('source', story.id, 'source_characters', ref.id if ref else None)
    scenes = view.list_scenes(story.id)
    if mode == 'story':
        order = [s.id for s in scenes]
        select('order', story.id, 'all', order)
        targets = scenes
    else:
        scene = view.get_scene(scene_id)
        prefix = [s for s in scenes if s.position <= scene.position]  # reading order (evaluation; BOOK-LINEAGE exception)
        order = [s.id for s in prefix]
        select('order', scene.id, 'prefix', order)
        targets = [scene]
        if len(prefix) > 1:
            previous = prefix[-2]
            select('head', previous.id, 'prose', previous.heads.get('prose'))
    for scene in targets:
        select('scene',scene.id,'character_ids',scene.character_ids)
        for name in (
            ['plan', 'prose']
            + (['brief'] if mode != 'story' else [])
            + (['draft'] if mode == 'edit_pair' else [])
        ):
            select('head', scene.id, name, scene.heads.get(name))
    return DependencySnapshot(
        scope='evaluation',
        selectors=selectors,
        refs={d.version: view.get_version(d.version).sha256 for d in case.documents},
        ref_baselines={
            d.version: view.acceptances[d.version].id if d.version in view.acceptances else None
            for d in case.documents
        },
        scene_order=order,
    )


def resolve_freshness(view, version_id: str) -> FreshnessResult:
    return freshness(view, version_id).model_copy(deep=True)


def freshness(view, version_id: str) -> FreshnessResult:
    """Внутрішнє читання без копії: спільний об'єкт freshness_cache; не змінювати результат.

    PERF-001-S06: on a view over a shared snapshot the top-level computation runs under the snapshot lock, so
    parallel requests of one generation compute it once and take the stored result."""
    if version_id in view.freshness_cache:
        return view.freshness_cache[version_id]
    lock = getattr(view, 'shared_lock', None)
    if lock is not None and not view.resolving:
        with lock:
            if version_id in view.freshness_cache:
                return view.freshness_cache[version_id]
            return _resolve_from_sources(view, version_id)
    return _compute_freshness(view, version_id) if view.resolving else _resolve_from_sources(view, version_id)


def _snapshot_sources(view, version_id):
    """The versions compare_snapshot asks about for this version; a scene head is judged by its link, not by them."""
    ref = view.versions.get(version_id)
    if ref is None or _head_link(view, ref) is not None:
        return []
    acceptance = view.acceptances.get(version_id)
    baseline = acceptance.baseline if acceptance else ref.dependency_snapshot
    return [id for id in baseline.refs if id in view.versions and id not in view.freshness_cache] if baseline else []


def _resolve_from_sources(view, version_id):
    """Compute the sources first, deepest first, without recursion: superseded memories name each other back to the
    first scene, and following them by calls outgrows the interpreter stack in a long book (#670). A result met through
    a dependency cycle depends on where the walk starts, so with a cycle the walk stays as it was."""
    order, done, open_ids = [], set(), {version_id}
    stack = [(version_id, iter(_snapshot_sources(view, version_id)))]
    while stack:
        current, sources = stack[-1]
        source = next((id for id in sources if id not in done), None)
        if source is None:
            stack.pop()
            open_ids.discard(current)
            done.add(current)
            order.append(current)
        elif source in open_ids:
            return _compute_freshness(view, version_id)
        else:
            open_ids.add(source)
            stack.append((source, iter(_snapshot_sources(view, source))))
    for id in order[:-1]:
        try:
            _compute_freshness(view, id)
        except (KeyError, ValueError, OSError):
            pass  # e.g. its scene is in the trash: compare_snapshot meets it again and names it source_unavailable
    return _compute_freshness(view, version_id)


def _met_cycle(view):
    view.cycle_hits = getattr(view, 'cycle_hits', 0) + 1


# The kinds whose stored flag is never read as is. A series start heads no scene (None), but its flag is ignored too (#684).
HEAD_LINK={'brief':'brief','edited':'prose','manual':'prose','memory':'memory','series_start':None}


def _head_link(view, ref):
    """The link whose validity marks this version, when it is the current head of an active scene of the view's story."""
    link=HEAD_LINK.get(ref.kind)
    scenes=getattr(view,'scenes',None)
    scene=scenes.get(ref.scene_id) if link and ref.scene_id and isinstance(scenes,dict) else None
    if scene is None or scene.trashed_at or scene.heads.get(link)!=ref.id:
        return None
    return link


def _compute_freshness(view, version_id: str) -> FreshnessResult:
    if version_id in view.freshness_cache:
        return view.freshness_cache[version_id]
    if version_id in view.resolving:
        _met_cycle(view)
        return FreshnessResult(stale=True, reasons=[DependencyChange(version_id=version_id, reason='dependency_cycle')])
    ref = view.versions.get(version_id)
    if ref is None:
        return FreshnessResult(stale=True, reasons=[DependencyChange(version_id=version_id, reason='source_missing')])
    cycles_before = getattr(view, 'cycle_hits', 0)
    view.resolving.add(version_id)
    try:
        reasons = []
        if not ref.complete:
            reasons.append(DependencyChange(version_id=version_id, reason='incomplete'))
        try:
            view.read_blob(ref.relative_path, ref.sha256)
        except (ValueError, OSError):
            reasons.append(DependencyChange(version_id=version_id, reason='integrity_error'))
        acceptance=view.acceptances.get(version_id)
        baseline=acceptance.baseline if acceptance else ref.dependency_snapshot
        link=_head_link(view, ref)
        if link is not None:
            # VALID-LINKS: the current brief, prose or memory of an active scene is stale exactly when its incoming link
            # does not hold. Prose the author accepted as their own and a brief the author wrote are never stale (owner,
            # 23.11.2026): they do not block model runs, the scene stays unchecked and validation checks them.
            from .links import model_made
            authored=(link=='prose' and acceptance is not None and acceptance.action=='accept_prose') or (link=='brief' and not model_made(ref))
            if not authored:
                from .links import link_state
                status=link_state(view, ref.scene_id, link).status
                # A missing link (a scene without a brief) keeps the scene out of validation, not stale (spec 1, 3).
                if status not in {'valid','missing'}:
                    reasons.append(DependencyChange(version_id=version_id, reason='link_'+status))
        elif baseline is None:
            # A series start never changes; its replacement is the series_start selector. Older versions of the application
            # marked it stale when the cards of the book changed (#684).
            if ref.stale and ref.kind!='series_start':
                reasons.append(DependencyChange(version_id=version_id, reason='legacy_stale'))
            if ref.scene_id and ref.kind in {'brief','draft','edited','manual'}:
                from ..memory.forwarding import projection_policy
                hidden=projection_policy(view,ref.scene_id)
                expected=ref.manual_projection_policy if ref.manual_projection_policy is not None else []
                if hidden!=expected:reasons.append(DependencyChange(selector=DependencySelector(kind='scene',owner_id=ref.scene_id,field='memory_projection_policy',expected=expected),expected=expected,current=hidden,reason='selector_changed'))
        else:
            reasons.extend(compare_snapshot(view, baseline))
        result = FreshnessResult(
            stale=bool(reasons),
            reasons=reasons,
            baseline_id=acceptance.id if acceptance else ref.id if baseline else None
        )
        cache = view.freshness_cache
        if hasattr(cache, 'set_private') and (getattr(view, 'cycle_hits', 0) != cycles_before
                                              or any(r.reason == 'dependency_cycle' for r in reasons)):
            cache.set_private(version_id, result)  # depends on the order of the walk: never shared
        else:
            cache[version_id] = result
        return result
    finally:
        view.resolving.remove(version_id)


def source_preamble(view, ref):
    from ..plan_sections import split_plan
    if not ref:return None
    key=(ref.id,ref.sha256)
    if key not in view.preamble_cache:
        view.preamble_cache[key]=ref.id if split_plan(view.read_text(ref.id))[0].strip() else None
    return view.preamble_cache[key]


def build_author_baseline(view, scene_id: str) -> DependencySnapshot:
    scene=view.get_scene(scene_id)
    story=view.get_story(scene.story_id)
    selectors=[]
    refs={}
    def select(kind,owner,field,value):
        selectors.append(DependencySelector(kind=kind,owner_id=owner,field=field,expected=value))
    def include(id):
        if id:
            refs[id]=view.get_version(id).sha256
    for field in ['style_version_id','canon_version_id','characters_version_id']:
        id=getattr(story,field)
        select('story',story.id,field,id)
        include(id)
    for kind in ['source_plan','source_characters']:
        ref=view.active_source(story.id,kind)
        select('source',story.id,kind,ref.id if ref else None)
        include(ref.id if ref else None)
    scenes=view.list_scenes(story.id)
    order=[s.id for s in scenes]
    select('order',story.id,'all',order)
    for item in scenes:
        select('head',item.id,'plan',item.heads.get('plan'))
        include(item.heads.get('plan'))
        if not item.heads.get('plan'):
            select('scene',item.id,'beats',item.beats)
    for field in ['title','target_words','character_ids']:
        select('scene',scene.id,field,getattr(scene,field))
    from ..memory.forwarding import projection_policy
    select('scene',scene.id,'memory_projection_policy',projection_policy(view,scene.id))
    location_selectors(view,scene,'author_text',select)
    previous=previous_scenes(story,scenes,scene)
    for item in previous:
        id=item.heads.get('prose');select('head',item.id,'prose',id);include(id)
    if previous:
        include(previous_memory_selector(view,story,scene,select,lambda item,name:select('head',item.id,name,item.heads.get(name))))
    return DependencySnapshot(scope='author_text',selectors=selectors,refs=refs,scene_order=order,
        ref_baselines={id:view.acceptances[id].id if id in view.acceptances else None for id in refs})


def author_text_snapshot(view,scene,*,day_selectors=False):
    """The author_text snapshot of a manual save of the scene's text, read through `view` (also inside an open
    transaction: MANUSCRIPT-IMPORT gives every imported prose version the snapshot save_manual_prose would give it)."""
    story=view.story
    from ..book.lineage import earlier_scenes
    previous=earlier_scenes(view,scene)
    selectors=[];refs={};baselines={}
    def select(kind,owner,field,value):
        selectors.append(DependencySelector(kind=kind,owner_id=owner,field=field,expected=value))
    def source(id):
        if id:
            refs[id]=view.versions[id].sha256
            baselines[id]=view.acceptances[id].id if id in view.acceptances else None
    for field in ['canon_version_id','style_version_id','characters_version_id']:
        id=getattr(story,field);select('story',story.id,field,id);source(id)
    for field in ['title','target_words','character_ids']:
        select('scene',scene.id,field,getattr(scene,field))
    select('order',scene.id,'prefix',[s.id for s in previous]+[scene.id])
    select('head',scene.id,'plan',scene.heads.get('plan'));source(scene.heads.get('plan'))
    if not scene.heads.get('plan'):select('scene',scene.id,'beats',scene.beats)
    from ..memory.forwarding import projection_policy
    select('scene',scene.id,'memory_projection_policy',projection_policy(view,scene.id))
    for item in previous:
        id=item.heads.get('prose');select('head',item.id,'prose',id);source(id)
    if previous:
        source(previous_memory_selector(view,story,scene,select,lambda item,name:select('head',item.id,name,item.heads.get(name))))
    from ..memory.series_start import scene_series_start
    start=scene_series_start(story,view.list_scenes(scene.story_id),scene)
    if start:
        # SERIES: a first scene's text was written against the start snapshot (written only when there is one).
        select('scene',scene.id,'series_start',start);source(start)
    from ..memory.story_time import is_flashback
    if is_flashback(scene):
        # STORY-TIME: author_text is a flashback scope; without the selector a flashback's own text was stale at once.
        select('scene',scene.id,'flashback',True)
    # MEMORY-LOCATIONS: the same neighbourhood selector as the author baseline; an MCP draft also saw the descriptions.
    location_selectors(view,scene,'draft' if day_selectors else 'author_text',select)
    if day_selectors:
        # An MCP draft was written from writing-context with its day_change note; the author's own text was not.
        memory_core_selectors(view,story,scene,view.list_scenes(scene.story_id),select)
        # CONTEXT-002-S08: writing-context also showed the clothing worn earlier the same day.
        same_day_selectors(view,story,scene,view.list_scenes(scene.story_id),select,selectors)
        # SCENE-NARRATOR: writing-context showed the narrator section; the author's own text does not depend on it.
        narrator_selector(view,story,scene,select)
        # VALID-LINKS: writing-context gave the brief; the chat draft is the writer's draft of the prose link (Z2).
        select('head',scene.id,'brief',scene.heads.get('brief'));source(scene.heads.get('brief'))
    return DependencySnapshot(scope='author_text',selectors=selectors,refs=refs,ref_baselines=baselines,scene_order=[s.id for s in previous]+[scene.id])
