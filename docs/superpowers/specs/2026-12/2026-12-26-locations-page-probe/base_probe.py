"""Проби П1–П3 на базі власника, лише читання: python -X utf8 base_probe.py <data dir> [--names]
Без --names друкує лише числа (назви місць власника до репозиторію не йдуть)."""
import json, re, sqlite3, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, 'src')
from storygen.domain import Scene, Story
from storygen.location_entries import merge_disagreements, merge_group, norm
from storygen.locations import canonical, location_id, normalize, similar
from storygen.locations_import import parse_locations, place_parts
from storygen.memory.series_start import read_series_start
from storygen.storage.locations import load_locations, suggestions
root = Path(sys.argv[1]); names = '--names' in sys.argv
db = sqlite3.connect(f'file:{(root / "storygen.sqlite3").as_posix()}?mode=ro', uri=True)
text = lambda story, id: next((root / 'stories' / story / 'versions').glob(id + '.*')).read_text(encoding='utf8')


def alike(a, b):
    """Останні частини назв: рівні, слова однієї в іншій або відстань до 20 %; різні числа — різні місця."""
    return a == b or (re.findall(r'\d+', a) == re.findall(r'\d+', b) and similar(a, b))


def new_pairs(cards, dismissed):
    merged = {c.id: c.merged_into for c in cards.values()}
    live = [c for c in cards.values() if not c.merged_into]
    parent = lambda c: canonical(merged, c.parent_id) if c.parent_id else None
    last = lambda c: c.key.rsplit(' / ', 1)[-1]
    def above(c):
        seen, id = [], parent(c)
        while id in cards and id not in seen:
            seen.append(id); id = parent(cards[id])
        return seen
    def same(a, b, depth=0):
        if a.id in above(b) or b.id in above(a) or not alike(last(a), last(b)): return False
        pa, pb = parent(a), parent(b)
        if pa == pb: return True
        if pa and pb: return depth < 9 and same(cards[pa], cards[pb], depth + 1)
        nested = a if pa else b
        return last(a) == last(b) and sum(last(c) == last(nested) and bool(parent(c)) for c in live) == 1
    return [(a.id, b.id) for i, a in enumerate(live) for b in live[i + 1:]
            if tuple(sorted((a.id, b.id))) not in dismissed and same(a, b)]


for (raw,) in db.execute('SELECT payload FROM stories').fetchall():
    story = Story.model_validate_json(raw); cards = load_locations(db, story.id)
    if not cards: continue
    merged = {c.id: c.merged_into for c in cards.values()}
    scenes = [Scene.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM scenes WHERE story_id=?', (story.id,))]
    direct = {canonical(merged, id) for s in scenes if not s.trashed_at for id in s.location_ids}; used = set()
    for id in direct:
        while id in cards and id not in used:
            used.add(id); up = cards[id].parent_id; id = canonical(merged, up) if up else None
    dismissed = {tuple(r) for r in db.execute('SELECT a,b FROM location_dismissals WHERE story_id=?', (story.id,))}
    old, new = suggestions(db, story.id), new_pairs(cards, dismissed)
    lost = [(a, b) for a, b in new if (a in used) != (b in used) and cards[a if b in used else b].entries]
    label = story.title if names else story.id[:6]
    print(f'{label}: карток {len(cards)}; дублікатів було {len(old)}, стало {len(new)}, з них опис не доходить {len(lost)}')
    if names:
        for a, b in new: print('    ', int(a in used), int(b in used), cards[a].path, '<>', cards[b].path)
    if not story.series_start_version_id: continue
    source = read_series_start(text(story.id, story.series_start_version_id), story.series_start_version_id).source
    given = {id: {tuple(p) for p in pairs} for id, pairs in (source.get('given') or {}).items()}
    books = [item['story_id'] for item in source['sources']]
    earlier = {id: load_locations(db, id) for id in books}
    infile = set()
    for (id,) in db.execute("SELECT id FROM versions WHERE story_id=? AND kind='source_locations'", (story.id,)):
        for place in parse_locations(text(story.id, id)):
            parts = place_parts(place.path)
            if parts: infile |= {(location_id(story.id, normalize(parts)), a, norm(t)) for a, t, _ in place.items}
    kinds, holders = Counter(), Counter(); hidden, kept = [], []
    def kind(c, e):
        if e.origin != 'imported': return e.origin
        b, f = (e.aspect, norm(e.text)) in given.get(c.id, ()), (c.id, e.aspect, norm(e.text)) in infile
        return 'book+file' if b and f else 'book' if b else 'file' if f else 'unknown'
    for c in cards.values():
        for e in c.entries:
            k = kind(c, e); kinds[k] += 1
            if k.startswith('book'):
                holders[sum(any(x.key == c.key and any((y.aspect, norm(y.text)) == (e.aspect, norm(e.text)) for y in x.entries) for x in b.values()) for b in earlier.values())] += 1
    positions = {s.id: s.position for s in scenes if not s.trashed_at}; lost_ids = {a if b in used else b for a, b in lost}
    for c in cards.values():
        if c.merged_into or c.id in used: continue
        inherited = any(x.key == c.key for b in earlier.values() for x in b.values())
        group = [cards[id] for id in merge_group(cards, c.id)]
        own = (any(kind(g, e) not in ('book', 'book+file') for g in group for e in g.entries)
               or any(x.status == 'open' for g in group for x in g.conflicts)
               or bool(merge_disagreements(cards, c.id, positions)) or c.id in lost_ids)
        (hidden if inherited and not own else kept).append(c)
    print(f'   джерела {dict(kinds)}; книг, де є така сама відомість: {dict(holders)}; поза планом сховано {len(hidden)}, видно {len(kept)}')
    if names: print('    видно:', [c.path for c in kept])
