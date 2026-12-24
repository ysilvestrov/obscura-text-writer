"""SERIES-S19: the layers of a card copied from an earlier book of the series. An inherited entry keeps the book it
came from; the fields («Стосунки: …») of a later layer replace those of an earlier one when the card is read. Pure, no IO."""
import re
from dataclasses import dataclass

LABEL = re.compile(r'^([^:]{2,40}):(?=\s|$)')
PREFIX = re.compile(r'^(?:[•+>#\-—–\s]|\d+[.)]\s)+')  # list and heading markers other rules do not strip
UNION = frozenset({'names', 'known'})  # these fields add up: an earlier name or acquaintance is never lost


@dataclass(frozen=True)
class Block:
    """A field of an entry, or the text between fields (`key` is None)."""
    key: str | None
    label: str | None
    text: str
    empty: bool = False  # a field whose value has no letter or digit


def _field(line: str) -> tuple[str, str] | None:
    """(key, label) of a line that opens a field; the fields other rules read have the keys of those rules."""
    from .acquaintance import KNOWN, ROLE, is_protagonist_line
    from .age import AGE_LINE
    from .names import OTHER_NAMES, plain_line
    plain = plain_line(PREFIX.sub('', plain_line(line)).replace('_', ' ').replace('`', ''))
    match = LABEL.match(plain)
    label = plain.split(':', 1)[0].strip()
    for key, rule in (('names', OTHER_NAMES), ('known', KNOWN), ('role', ROLE), ('age', AGE_LINE)):
        if rule.match(plain):
            return key, label
    if is_protagonist_line(plain):
        return 'role', 'Роль у творі'  # a bare «Протагоніст» has no label of its own
    if not match:
        return None
    return ' '.join(re.sub(r'[’ʼ]', "'", label).casefold().split()), label


def split_fields(text: str) -> list[Block]:
    """The blocks of an entry in order. A field ends at the next field, a blank line or the end of the text."""
    blocks, lines, opened = [], [], None

    def close():
        nonlocal lines, opened
        if lines:
            body = '\n'.join(lines)
            if opened:
                value = body.split(':', 1)[1] if ':' in body else body
                blocks.append(Block(*opened, body, not any(char.isalnum() for char in value)))
            else:
                blocks.append(Block(None, None, body))
        lines, opened = [], None
    for line in text.splitlines():
        found = _field(line) if line.strip() else None
        if found or (opened and not line.strip()):
            close()
            opened = found
        lines.append(line)
    close()
    return blocks


def hidden(entry) -> bool:
    """What a later book reveals is the future of a prequel: kept in the card, never in a request."""
    return entry.inherited is not None and entry.inherited.later and entry.inherited.revealed is not None


def _visible(entry, active, scene) -> bool:
    if hidden(entry):
        return False
    if entry.availability != 'from_scene':
        return True
    anchor = active.get(entry.available_from_scene_id) if scene is not None else None
    return anchor is not None and anchor.position <= scene.position  # reading order, as projection.py


def layer_blocks(card, scenes) -> dict[str, list[dict]]:
    """SERIES-S22: the inherited entries by blocks for the page, {entry id: [{key, label, text, replaceable, replaced,
    replaced_from}]}: `replaced` in the whole book, `replaced_from` — the number of the first scene where an entry of the
    author «from scene N» replaces it."""
    active = {scene.id: scene for scene in scenes if not scene.trashed_at}
    anchors = sorted({active[e.available_from_scene_id].position for e in card.entries
                      if e.availability == 'from_scene' and e.available_from_scene_id in active})
    by_position = {scene.position: scene for scene in active.values()}
    whole = _kept(card, active, None)
    limited = [(position + 1, _kept(card, active, by_position[position])) for position in anchors]
    return {entry.id: [{'key': block.key, 'label': block.label, 'text': block.text,
                        'replaceable': kept and not hidden(entry) and not block.empty and block.key is not None and block.key not in UNION,
                        'replaced': not kept,
                        'replaced_from': next((number for number, then in limited if not then[entry.id][index][1]), None) if kept else None}
                       for index, (block, kept) in enumerate(whole[entry.id])]
            for entry in card.entries if entry.inherited}


def effective_card(card, active=None, scene=None):
    """The card as it stands in the scene: replaced fields of the inherited entries and the hidden future are left out.
    Without a scene the author's «from scene» entries replace nothing. The card itself when it has no layers."""
    if not any(entry.inherited for entry in card.entries):
        return card
    entries = []
    for entry, blocks in zip(card.entries, _kept(card, active, scene).values()):
        if hidden(entry):
            continue
        kept = [block for block, stays in blocks if stays]
        if len(kept) == len(blocks):
            entries.append(entry)
            continue
        text = '\n'.join(block.text for block in kept).strip('\n')
        if text.strip():
            entries.append(entry.model_copy(update={'text': text}))
    return card.model_copy(update={'entries': entries})


def _kept(card, active, scene) -> dict[str, list[tuple[Block, bool]]]:
    """{entry id: [(block, whether it stays)]} of a card with layers as the scene sees it, in the order of the entries."""
    inherited = [entry for entry in card.entries if entry.inherited]
    order = {id: index for index, id in enumerate(dict.fromkeys(entry.inherited.story_id for entry in inherited))}

    def rank(entry):
        return (order[entry.inherited.story_id], entry.inherited.revealed or 0) if entry.inherited else (len(order), 0)
    blocks = {entry.id: split_fields(entry.text) for entry in card.entries}
    latest, first = {}, {}
    for entry in card.entries:
        for block in blocks[entry.id]:
            if block.key is None or not _visible(entry, active or {}, scene):
                continue
            latest[block.key] = max(latest.get(block.key, rank(entry)), rank(entry))
            if entry.inherited:
                first[block.key] = min(first.get(block.key, rank(entry)), rank(entry))

    def stays(entry, block):
        if block.key is None or block.key in UNION or hidden(entry):
            return True
        if entry.inherited and rank(entry) < latest.get(block.key, rank(entry)):
            return False
        return not (block.empty and block.key in first and first[block.key] < rank(entry))
    return {entry.id: [(block, stays(entry, block)) for block in blocks[entry.id]] for entry in card.entries}
