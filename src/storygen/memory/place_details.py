"""LOCATION-DETAILS: which memory records stand under a scene's locations as place details (no IO)."""
import json
from dataclasses import dataclass
from typing import Mapping, Sequence

from ..domain import LocationDetailMark
from ..generation.context_labels import label
from ..locations import canonical
from .projection import MemoryItem

PLACE_DETAILS_PER_LOCATION = 12
PLACE_DETAILS_CHARS = 2000


@dataclass(frozen=True)
class PlaceDetail:
    claim_id: str
    location_id: str
    text: str
    source_scene: int | None


@dataclass(frozen=True)
class SceneDetails:
    shown: Mapping[str, tuple[PlaceDetail, ...]]
    omitted: Mapping[str, int]

    @property
    def claim_ids(self) -> frozenset[str]:
        return frozenset(d.claim_id for ds in self.shown.values() for d in ds)

    def selector_value(self) -> dict[str, str]:
        return {d.claim_id: json.dumps([d.location_id, d.text], ensure_ascii=False, separators=(',', ':'))
                for ds in self.shown.values() for d in ds}

    def metrics(self) -> dict | None:
        shown, omitted = sum(len(ds) for ds in self.shown.values()), sum(self.omitted.values())
        return {'shown': shown, 'omitted': omitted} if shown + omitted else None


SceneDetails.EMPTY = SceneDetails({}, {})


def record_rule(category: str, character_ids: Sequence[str], mark: LocationDetailMark | None) -> bool:
    """The rule of a place detail by the record alone: no core or timeline, `hidden` never, `shown` always, and `auto` for a
    state without characters. The page of locations uses it without a scene (LOCATION-DETAILS-S04)."""
    if category in {'core', 'timeline'}:
        return False
    mode = mark.mode if mark else 'auto'
    if mode == 'hidden':
        return False
    return mode == 'shown' or (category == 'character_states' and not character_ids)


def is_candidate(item: MemoryItem, mark: LocationDetailMark | None) -> bool:
    return record_rule(item.section, item.character_ids, mark)


def scene_details(items: Sequence[MemoryItem], shown_ids: Sequence[str],
        marks: Mapping[str, LocationDetailMark], merged: Mapping[str, str | None]) -> SceneDetails:
    order = {lid: n for n, lid in enumerate(shown_ids)}
    per_location: dict[str, list[tuple[int, MemoryItem]]] = {}
    for index, item in enumerate(items):
        mark = marks.get(item.claim_id)
        if not is_candidate(item, mark):
            continue
        hidden = {canonical(merged, h) for h in mark.hidden_at} if mark else set()
        places = [lid for lid in item.location_ids if lid in order and lid not in hidden]
        if places:
            per_location.setdefault(max(places, key=order.__getitem__), []).append((index, item))
    shown: dict[str, tuple[PlaceDetail, ...]] = {}
    omitted: dict[str, int] = {}
    budget = PLACE_DETAILS_CHARS
    for lid in reversed(shown_ids):
        records = sorted(per_location.get(lid, ()), key=lambda r: (-1 if r[1].source_scene is None else r[1].source_scene, r[0]), reverse=True)
        taken = []
        for _, rec in records[:PLACE_DETAILS_PER_LOCATION]:
            text = rec.line[2:] if rec.line.startswith('— ') else rec.line
            if len(text) > budget:
                break
            budget -= len(text)
            taken.append(PlaceDetail(rec.claim_id, lid, text, rec.source_scene))
        if taken:
            shown[lid] = tuple(taken)
        if len(records) > len(taken):
            omitted[lid] = len(records) - len(taken)
    return SceneDetails({lid: shown[lid] for lid in shown_ids if lid in shown}, omitted)


def location_lines(rows: Sequence[tuple[str, str, str]], details: SceneDetails, language: str) -> list[str]:
    lines = []
    for lid, path, description in rows:
        lines.append('— ' + path + (': ' + description if description else ''))
        lines += [label('place_detail', language, text=d.text) for d in details.shown.get(lid, ())]
        if details.omitted.get(lid, 0) > 0:
            lines.append(label('place_details_more', language, count=details.omitted[lid]))
    return lines
