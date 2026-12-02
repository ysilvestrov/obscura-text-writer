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

def load_variants(path: Path = APP / 'variants.json') -> dict[str, dict]:
    """Bucket variants as data: name -> {'map': category -> group (None: as is, '*': one group), 'everywhere': set}."""
    raw = json.loads(path.read_text(encoding='utf-8'))['variants']
    return {name: {'name': name, 'map': v['map'], 'everywhere': set(v['everywhere'])} for name, v in raw.items()}


def _group(category: str, variant: dict | None) -> str:
    m = (variant or {}).get('map')
    return category if m is None else '*' if m == '*' else m[category]


def pairs_of(v: str, tags: dict[str, dict], canon: dict[str, str], variant: dict | None = None) -> set[tuple[str, str]]:
    t = tags[v]
    return {(canon.get(e, e), _group(t['category'], variant)) for e in t['entities']}


def scene_buckets(scene: dict, tags: dict[str, dict], canon: dict[str, str],
                  variant: dict | None = None) -> dict[tuple[str, str], dict]:
    """(entity, group) -> {'own': [own versions], 'book': [past versions]}: buckets of the scene that hold at least
    one own fact and one book fact. A group in `everywhere` meets every fact of the same entity, both ways. A bucket
    is shared by its own facts, so a prior version stays a candidate unless it is the prior of every own fact of the
    bucket; the pair (own fact, its own prior) is dropped from answers by `drop_transitions`."""
    everywhere = (variant or {}).get('everywhere') or set()
    by_pair: dict[tuple[str, str], list[str]] = defaultdict(list)
    by_entity: dict[str, list[str]] = defaultdict(list)
    for v in scene['past']:
        for pair in pairs_of(v, tags, canon, variant):
            by_pair[pair].append(v)
            by_entity[pair[0]].append(v)
    own_of: dict[tuple[str, str], list[str]] = {}
    for own in scene['own']:
        for pair in pairs_of(own, tags, canon, variant):
            own_of.setdefault(pair, []).append(own)
    out: dict[tuple[str, str], dict] = {}
    for (entity, group), owns in own_of.items():
        if group in everywhere:
            pool = by_entity.get(entity, [])
        else:
            pool = list(by_pair.get((entity, group), [])) + [v for g in sorted(everywhere)
                                                             for v in by_pair.get((entity, g), [])]
        priors = [scene['prior'].get(o) for o in owns]
        book = [v for v in dict.fromkeys(pool) if not all(p == v for p in priors)]
        if book:
            out[(entity, group)] = {'own': owns, 'book': book}
    return out


def candidates(scene: dict, tags, canon, variant: dict | None = None) -> set[str]:
    return {v for b in scene_buckets(scene, tags, canon, variant).values() for v in b['book']}


def drop_transitions(pairs: list[dict], prior: dict[str, str]) -> list[dict]:
    """Answers pairing an own fact with its own prior version are a state change, not a contradiction."""
    return [p for p in pairs if prior.get(p['own']) != p['book']]


def dedupe_pairs(pairs: list[dict]) -> list[dict]:
    """One pair (own fact, book fact) per scene: split requests may report the same pair twice. With confidence
    (iteration 3) the copy with the highest confidence wins, with its explanation; the order is the first one's."""
    best: dict[tuple, dict] = {}
    for p in pairs:
        k = (p['own'], p['book'])
        if k not in best or p.get('confidence', 0) > best[k].get('confidence', 0):
            best[k] = p
    return list(best.values())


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


ARBITER_V2_SYSTEM = ARBITER_SYSTEM.replace('Use only the ids given.', (
    'Different names or titles may refer to the same person; do not report such a pair unless the facts say they '
    'are different people.\n'
    'Report a conclusion drawn from arithmetic of dates, ages or durations only when both numbers are stated '
    'explicitly.\n'
    'A state recorded earlier may have changed between scenes even if the change was not recorded; report it only if '
    'the facts rule the change out.\n'
    'For each pair give confidence, an integer from 0 to 100: how likely it is that both facts really cannot be true '
    'at the same time. Give a high confidence only to a direct incompatibility of the same property.\n'
    'Use only the ids given.'))

