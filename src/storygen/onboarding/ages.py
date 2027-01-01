"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 6.3): what the memory stage would refuse in the first chapters (P8) —
participants without an age line, minors, scenes without a cast — and the author's ages written as card entries."""

from ..characters.age import AGE_LINE, parse_age_value, scene_ages
from ..memory.series_calendar import age_distances
from ..rating.levels import effective_rating
from ..storage.scene_cast import view_cards

AGE_REQUIRED = 'Вкажіть вік або «дорослий»'
AGE_LIMIT = 40


def range_ages(view, story, scene_ids: list[str]) -> dict | None:
    """None when no scene of the range has an effective sexual rating ≥ 1; otherwise the participants the memory stage
    would refuse (`rating.guard.enforce_rating`): `missing` (no age, or an unreadable one), `minors`, `empty_cast`, and
    `dangling` cast ids with no card (fixed in the scene's cast, never by an age; wizard polish #7)."""
    scenes = view.list_scenes(story.id)
    by_id = {scene.id: scene for scene in scenes if not scene.trashed_at}
    adult = [by_id[id] for id in scene_ids if id in by_id and effective_rating(story, by_id[id]) is not None
             and effective_rating(story, by_id[id]).sexual >= 1]
    if not adult:
        return None
    cards = view_cards(view)
    names = {card.id: card.name for card in cards}
    missing, minors, empty, dangling = {}, {}, [], {}
    for scene in adult:
        if not scene.character_ids:
            empty.append(scene.id)
            continue
        for card_id, verdict in scene_ages(cards, scenes, scene.id, age_distances(view, story, scenes, scene, cards)).items():
            if card_id not in names:
                dangling.setdefault(card_id, {'card_id': card_id, 'scene_ids': []})['scene_ids'].append(scene.id)
            elif verdict == 'unknown':
                missing.setdefault(card_id, {'card_id': card_id, 'name': names.get(card_id, card_id)})
            elif verdict == 'minor':
                minors.setdefault(card_id, {'card_id': card_id, 'name': names.get(card_id, card_id), 'scene_ids': []})
                minors[card_id]['scene_ids'].append(scene.id)
    return {'missing': list(missing.values()), 'minors': list(minors.values()), 'empty_cast': empty,
            'dangling': list(dangling.values())}


def _rewrite_unreadable(text: str, value: str) -> tuple[str, bool]:
    """Age lines the safeguard cannot read take the author's value (final review I-1); other lines stay as they are."""
    changed = False

    def replace(match):
        nonlocal changed
        if parse_age_value(match.group(2)) != 'unknown':
            return match.group(0)
        changed = True
        return match.group(0)[:match.start(2) - match.start(0)] + value

    rewritten = AGE_LINE.sub(replace, text.replace('\r\n', '\n').replace('\r', '\n'))  # MULTILINE $ needs \n
    return (rewritten, True) if changed else (text, False)


def write_ages(repo, story_id: str, expected_revision: int, ages: dict[str, str]) -> dict:
    """The author's age for each named card, through the characters page save (revision check): unreadable age lines of
    the card take the value; a card without one gets an author entry «Вік: …» of the start of the book. An age the safeguard cannot read
    (`parse_age_value` → unknown) is refused, so the page never adds a line that leaves the participant blocked."""
    from ..characters.service import read_character_material, save_character_material
    texts = {card_id: (text or '').strip() for card_id, text in ages.items()}
    if not texts or any(not text or len(text) > AGE_LIMIT or parse_age_value(text) == 'unknown'
                        for text in texts.values()):
        raise ValueError(AGE_REQUIRED)
    cards = read_character_material(repo, story_id)['cards']
    known = {card['id'] for card in cards}
    if set(texts) - known:
        raise KeyError('Картку персонажа не знайдено')
    for card in cards:
        if card['id'] not in texts:
            continue
        rewritten = False
        for item in card['entries']:
            if item.get('inherited'):  # SERIES-S21: the author's own age replaces it
                continue
            item['text'], changed = _rewrite_unreadable(item['text'], texts[card['id']])
            rewritten = rewritten or changed
        if not rewritten:
            card['entries'].append({'text': f'Вік: {texts[card["id"]]}', 'availability': 'book_start', 'origin': 'author'})
    return save_character_material(repo, story_id, cards, expected_revision)
