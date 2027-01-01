"""EXPORT-001-S06, S09: a readable Markdown file with the current plan, characters and locations; built on request,
never stored."""
import re

from ..characters.models import load_characters
from ..location_entries import ASPECT_LABELS, ASPECTS, SINGLE_ASPECTS, available_from, current_entries, holds_from, merge_group, norm, standing
from ..locations import canonical
from ..markdown_document import escape_plain_markdown
from ..plan_sections import split_plan, _container
from ..scene_description import clean_title, explicit_scene_number
from ..storage.locations import view_locations

LABELS = {
    'uk': dict(plan='План', scene='Сцена', characters='Персонажі', no_plan='_План не створено._',
               no_characters='_Персонажів не додано._', from_scene='від сцени', trashed='від сцени в кошику', timeless='позачасово', suffix='план',
               locations='Локації', no_locations='_Локацій не додано._'),
    'en': dict(plan='Plan', scene='Scene', characters='Characters', no_plan='_No plan yet._',
               no_characters='_No characters yet._', from_scene='from scene', trashed='from a scene in the trash', timeless='timeless', suffix='plan',
               locations='Locations', no_locations='_No locations yet._'),
}


def _file_name(title, suffix):
    # Keep letters of any script; drop characters that are unsafe in file names.
    base = re.sub(r'[\/:*?"<>|\x00-\x1f]+', ' ', title).strip(' .') or 'story'
    return f'{base[:80]}-{suffix}.md'


def _drop_first_line(text, unwanted):
    """Text without its first non-empty line when `unwanted(line)` says that line only repeats a heading the file has."""
    lines = text.strip().splitlines()
    if not lines or not unwanted(lines[0]):
        return text.strip()
    rest = lines[1:]
    while rest and not rest[0].strip():
        rest = rest[1:]  # Only blank lines go: an indented first line (a code block) keeps its indent.
    return '\n'.join(rest).rstrip()


def _heading(line):
    match = re.match(r'^[ \t]*#{1,6}[ \t]+(.+?)[ \t#]*$', line)
    return clean_title(match[1]) if match else None


def _entry_line(text, entry, numbers, words):
    """A list item of a character or location entry; `numbers` are the active scenes: id -> (number, title)."""
    note = ''
    if entry.availability == 'from_scene':
        found = numbers.get(entry.available_from_scene_id)
        note = f" ({words['from_scene']} {found[0]}: {escape_plain_markdown(found[1])})" if found else f" ({words['trashed']})"
    return '- ' + text.strip().replace('\n', '\n  ') + note


def _places(cards):
    """The cards that are not merged, in the order of the Locations page (`locationRows` in static/locations.js): a
    place, then the places under it; siblings in creation order."""
    merged = {card.id: card.merged_into for card in cards.values()}
    children = {}
    for card in cards.values():
        if card.merged_into:continue
        parent = canonical(merged, card.parent_id) if card.parent_id else None
        children.setdefault(parent if parent in cards and parent != card.id else None, []).append(card)
    result = {}

    def visit(card):
        if card.id in result:return
        result[card.id] = card
        for child in children.get(card.id, ()):visit(child)

    for card in children.get(None, ()):visit(card)
    for card in cards.values():  # Anything a broken chain of parents left out.
        if not card.merged_into:visit(card)
    return list(result.values())