ARBITER_V2_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['pairs'], 'properties': {'pairs': {
    'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                               'required': ['scene_fact', 'book_fact', 'explanation', 'confidence'],
                               'properties': {'scene_fact': {'type': 'string'}, 'book_fact': {'type': 'string'},
                                              'explanation': {'type': 'string'},
                                              'confidence': {'type': 'integer'}}}}}}

PROMPTS = {'v1': (ARBITER_SYSTEM, ARBITER_SCHEMA), 'v2': (ARBITER_V2_SYSTEM, ARBITER_V2_SCHEMA)}


def arbiter_requests(buckets: dict, versions: dict[str, dict], limit: int = MAX_BOOK_FACTS) -> list[dict]:
    """Requests of one scene: buckets packed in order so that each request has at most `limit` book facts (a bucket
    larger than `limit` is split into parts of at most `limit` with the same own facts). Each request: user text and
    the S/B number -> version maps."""
    split: dict[tuple[str, str], dict] = {}
    for (entity, group), b in buckets.items():
        if len(b['book']) <= limit:
            split[(entity, group)] = b
            continue
        for i in range(0, len(b['book']), limit):
            split[(entity, f'{group} (part {i // limit + 1})')] = {'own': b['own'], 'book': b['book'][i:i + limit]}
    buckets = split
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


def parse_pairs(reply: str, request: dict, scored: bool = False) -> list[dict]:
    """Pairs with known ids only (an unknown id is dropped, counted by the caller as `dropped`). `scored` (prompt v2):
    confidence is an integer 0-100, anything else becomes 50 (the middle band) and is flagged `bad_confidence`."""
    out = []
    for p in json.loads(reply)['pairs']:
        s, b = _id(p['scene_fact'], request, 'S'), _id(p['book_fact'], request, 'B')
        if s in request['s'] and b in request['b']:
            pair = {'own': request['s'][s], 'book': request['b'][b], 'explanation': p['explanation']}
            if scored:
                c = p.get('confidence')
                ok = isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 100
                pair['confidence'] = c if ok else 50
                if not ok:
                    pair['bad_confidence'] = True
            out.append(pair)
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


# ---------- iteration 3: routing and the filter judge ----------

LOW, HIGH, CROWD = 10, 90, 3  # owner thresholds: < LOW dropped, >= HIGH shown, CROWD middle findings call the judge
CONFIGS = ('A', 'B', 'C', 'D')
NO_TEXT = 'text not available: the fact comes from the book memory'


def route(pairs: list[dict], config: str) -> tuple[list[int], list[int]]:
    """Indexes of a scene's pairs shown without the judge and sent to the judge, by configuration (spec sec. 1):
    A all shown; B drops < LOW; C drops < LOW, shows >= HIGH, middle band shown when fewer than CROWD, else judged;
    D like C but the middle band is always judged."""
    if config == 'A':
        return list(range(len(pairs))), []
    kept = [i for i, p in enumerate(pairs) if p['confidence'] >= LOW]
    if config == 'B':
        return kept, []
    mid = [i for i in kept if pairs[i]['confidence'] < HIGH]
    high = [i for i in kept if pairs[i]['confidence'] >= HIGH]
    if config == 'C' and len(mid) < CROWD:
        return kept, []
    return high, mid


def key(pair: dict) -> str:
    return f"{pair['own']}|{pair['book']}"


def kept(pairs: list[dict], config: str, decisions: dict[str, str]) -> list[dict]:
    """Pairs a configuration shows: unjudged ones by `route`, judged ones unless the judge dropped them (a judged
    pair with no decision is kept)."""
    shown, judged = route(pairs, config)
    keep = set(shown) | {i for i in judged if decisions.get(key(pairs[i]), 'keep') != 'drop'}
    return [p for i, p in enumerate(pairs) if i in keep]


def kept_t(pairs: list[dict], t: int, decisions: dict[str, str]) -> list[dict]:
    """The single-threshold rule (iteration 4): confidence >= t is shown without the judge, everything below t goes
    to the judge and is shown unless it dropped it (no decision -> kept)."""
    return [p for p in pairs if p['confidence'] >= t or decisions.get(key(p), 'keep') != 'drop']


