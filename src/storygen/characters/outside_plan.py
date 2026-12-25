"""CHARACTER-TIME-S05: cards copied from an earlier book of the series that the plan of this book never names, so the
characters page can hide them. Pure, no IO; nothing here is stored."""
from ..narration import effective_narrator
from .names import name_index


def outside_plan(story, cards, scenes) -> list[str]:
    """Ids of the inherited cards outside the casts, the narrators and the arc protagonists of the active scenes, in the
    order of the cards. A book without any cast tells nothing about its heroes; a card with an ambiguous name may be the
    very one an unresolved line of the plan means. Both stay out of the list."""
    active = [scene for scene in scenes if not scene.trashed_at]
    planned = {id for scene in active for id in scene.character_ids}
    if not planned:
        return []
    narrators = (effective_narrator(scene, cards)[0] for scene in active)
    planned.update(narrator.character_id for narrator in narrators if narrator)
    if story.book_structure:
        planned.update(arc.protagonist_id for part in story.book_structure.parts for arc in part.arcs)
    planned.update(id for ids in name_index(cards).values() if len(ids) > 1 for id in ids)
    return [card.id for card in cards if card.id not in planned and any(entry.inherited for entry in card.entries)]


def unmarked_ids(cards) -> list[str]:
    """Ids of the cards with an unmarked (unclassified) entry, in the order of the cards."""
    return [card.id for card in cards if any(entry.availability == 'unclassified' for entry in card.entries)]
