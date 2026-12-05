"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 6.3): what the memory stage would refuse in the first chapters (P8) —
participants without an age line, minors, scenes without a cast — and the author's ages written as card entries."""

from ..characters.age import scene_ages
from ..rating.levels import effective_rating
from ..storage.scene_cast import view_cards

AGE_REQUIRED = 'Вкажіть вік або «дорослий»'
AGE_LIMIT = 40


def range_ages(view, story, scene_ids: list[str]) -> dict | None:
    """None when no scene of the range has an effective sexual rating ≥ 1; otherwise the participants the memory stage
    would refuse (`rating.guard.enforce_rating`): `missing` (no age, or an unreadable one), `minors`, `empty_cast`."""
    scenes = view.list_scenes(story.id)
    by_id = {scene.id: scene for scene in scenes if not scene.trashed_at}
    adult = [by_id[id] for id in scene_ids if id in by_id and effective_rating(story, by_id[id]) is not None
             and effective_rating(story, by_id[id]).sexual >= 1]
    if not adult:
        return None
    cards = view_cards(view)
    names = {card.id: card.name for card in cards}
    missing, minors, empty = {}, {}, []
    for scene in adult:
        if not scene.character_ids:
            empty.append(scene.id)
            continue
        for card_id, verdict in scene_ages(cards, scenes, scene.id).items():
            if verdict == 'unknown':
                missing.setdefault(card_id, {'card_id': card_id, 'name': names.get(card_id, card_id)})
            elif verdict == 'minor':
                minors.setdefault(card_id, {'card_id': card_id, 'name': names.get(card_id, card_id), 'scene_ids': []})
                minors[card_id]['scene_ids'].append(scene.id)
    return {'missing': list(missing.values()), 'minors': list(minors.values()), 'empty_cast': empty}


def write_ages(repo, story_id: str, expected_revision: int, ages: dict[str, str]) -> dict:
    """Append a timeless author entry «Вік: …» to each named card through the characters page save (revision check)."""
    from ..characters.service import read_character_material, save_character_material
    texts = {card_id: (text or '').strip() for card_id, text in ages.items()}
    if not texts or any(not text or len(text) > AGE_LIMIT for text in texts.values()):
        raise ValueError(AGE_REQUIRED)
    cards = read_character_material(repo, story_id)['cards']
    known = {card['id'] for card in cards}
    if set(texts) - known:
        raise KeyError('Картку персонажа не знайдено')
    for card in cards:
        if card['id'] in texts:
            card['entries'].append({'text': f'Вік: {texts[card["id"]]}',
                                    'availability': 'timeless', 'origin': 'author'})
    return save_character_material(repo, story_id, cards, expected_revision)