def paragraph(texts: dict[str, str], origin: str, quote: str | None) -> str:
    """The paragraph of `origin` holding `quote` (normalized as the stand matches quotes), else NO_TEXT."""
    from continuity_bench import score
    if not quote or origin not in texts:
        return NO_TEXT
    for par in (x.strip() for x in texts[origin].split('\n\n')):
        if par and score._present_in(score._norm(par), quote):
            return par
    return NO_TEXT


FILTER_SYSTEM = (
    'You review possible continuity errors that a checker found in a scene of a novel. Each finding pairs a fact of '
    'this scene with a fact of an earlier scene and says why they cannot both be true.\n'
    'Read the scene and, for each finding, the paragraph the earlier fact comes from. Decide keep or drop:\n'
    '- drop when both facts can be true: a change over time, the same person under another name or title, different '
    'aspects of the same thing, or the checker misread a fact;\n'
    '- keep when the scene really contradicts the earlier fact, or when you cannot rule the contradiction out.\n'
    'Answer for every finding by its number, with a short reason.')

FILTER_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['decisions'], 'properties': {
    'decisions': {'type': 'array', 'items': {
        'type': 'object', 'additionalProperties': False, 'required': ['n', 'decision', 'reason'],
        'properties': {'n': {'type': 'integer'}, 'decision': {'type': 'string', 'enum': ['keep', 'drop']},
                       'reason': {'type': 'string'}}}}}}


def filter_request(scene_id: str, pairs: list[dict], versions: dict[str, dict], texts: dict[str, str]) -> dict:
    """One request per (scene, repeat): findings in (own, book) order, so C and D send the same request for a scene.
    The arbiter's confidence is not shown."""
    items = sorted(pairs, key=lambda p: (p['own'], p['book']))
    lines = [f'SCENE (id: {scene_id})', '', texts.get(scene_id, NO_TEXT), '', 'FINDINGS']
    for n, p in enumerate(items, 1):
        own, book = versions[p['own']], versions[p['book']]
        lines += ['', f'{n}. Scene fact: {own["text"]} (quote: {own.get("quote") or "-"})',
                  f'   Earlier fact [{book["origin"]}]: {book["text"]} (quote: {book.get("quote") or "-"})',
                  f'   Paragraph of the earlier fact: {paragraph(texts, book["origin"], book.get("quote"))}',
                  f'   Checker: {p["explanation"]}']
    return {'user': '\n'.join(lines), 'keys': [key(p) for p in items]}


def _decisions(reply: str, n: int) -> dict[int, tuple[str, str]]:
    try:
        data = json.loads(reply)
        items = data['decisions']
    except (ValueError, KeyError, TypeError):
        return {}
    out = {}
    for d in items if isinstance(items, list) else ():
        num = d.get('n') if isinstance(d, dict) else None
        if (isinstance(num, int) and not isinstance(num, bool) and 1 <= num <= n
                and d.get('decision') in ('keep', 'drop') and num not in out):
            out[num] = (d['decision'], d.get('reason') if isinstance(d.get('reason'), str) else '')
    return out


def run_filter(transport, request: dict, label: str, salt: str,
               stage: str = 'card_filter') -> tuple[dict, int, dict]:
    """Decision per finding key, the undecided count and the judge's reason per key. A partial answer repeats the
    whole request once with salt `<salt>:retry1`; the first answer's decisions stay, the second fills the missing
    ones; still missing -> keep (counted, reason empty)."""
    n = len(request['keys'])
    got = _decisions(transport.call(stage, FILTER_SYSTEM, request['user'], FILTER_SCHEMA, label, salt=salt), n)
    if len(got) < n:
        second = _decisions(transport.call(stage, FILTER_SYSTEM, request['user'], FILTER_SCHEMA, label,
                                           salt=f'{salt}:retry1'), n)
        got = {**second, **got}
    out = {k: got[i][0] if i in got else 'keep' for i, k in enumerate(request['keys'], 1)}
    reasons = {k: got[i][1] if i in got else '' for i, k in enumerate(request['keys'], 1)}
    return out, n - len(got), reasons
