"""MEMORY-FACTS: the stable-facts layer of a scene — its effective records, its head and the records the author removed.

Reads take a context view and only peek: the layer records no dependency and asks for no freshness, so no request, staleness
or validity can depend on it. Writes are CAS on the story revision; nothing is invalidated."""
from dataclasses import dataclass, field

from ..domain import MemoryFactRemoved, RevisionConflict, Story
from ..memory.facts_models import MemoryFacts
from ..memory.journal import MemoryEvent
from .context_view import ContextView, memo

MAX_REMOVED = 10000
CONFLICT = 'Твір уже змінено. Оновіть таблицю; доповнення пам’яті не змінено.'
UNKNOWN = 'Запису немає в доповненні пам’яті'
WRONG_VERSION = 'Версія не є доповненням пам’яті цієї сцени'
WRONG_PROSE = 'Доповнення пам’яті зроблено з іншої прози'
TOO_MANY = 'Забагато прибраних записів доповнення'


@dataclass(frozen=True)
class SceneFacts:
    scene_id: str
    fresh: bool  # the layer was made from the current prose head; False for a scene without a layer
    events: list[MemoryEvent] = field(default_factory=list)  # effective
    removed: list[MemoryEvent] = field(default_factory=list)  # effective but for the author's removal


def _text(view, version_id: str) -> str:
    ref = view.peek_version(version_id)
    return view.read_blob(ref.relative_path, ref.sha256).decode('utf-8')


def read_facts(view, version_id: str) -> MemoryFacts:
    return memo(view, ('memory_facts', version_id), lambda: MemoryFacts.model_validate_json(_text(view, version_id)))


def journal_claims(view, memory_id: str) -> frozenset[str]:
    """Claim ids the journal of a memory version ever had; an unreadable one has none."""
    from ..memory.kinds import _journal

    def build():
        journal = _journal(view, memory_id)
        return frozenset(e.claim_id for e in journal.events) if journal else frozenset()
    return memo(view, ('memory_claims', memory_id), build)


def _journal_has(view, scene, claim_id: str) -> bool:
    """The journal wins: the memory of this scene or of a later one has the claim."""
    heads = memo(view, ('memory_head_claims', scene.story_id), lambda: [
        (s.position, journal_claims(view, s.heads['memory'])) for s in view.peek_scenes(scene.story_id) if s.heads.get('memory')])
    return any(position >= scene.position and claim_id in claims for position, claims in heads)


def _removes(item: MemoryFactRemoved, scene_id: str, event: MemoryEvent) -> bool:
    return item.claim_id == event.claim_id or (item.scene_id, item.quote) == (scene_id, event.quote)


def scene_facts(view, scene) -> SceneFacts:
    story = view.peek_story(scene.story_id)
    version_id, prose_id = story.memory_facts_heads.get(scene.id), scene.heads.get('prose')
    if not version_id or not prose_id:
        return SceneFacts(scene.id, False)
    facts, prose = read_facts(view, version_id), _text(view, prose_id)
    events, removed = [], []
    for event in facts.events:
        if any(quote not in prose for quote in [event.quote, *event.supporting_quotes]) or _journal_has(view, scene, event.claim_id):
            continue
        gone = any(_removes(item, scene.id, event) for item in story.memory_facts_removed)
        (removed if gone else events).append(event)
    return SceneFacts(scene.id, facts.prose_version_id == prose_id, events, removed)


def lineage_facts(view, story, scenes, scene) -> list[SceneFacts]:
    """The layer of every scene before this one in its lineage, in reading order."""
    from ..book.lineage import previous_scenes
    return [scene_facts(view, item) for item in previous_scenes(story, scenes, scene)]


def publish_memory_facts(repo, story_id: str, scene_id: str, version_id: str, expected_prose_id: str, expected_revision: int) -> Story | None:
    """Makes the version the scene's layer; None, with nothing written, when the prose of the scene is not the one it was
    made from or the scene is in the trash."""
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story = repo._active_story(db, story_id)
        if story.revision != expected_revision:
            raise RevisionConflict(CONFLICT)
        view = ContextView(repo, db, story_id)
        scene, ref = view.scenes.get(scene_id), view.versions.get(version_id)
        if scene is None or ref is None or ref.kind != 'memory_facts' or ref.scene_id != scene_id:
            raise ValueError(WRONG_VERSION)
        if scene.trashed_at or scene.heads.get('prose') != expected_prose_id:
            return None
        if read_facts(view, version_id).prose_version_id != expected_prose_id:
            raise ValueError(WRONG_PROSE)
        heads = {**story.memory_facts_heads, scene_id: version_id}
        story = story.model_copy(update={'memory_facts_heads': heads, 'revision': story.revision + 1})
        repo._save_story(db, story)
        return story


def set_fact_removed(repo, story_id: str, scene_id: str, claim_id: str, removed: bool, expected_revision: int) -> Story:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story = repo._active_story(db, story_id)
        if story.revision != expected_revision:
            raise RevisionConflict(CONFLICT)
        view = ContextView(repo, db, story_id)
        scene = view.scenes.get(scene_id)
        if scene is None or scene.trashed_at:
            raise ValueError(UNKNOWN)
        layer = scene_facts(view, scene)
        event = next((e for e in [*layer.events, *layer.removed] if e.claim_id == claim_id), None)
        if event is None:
            raise ValueError(UNKNOWN)
        items = list(story.memory_facts_removed)
        if removed and event in layer.events:
            if len(items) >= MAX_REMOVED:
                raise ValueError(TOO_MANY)
            items.append(MemoryFactRemoved(scene_id=scene_id, claim_id=claim_id, quote=event.quote))
        elif not removed:
            items = [item for item in items if not _removes(item, scene_id, event)]
        if items == story.memory_facts_removed:
            return story
        story = story.model_copy(update={'memory_facts_removed': items, 'revision': story.revision + 1})
        repo._save_story(db, story)
        return story
