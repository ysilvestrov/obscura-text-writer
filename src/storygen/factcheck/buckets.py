"""FACT-CHECK: buckets of facts about one entity, the arbiter requests over them and the reading of its answer."""
import re
from dataclasses import dataclass, field

from .models import Pair, Record, Tag, answer_list

MAX_BOOK_FACTS = 150
BAD_CONFIDENCE = 50  # the middle: an unreadable confidence neither hides a finding nor shows it as certain
LABELS = {
    'en': {'own': 'Facts of the new scene:', 'book': 'Facts of earlier scenes:',
           'groups': 'Groups (entity / topic: scene facts vs book facts):', 'vs': ' vs ', 'part': 'part'},
    'uk': {'own': 'Факти нової сцени:', 'book': 'Факти попередніх сцен:',
           'groups': 'Групи (сутність / тема: факти сцени проти фактів книжки):', 'vs': ' проти ', 'part': 'частина'},
}
_ID = re.compile(r'\s*\[?([SB]\d+)(?!\d)')


@dataclass(frozen=True)
class Bucket:
    own: list[str]
    book: list[str]


@dataclass(frozen=True)
class ArbiterRequest:
    user: str
    s: dict[str, str]
    b: dict[str, str]
    texts: dict[str, tuple[str, str]] = field(default_factory=dict)  # each fact as it is and as its line shows it
    buckets: dict[str, Bucket] = field(default_factory=dict)  # what a smaller request is cut from


def _entities(id: str, tags: dict[str, Tag], canon: dict[str, str]) -> list[str]:
    tag = tags.get(id)
    return list(dict.fromkeys(canon.get(name, name) for name in tag.entities)) if tag else []


def scene_buckets(own, past, prior: dict[str, str], tags: dict[str, Tag], canon: dict[str, str]) -> dict[str, Bucket]:
    """entity -> its own and book facts. A prior version stays a candidate unless it is the prior of every own fact of the
    bucket; the pair (own fact, its own prior) is dropped by `drop_transitions`."""
    pool: dict[str, list[str]] = {}
    for id in past:
        for entity in _entities(id, tags, canon):
            pool.setdefault(entity, []).append(id)
    owns: dict[str, list[str]] = {}
    for id in own:
        for entity in _entities(id, tags, canon):
            owns.setdefault(entity, []).append(id)
    out = {}
    for entity, ids in owns.items():
        priors = [prior.get(id) for id in ids]
        book = [id for id in dict.fromkeys(pool.get(entity, [])) if not all(p == id for p in priors)]
        if book:
            out[entity] = Bucket(ids, book)
    return out


def arbiter_requests(buckets: dict[str, Bucket], records: dict[str, Record], language: str, limit: int = MAX_BOOK_FACTS) -> list[ArbiterRequest]:
    """Buckets packed in order so that a request has at most `limit` book facts; a larger bucket is split."""
    words = LABELS[language]
    split: dict[tuple[str, str], Bucket] = {}
    for entity, bucket in buckets.items():
        if len(bucket.book) <= limit:
            split[entity, '*'] = bucket
            continue
        for i in range(0, len(bucket.book), limit):
            split[entity, f"* ({words['part']} {i // limit + 1})"] = Bucket(bucket.own, bucket.book[i:i + limit])
    chunks, current, size = [], [], set()
    for pair in sorted(split):
        book = set(split[pair].book)
        if current and len(size | book) > limit:
            chunks.append(current)
            current, size = [], set()
        current.append(pair)
        size |= book
    if current:
        chunks.append(current)
    return [_request([(pair, split[pair]) for pair in chunk], records, words) for chunk in chunks]


def _request(chunk, records, words) -> ArbiterRequest:
    own = list(dict.fromkeys(id for _, bucket in chunk for id in bucket.own))
    book = list(dict.fromkeys(id for _, bucket in chunk for id in bucket.book))
    s = {f'S{i}': id for i, id in enumerate(own, 1)}
    b = {f'B{i}': id for i, id in enumerate(book, 1)}
    rs, rb = {id: k for k, id in s.items()}, {id: k for k, id in b.items()}
    lines = [words['own']] + [f'{k}. {records[id].line}' for k, id in s.items()]
    lines += ['', words['book']] + [f'{k}. [{records[id].origin}] {records[id].line}' for k, id in b.items()]
    lines += ['', words['groups']]
    lines += [f'- {entity} / {topic}: ' + ', '.join(rs[id] for id in bucket.own) + words['vs'] + ', '.join(rb[id] for id in bucket.book)
              for (entity, topic), bucket in chunk]
    return ArbiterRequest('\n'.join(lines), s, b, {k: (records[id].text, records[id].line) for k, id in {**s, **b}.items()},
                          {entity: bucket for (entity, _), bucket in chunk})


def _norm(text: str) -> str:
    return ' '.join(text.lower().split())


def _id(value: str, request: ArbiterRequest, kind: str) -> str:
    """The S…/B… number of an answer field. Models sometimes copy the whole line or only the fact text into it: a leading
    number wins, else the one fact of `kind` whose text the field starts or is the start of."""
    match = _ID.match(value)
    if match:
        return match.group(1)
    text = _norm(value)
    hits = [k for k, forms in request.texts.items() if k.startswith(kind) and text
            and any(form.startswith(text) or text.startswith(form) for form in map(_norm, forms))]
    return hits[0] if len(hits) == 1 else value


def parse_pairs(raw: str, request: ArbiterRequest) -> list[Pair]:
    """Pairs with known ids only; an unknown id is dropped."""
    out = []
    for item in answer_list(raw, 'pairs'):
        fields = [item.get(k) for k in ('scene_fact', 'book_fact', 'explanation')]
        if not all(isinstance(value, str) for value in fields):
            raise ValueError('Пара арбітра не відповідає схемі')
        s, b = _id(fields[0], request, 'S'), _id(fields[1], request, 'B')
        if s in request.s and b in request.b:
            c = item.get('confidence')
            known = isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 100
            out.append(Pair(request.s[s], request.b[b], fields[2], c if known else BAD_CONFIDENCE))
    return out


def drop_transitions(pairs: list[Pair], prior: dict[str, str]) -> list[Pair]:
    """An own fact with its own earlier version is a state change, not a contradiction."""
    return [pair for pair in pairs if prior.get(pair.own) != pair.book]


def dedupe_pairs(pairs: list[Pair]) -> list[Pair]:
    """One pair per own and book fact: the copy with the highest confidence, in the place of the first one."""
    best: dict[tuple[str, str], Pair] = {}
    for pair in pairs:
        key = (pair.own, pair.book)
        if key not in best or pair.confidence > best[key].confidence:
            best[key] = pair
    return list(best.values())
