"""MEMORY-FACTS: the journal before a scene with the effective stable facts of the earlier scenes laid over it.

Only the pass reads it as its previous memory; it is never saved. A fact takes the source the journal names for its scene
and stays only while that text has all its quotes."""
from .journal import MemoryJournal, validate_memory_journal
from .series_start import read_source


def facts_overlay(view, past: MemoryJournal, facts) -> MemoryJournal:
    """`facts` are `SceneFacts` in reading order. ValueError when the result is not a valid journal."""
    sources = {id: read_source(view, id, view.peek_version(id)) for id in past.source_prose_ids}
    owner = {view.peek_version(id).scene_id: id for id in past.source_prose_ids}
    known = {event.claim_id for event in past.events}
    added, version = {}, past.schema_version
    for layer in facts:
        source = owner.get(layer.scene_id)
        if source is None:
            continue
        for event in layer.events:
            quotes = [event.quote, *event.supporting_quotes]
            if event.claim_id in known or any(quote not in sources[source] for quote in quotes):
                continue
            known.add(event.claim_id)
            added.setdefault(source, []).append(event.model_copy(update={'source_version_id': source}))
            version = max(version, 4 if event.participant_ids else 2)
    events = []
    for id in past.source_prose_ids:  # a journal keeps its events in the order of its sources
        events += [event for event in past.events if event.source_version_id == id] + added.get(id, [])
    overlay = MemoryJournal(schema_version=version, source_prose_ids=past.source_prose_ids, events=events)
    return validate_memory_journal(overlay, sources)