def _place_entries(cards, card_id, positions):
    """The entries of a place in force at some moment of the book, each from where a decision of the author put its start,
    and those of trashed scenes. For a single-valued aspect
    only the card's own trashed entries count: those of a merged card would show the variant the merge put aside."""
    group, stands = merge_group(cards, card_id), standing(cards, card_id, positions)
    # The target's entries first, then those of the merged cards in creation order: entry ids are random.
    ordered = [(gid, entry) for gid in [card_id, *(id for id in cards if id != card_id and id in group)] for entry in cards[gid].entries]
    # Compared by text, not by id: of equal single-valued entries a scene gets the one with the last (random) id.
    key = lambda entry: (entry.aspect, norm(entry.text), holds_from(entry, stands, positions))
    in_force = {key(entry) for at in (-1, *positions.values())
                for entry in current_entries(cards, [card_id], positions, at)[card_id]}
    shown = {}
    for gid, entry in ordered:
        if entry.id in stands.gone:continue
        anchor = holds_from(entry, stands, positions)
        if anchor is None:
            if entry.aspect in SINGLE_ASPECTS and gid != card_id:continue
        elif key(entry) not in in_force:continue
        shown.setdefault(key(entry), entry)  # The first spelling of a repeat stays.
    def dated(entry):
        availability, scene_id = available_from(entry, stands, positions)
        return entry.model_copy(update={'availability': availability, 'available_from_scene_id': scene_id})
    return [dated(entry) for _, entry in sorted(shown.items(), key=lambda item: (ASPECTS.index(item[0][0]), item[0][2] is None, item[0][2] or 0))]


def plan_markdown(repo, story_id):
    """Return (file name, UTF-8 bytes); one read snapshot for scenes, plans, characters and locations."""
    view = repo.context_view(story_id)
    story = view.get_story(story_id)
    words = LABELS.get(story.language, LABELS['uk'])
    scenes = sorted(view.list_scenes(story_id), key=lambda s: s.position)
    numbers = {s.id: (index + 1, s.title) for index, s in enumerate(scenes)}
    out = ['# ' + escape_plain_markdown(story.title), '## ' + words['plan']]
    source_plan = view.active_source(story_id, 'source_plan')
    if source_plan:
        notes = split_plan(view.read_text(source_plan.id))[0].strip()
        # The plan's own title («# План оповідання») would repeat «## План» one level higher.
        notes = _drop_first_line(notes, lambda line: _heading(line) is not None and _container(_heading(line)))
        if notes:out.append(notes)
    for number, scene in enumerate(scenes, 1):
        # A scene keeps its imported beats until the author saves a plan version (SCENE-PLAN-TEMPLATE).
        text = view.read_text(scene.heads['plan']) if scene.heads.get('plan') else scene.beats
        out.append(f"### {words['scene']} {number}: {escape_plain_markdown(scene.title)}")
        # A scene plan opens with its own «Сцена N: …» heading (import, template): the file already names the scene.
        text = _drop_first_line(text, lambda line: explicit_scene_number(line) is not None or _heading(line) == clean_title(scene.title))
        out.append(text or words['no_plan'])
    out.append('## ' + words['characters'])
    from ..characters.layers import effective_card
    cards = load_characters(view.read_text(story.characters_version_id)) if story.characters_version_id else []
    if cards:
        for card in cards:
            out.append('### ' + escape_plain_markdown(card.name))
            # An inherited entry is stored as timeless, but tells the start of its own book: no note.
            lines = [_entry_line(entry.text, entry, numbers, words)
                     + (f" ({words['timeless']})" if entry.availability == 'timeless' and not entry.inherited else '')
                     for entry in effective_card(card).entries]
            if lines:out.append('\n'.join(lines))
    else:
        source = view.active_source(story_id, 'source_characters')
        text = view.read_text(source.id).strip() if source else ''
        out.append(text or words['no_characters'])
    out.append('## ' + words['locations'])
    locations, positions = view_locations(view), {s.id: s.position for s in scenes}
    aspects = ASPECT_LABELS.get(story.language, ASPECT_LABELS['uk'])
    shown = [(card, entries) for card in _places(locations) if (entries := _place_entries(locations, card.id, positions))]
    for card, entries in shown:
        out.append('### ' + escape_plain_markdown(card.path))
        out.append('\n'.join(_entry_line(f'{aspects[e.aspect]}: {e.text}', e, numbers, words) for e in entries))
    if not shown:out.append(words['no_locations'])
    return _file_name(story.title, words['suffix']), ('\n\n'.join(out) + '\n').encode('utf-8')
