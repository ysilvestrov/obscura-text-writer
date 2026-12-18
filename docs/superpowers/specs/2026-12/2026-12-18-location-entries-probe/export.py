"""Export a story's scenes for the location-entries probe: position, title, plan, current prose, scene places.

Usage: python -I export.py <data_dir> <story_id> <out.json>   (reads the SQLite read-only)
"""
import json, sqlite3, sys
from pathlib import Path

root, story, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
c = sqlite3.connect(f'file:{root}/storygen.sqlite3?mode=ro', uri=True)
locs = {i: json.loads(p) for i, p in c.execute('select id,payload from story_locations where story_id=?', (story,))}
vers = {i: json.loads(p) for i, p in c.execute('select id,payload from versions where story_id=?', (story,))}
scenes = []
for _, p in sorted(c.execute('select position,payload from scenes where story_id=?', (story,))):
    s = json.loads(p)
    heads = s.get('heads') or {}
    if isinstance(heads, str):
        heads = json.loads(heads.replace("'", '"').replace('None', 'null'))
    pid = heads.get('prose')
    prose = (root / vers[pid]['relative_path']).read_text(encoding='utf-8') if pid else ''
    paths = []
    for lid in s.get('location_ids') or []:
        loc = locs[lid]
        while loc.get('merged_into'):
            loc = locs[loc['merged_into']]
        paths.append(loc['path'])
    scenes.append({'position': s['position'], 'title': s['title'], 'plan': s.get('beats') or '', 'prose': prose, 'locations': paths})
catalogue = sorted({l['path'] for l in locs.values() if not l.get('merged_into')})
out.write_text(json.dumps({'catalogue': catalogue, 'scenes': scenes}, ensure_ascii=False), encoding='utf-8')
print(len(scenes), 'scenes;', sum(1 for s in scenes if s['prose']), 'with prose;', len(catalogue), 'places')
