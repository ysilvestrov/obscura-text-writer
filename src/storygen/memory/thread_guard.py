"""MEMORY-ENTITIES-S09: a thread closed in a scene without any of its people is reported to the author, never blocked."""
from typing import Iterable

from .journal import MemoryJournal, replay_memory

WARNING = 'Лінію «{text}» закрито в сцені без її учасників ({names}). Перевірте розв’язку в панелі «Зміни».'


def closed_threads(before: MemoryJournal, after: MemoryJournal) -> list[str]:
    """Threads active before and gone after; other categories (states, slots) never count."""
    gone = replay_memory(after)
    return [cid for cid, e in replay_memory(before).items() if e.category == 'open_threads' and cid not in gone]


def foreign_closures(view, story, scene, before: MemoryJournal, closed: Iterable[str]) -> dict[str, list[str]]:
    """Closed threads whose basis shares nobody with the scene cast, with that basis (current card IDs).

    The basis is the thread's effective participants (event, author or model overlay); without them, the cast of the
    active scene whose prose opened the thread. An empty basis or an empty cast is not judged."""
    from ..storage.memory_entities import _known_cards, entity_resolver
    cast = set(scene.character_ids)
    if not cast:
        return {}
    opening = {}
    for event in before.events:
        if event.category == 'open_threads' and event.operation == 'add':
            opening.setdefault(event.claim_id, event)
    resolver = entity_resolver(view, story, peek=True)
    known = _known_cards(view, story, peek=True)
    found = {}
    for claim_id in closed:
        event = opening.get(claim_id)
        if event is None:
            continue
        basis = list(resolver.of(claim_id, 'open_threads', event.participant_ids, event.location_ids).participant_ids)
        if not basis:
            basis = [i for i in _opening_cast(view, story, event.source_version_id) if i in known]
        if basis and not cast.intersection(basis):
            found[claim_id] = basis
    return found


def _opening_cast(view, story, version_id) -> list[str]:
    try:
        scene_id = view.peek_version(version_id).scene_id
        opener = view.peek_scene(scene_id) if scene_id else None
    except KeyError:
        return []
    if opener is None or opener.trashed_at or opener.story_id != story.id:
        return []
    return list(opener.character_ids)


def closure_names(view, story, scene, ids: list[str]) -> list[dict]:
    """[{id, name}] with the names a model sees in this scene (CHARACTER-NAMES)."""
    from ..characters.names import scene_names
    from ..storage.snapshots import core_cards
    cards = core_cards(view, story)
    names = scene_names(cards, view.peek_scenes(story.id), scene)
    return [{'id': i, 'name': names.get(i, i)} for i in ids if i in names]


def closure_warnings(view, story, scene, before: MemoryJournal, after: MemoryJournal) -> list[str]:
    """Memory-stage warnings for the threads this head closed outside their people."""
    found = foreign_closures(view, story, scene, before, closed_threads(before, after))
    if not found:
        return []
    texts = {cid: e.text for cid, e in replay_memory(before).items()}
    return [WARNING.format(text=texts[cid], names=', '.join(n['name'] for n in closure_names(view, story, scene, ids)))
            for cid, ids in found.items()]
