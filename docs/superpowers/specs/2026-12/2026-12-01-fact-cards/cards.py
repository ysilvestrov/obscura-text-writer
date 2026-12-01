"""Картки фактів (спека 2026-12-01-fact-cards-design.md): розмітка, зведення сутностей, кошики, арбітр, оцінювання.

Усі виклики моделей — через об'єкт із методом `call(stage, system, user, schema, label, salt='') -> str` (транспорт
стенда `run.Metered` у прогоні, фейк у тестах). Функції без викликів чисті.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

APP = Path(__file__).resolve().parent
TAG_BATCH = 100
MAX_BOOK_FACTS = 150


def load_categories(path: Path = APP / 'categories.json') -> dict:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    names = [c['name'] for c in data['categories']]
    if len(names) != len(set(names)) or not data.get('id'):
        raise ValueError('categories: duplicate names or no id')
    return data


def _category_lines(cats: dict) -> str:
    lines = []
    for c in cats['categories']:
        ex = '; '.join(c['examples'])
        lines.append(f"- {c['name']}: {c['description']}" + (f" (e.g. {ex})" if ex else ''))
    return '\n'.join(lines)


# ---------- tagging ----------

def tag_system(cats: dict) -> str:
    return (
        'You label memory records of a novel for a continuity checker.\n'
        'For every record return its id, the named entities the record is about, and exactly one category.\n'
        'Entities: characters, places, animals, objects and institutions that the record names, written as named in '
        'the record (resolve a pronoun only from the record itself). Never add the narrator. A record that names no '
        'entity gets an empty list.\n'
        'Categories (pick the one that fits the main claim of the record):\n' + _category_lines(cats))


def tag_schema(cats: dict) -> dict:
    return {'type': 'object', 'additionalProperties': False, 'required': ['labels'], 'properties': {'labels': {
        'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                                   'required': ['id', 'entities', 'category'], 'properties': {
                                       'id': {'type': 'string'},
                                       'entities': {'type': 'array', 'items': {'type': 'string'}},
                                       'category': {'type': 'string',
                                                    'enum': [c['name'] for c in cats['categories']]}}}}}}


def parse_tags(reply: str, ids: list[str], cats: dict) -> dict[str, dict]:
    """Every id of the batch exactly once, a known category; entities stripped, empty strings dropped."""
    labels = json.loads(reply)['labels']
    allowed = {c['name'] for c in cats['categories']}
    seen = [x['id'] for x in labels]
    if sorted(seen) != sorted(ids):
        missing, extra = set(ids) - set(seen), set(seen) - set(ids)
        raise ValueError(f'tags: ids do not match the batch (missing {sorted(missing)[:5]}, extra {sorted(extra)[:5]}, '
                         f'{len(seen) - len(set(seen))} repeated)')
    out = {}
    for x in labels:
        if x['category'] not in allowed:
            raise ValueError(f'tags: unknown category {x["category"]!r}')
        out[x['id']] = {'entities': sorted({e.strip() for e in x['entities'] if e.strip()}), 'category': x['category']}
    return out


def tag_versions(versions: dict[str, dict], cats: dict, transport, *, tag: str = '', retries: int = 1) -> dict[str, dict]:
    keys = sorted(versions)
    system, schema = tag_system(cats), tag_schema(cats)
    out: dict[str, dict] = {}
    for start in range(0, len(keys), TAG_BATCH):
        batch = keys[start:start + TAG_BATCH]
        user = 'Records:\n' + '\n'.join(f'{k}: {versions[k]["text"]}' for k in batch)
        for attempt in range(retries + 1):
            try:
                out.update(parse_tags(transport.call('card_tagging', system, user, schema,
                                                     f'cards:tag:{cats["id"]}:{tag}:{start}',
                                                     salt=f'retry{attempt}' if attempt else ''), batch, cats))
                break
            except ValueError:
                if attempt == retries:
                    raise
    return out


# ---------- entity canonicalization ----------

CANON_SYSTEM = (
    'You merge the different names of the same entity in one novel.\n'
    'Group the names that refer to the same character, place, animal, object or institution (e.g. a full name, a '
    'first name, a title with a surname). Keep different entities apart even if they share a surname. Return only '
    'groups of two or more names; a name with no other form is left out (it stays an entity of its own). A name may '
    'be in at most one group. "canonical" is the fullest form among the group names.')

CANON_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['groups'], 'properties': {'groups': {
    'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['canonical', 'names'],
                               'properties': {'canonical': {'type': 'string'},
                                              'names': {'type': 'array', 'items': {'type': 'string'}}}}}}}


def parse_canon(reply: str, names: list[str]) -> dict[str, str]:
    groups = json.loads(reply)['groups']
    out: dict[str, str] = {}
    for g in groups:
        for n in g['names']:
            if n in out:
                raise ValueError(f'canon: {n!r} is in more than one group')
            out[n] = g['canonical']
    extra = set(out) - set(names)
    if extra:
        raise ValueError(f'canon: unknown names {sorted(extra)[:5]}')
    return {n: out.get(n, n) for n in names}  # a name left out is an entity of its own


def canonicalize(names: list[str], transport, *, tag: str = '', retries: int = 1) -> dict[str, str]:
    names = sorted(set(names))
    user = 'Names:\n' + '\n'.join(names)
    for attempt in range(retries + 1):
        try:
            return parse_canon(transport.call('card_canon', CANON_SYSTEM, user, CANON_SCHEMA, f'cards:canon:{tag}',
                                              salt=f'retry{attempt}' if attempt else ''), names)
        except ValueError:
            if attempt == retries:
                raise
    return {}


# ---------- buckets ----------

def pairs_of(v: str, tags: dict[str, dict], canon: dict[str, str]) -> set[tuple[str, str]]:
    t = tags[v]
    return {(canon.get(e, e), t['category']) for e in t['entities']}


def scene_buckets(scene: dict, tags: dict[str, dict], canon: dict[str, str]) -> dict[tuple[str, str], dict]:
    """(entity, category) -> {'own': [own versions], 'book': [past versions]}: buckets of the scene that hold at least
    one own fact and one book fact. A changed own fact never meets its own prior version (a state transition)."""
    by_pair: dict[tuple[str, str], list[str]] = defaultdict(list)
    for v in scene['past']:
        for pair in pairs_of(v, tags, canon):
            by_pair[pair].append(v)
    out: dict[tuple[str, str], dict] = {}
    for own in scene['own']:
        prior = scene['prior'].get(own)
        for pair in pairs_of(own, tags, canon):
            book = [v for v in by_pair.get(pair, ()) if v != prior]
            if book:
                entry = out.setdefault(pair, {'own': [], 'book': list(dict.fromkeys(book))})
                entry['own'].append(own)
    return out


def candidates(scene: dict, tags, canon) -> set[str]:
    return {v for b in scene_buckets(scene, tags, canon).values() for v in b['book']}


# ---------- arbiter ----------

ARBITER_SYSTEM = (
    'You check a new scene of a novel for continuity errors against facts from earlier scenes.\n'
    'You get facts of the new scene (S…), facts of earlier scenes (B…, with the scene they come from) and groups of '
    'facts about the same entity and topic. Within each group, report every pair of a scene fact and a book fact that '
    'cannot both be true at the time of the new scene.\n'
    'Not contradictions: additions, refinements, different aspects of the same thing, and changes that time or later '
    'events explain (ages grow, a state recorded earlier may have changed). Report a change only if the facts say it '
    'cannot have happened.\n'
    'Use only the ids given. An empty list is a valid answer.')

ARBITER_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['pairs'], 'properties': {'pairs': {
    'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                               'required': ['scene_fact', 'book_fact', 'explanation'],
                               'properties': {'scene_fact': {'type': 'string'}, 'book_fact': {'type': 'string'},
                                              'explanation': {'type': 'string'}}}}}}


def arbiter_requests(buckets: dict, versions: dict[str, dict], limit: int = MAX_BOOK_FACTS) -> list[dict]:
    """Requests of one scene: buckets packed in order so that each request has at most `limit` book facts (a bucket
    larger than `limit` goes alone). Each request: user text and the S/B number -> version maps."""
    chunks, current, size = [], [], set()
    for pair in sorted(buckets):
        book = set(buckets[pair]['book'])
        if current and len(size | book) > limit:
            chunks.append(current)
            current, size = [], set()
        current.append(pair)
        size |= book
    if current:
        chunks.append(current)
    out = []
    for chunk in chunks:
        own = list(dict.fromkeys(v for p in chunk for v in buckets[p]['own']))
        book = list(dict.fromkeys(v for p in chunk for v in buckets[p]['book']))
        s = {f'S{i}': v for i, v in enumerate(own, 1)}
        b = {f'B{i}': v for i, v in enumerate(book, 1)}
        rs, rb = {v: k for k, v in s.items()}, {v: k for k, v in b.items()}
        lines = ['Facts of the new scene:'] + [f'{k}. {versions[v]["text"]}' for k, v in s.items()]
        lines += ['', 'Facts of earlier scenes:'] + [f'{k}. [{versions[v]["origin"]}] {versions[v]["text"]}'
                                                     for k, v in b.items()]
        lines += ['', 'Groups (entity / topic: scene facts vs book facts):']
        lines += [f'- {e} / {c}: ' + ', '.join(rs[v] for v in buckets[(e, c)]['own']) + ' vs '
                  + ', '.join(rb[v] for v in buckets[(e, c)]['book']) for e, c in chunk]
        texts = {k: versions[v]['text'] for k, v in {**s, **b}.items()}
        out.append({'user': '\n'.join(lines), 's': s, 'b': b, 'texts': texts})
    return out


_ID = re.compile(r'\s*\[?([SB]\d+)(?!\d)')


def _norm(text: str) -> str:
    return ' '.join((text or '').lower().split())


def _id(value: str, request: dict | None = None, kind: str = '') -> str:
    """The S…/B… number of an answer field. Models sometimes copy the whole line ("S5. Mrs. Lynde …") or only the
    fact text into it: a leading number wins, else the one fact of `kind` (S or B) whose text the field starts or is
    the start of (unique match only)."""
    m = _ID.match(value or '')
    if m:
        return m.group(1)
    if request and request.get('texts'):
        v = _norm(value)
        hits = [k for k, text in request['texts'].items() if k.startswith(kind) and v
                and (_norm(text).startswith(v) or v.startswith(_norm(text)))]
        if len(hits) == 1:
            return hits[0]
    return value or ''


def parse_pairs(reply: str, request: dict) -> list[dict]:
    """Pairs with known ids only (an unknown id is dropped, counted by the caller as `dropped`)."""
    out = []
    for p in json.loads(reply)['pairs']:
        s, b = _id(p['scene_fact'], request, 'S'), _id(p['book_fact'], request, 'B')
        if s in request['s'] and b in request['b']:
            out.append({'own': request['s'][s], 'book': request['b'][b], 'explanation': p['explanation']})
    return out


def finding(scene_id: str, pair: dict, versions: dict[str, dict], texts: dict[str, str]):
    """The stand Finding of a pair: error quote = the scene fact's quote, fact = the book fact's origin and quote."""
    from continuity_bench.check import Finding
    from continuity_bench import score
    own, book = versions[pair['own']], versions[pair['book']]
    error_quote, fact_quote = own.get('quote') or '', book.get('quote') or ''

    def present(quote, scene):
        return bool(quote) and scene in texts and bool(score._spans_in(score._norm(texts[scene]), quote))

    return Finding(scene=scene_id, error_quote=error_quote, fact_scene=book['origin'], fact_quote=fact_quote,
                   type='fact', explanation=pair['explanation'],
                   quotes_ok=present(error_quote, scene_id) and present(fact_quote, book['origin']))


def alarms(findings: list, baskets: dict[int, str], own_of: list[str], false_baskets) -> int:
    """False alarms: findings in `false_baskets`, several with the same scene fact (scene, own version) count once."""
    return len({(findings[i].scene, own_of[i]) for i, b in baskets.items() if b in false_baskets})
