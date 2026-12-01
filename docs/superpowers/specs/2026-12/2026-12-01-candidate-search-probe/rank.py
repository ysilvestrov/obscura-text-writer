"""Крок 2 офлайн-проби пошуку кандидатів: ранги потрібного факту проходу за різними способами пошуку.

Гіпотеза: лексичний перетин слів усієї сцени (відбір K1f@40) погано ранжує факти, коли їх сотні; пошук по уривках сцени,
за іменами персонажів чи за векторною близькістю ставить потрібний факт вище, тож N=40 вистачає і в других половинах книжок.

Мірило: для 12 помилок, де деталь є лише у фактах проходу (не в K1), — ранг найкращого потрібного факту серед фактів
проходу перед сценою помилки; частка помилок із рангом ≤ N (N = 10, 20, 40, 80). Старі 9 помилок (на них підібрано
N=40) і нові окремо.

Запуск інтерпретатором середовища RAG-стенда (sentence-transformers, моделі в його кеші HF):
    set HF_HOME=C:\\work\\bench\\rag-bench\\hf
    C:\\work\\bench\\rag-bench\\venv\\Scripts\\python.exe <цей файл> EXPORT.json [--no-dense]
Результат — results.json поруч і таблиця в stdout.
"""
import json
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parent
OLD = {'d01', 'd05', 'd13', 'd14', 'd19', 'd23', 'd24', 'd26', 'd27'}  # patches of head-55k-each (N=40 was tuned there)
NS = (10, 20, 40, 80)
# The stand's lexical rank (scripts/continuity_bench/selection.py): same stop words, word pattern and scoring.
STOP = set('''the and that with this from have had has was were been being they them their there then than what when
which while into onto upon your yours about after again before because could would should shall will just also very
said says only some such more most other over under same each much many like even ever never once here where whose
whom she her hers his him himself herself itself our ours out off for not but are its who how all any can did does
done one two three may might must well still yet too own made make makes'''.split())
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]+")
DENSE = {  # pinned revisions of scripts/memory_bench/embeddings.py (RAG bench)
    'e5-base': ('intfloat/multilingual-e5-base', 'd128750597153bb5987e10b1c3493a34e5a4502a', 'query: ', 'passage: '),
    'bge-m3': ('BAAI/bge-m3', '5617a9f61b028005a4858fdac845db406aefb181', '', ''),
}
WINDOW_WORDS = 120


def words(text: str) -> list[str]:
    return [w.lower().strip("'’-") for w in WORD.findall(text or '') if len(w) > 3 and w.lower() not in STOP]


def windows(text: str, size: int = WINDOW_WORDS) -> list[str]:
    """Scene split into paragraphs, long paragraphs cut into ~size-word pieces, short ones merged up to size."""
    out, cur = [], []
    for para in [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]:
        tokens = para.split()
        while len(tokens) > size:
            if cur:
                out.append(' '.join(cur))
                cur = []
            out.append(' '.join(tokens[:size]))
            tokens = tokens[size:]
        if len(cur) + len(tokens) > size and cur:
            out.append(' '.join(cur))
            cur = []
        cur += tokens
    if cur:
        out.append(' '.join(cur))
    return out


def idf_of(items) -> tuple[dict, dict]:
    docs = {i['claim']: set(words(i['text'])) for i in items}
    df = Counter(w for ws in docs.values() for w in ws)
    n = max(len(docs), 1)
    return docs, {w: math.log(1 + n / c) for w, c in df.items()}


def order(items, score) -> list[str]:
    """Claims by score, descending; ties by claim id (as the stand)."""
    return [i['claim'] for i in sorted(items, key=lambda i: (-score[i['claim']], i['claim']))]


def lexical(items, text) -> dict:
    docs, idf = idf_of(items)
    scene = set(words(text))
    return {c: sum(idf[w] for w in ws if w in scene) for c, ws in docs.items()}


def lexical_windows(items, text) -> dict:
    docs, idf = idf_of(items)
    parts = [set(words(w)) for w in windows(text)]
    return {c: max((sum(idf[w] for w in ws if w in p) for p in parts), default=0.0) for c, ws in docs.items()}


def bm25(items, text, k1=1.2, b=0.75) -> dict:
    """Facts as documents, the scene's words (with counts) as the query."""
    toks = {i['claim']: words(i['text']) for i in items}
    n = max(len(toks), 1)
    avg = sum(len(t) for t in toks.values()) / n or 1
    df = Counter(w for t in toks.values() for w in set(t))
    query = Counter(words(text))
    out = {}
    for c, t in toks.items():
        tf = Counter(t)
        s = 0.0
        for w, f in tf.items():
            if w in query:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * len(t) / avg)) * math.log(1 + query[w])
        out[c] = s
    return out


def name_pattern(names: list[str]) -> re.Pattern:
    return re.compile(r'\b(?:' + '|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r')\b')


def entities(items, text, characters) -> dict:
    """Shared characters (cast names and aliases) weighted by idf over the facts; lexical score breaks ties."""
    patterns = [name_pattern(names) for names in characters if names]
    in_scene = {k for k, p in enumerate(patterns) if p.search(text)}
    has = {i['claim']: {k for k in in_scene if patterns[k].search(i['text'])} for i in items}
    df = Counter(k for ks in has.values() for k in ks)
    n = max(len(items), 1)
    lex = lexical(items, text)
    top = max(lex.values(), default=0) + 1
    return {c: sum(math.log(1 + n / df[k]) for k in ks) * top + lex[c] for c, ks in has.items()}


def rrf(*scores, k: int = 60) -> dict:
    """Reciprocal rank fusion; equal scores share a rank (1 + the number of strictly higher scores), so a list of
    zero-score ties (BM25 for a short query) adds the same to all of them instead of an order by claim id."""
    out: dict = {}
    for s in scores:
        values = sorted(s.values(), reverse=True)
        first = {}
        for n, v in enumerate(values, start=1):
            first.setdefault(v, n)
        for c, v in s.items():
            out[c] = out.get(c, 0.0) + 1 / (k + first[v])
    return out


class Dense:
    def __init__(self, name: str):
        from sentence_transformers import SentenceTransformer
        model_id, revision, self.q, self.p = DENSE[name]
        self.model = SentenceTransformer(model_id, revision=revision, device='cpu')
        self.cache: dict[str, object] = {}

    def vectors(self, texts: list[str], prefix: str):
        todo = [t for t in dict.fromkeys(texts) if (prefix, t) not in self.cache]
        if todo:
            vecs = self.model.encode([prefix + t for t in todo], batch_size=32, normalize_embeddings=True,
                                     show_progress_bar=False)
            self.cache.update({(prefix, t): v for t, v in zip(todo, vecs)})
        return [self.cache[(prefix, t)] for t in texts]

    def score(self, items, text, whole: bool = False) -> dict:
        import numpy as np
        facts = np.stack(self.vectors([i['text'] for i in items], self.p))
        queries = np.stack(self.vectors([text] if whole else windows(text), self.q))
        sims = (facts @ queries.T).max(axis=1)
        return {i['claim']: float(s) for i, s in zip(items, sims)}


def round_robin(lists: list[list[str]]) -> list[str]:
    out, seen = [], set()
    for depth in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if depth < len(x) and x[depth] not in seen:
                seen.add(x[depth])
                out.append(x[depth])
    return out


PER_RECORD_K: dict[str, dict[str, int | None]] = {}  # method -> patch -> best rank of a needed fact in one query's list


def per_query(score_query, items, queries: list[str], needed=None, key=None) -> list[str]:
    """Each query (a record the checked scene produced) ranks the facts; candidates round-robin over the queries.
    With `needed` and `key`, also records k: the best rank of a needed fact within a single query's list (top-k per
    record keeps it)."""
    lists = [order(items, score_query(q)) for q in queries]
    if needed is not None:
        ranks = [best_rank(x, needed) for x in lists]
        PER_RECORD_K.setdefault(key[0], {})[key[1]] = min((r for r in ranks if r), default=None)
    return round_robin(lists)


def per_window(score_window, items, text) -> list[str]:
    """Each scene window ranks the facts on its own; the candidates are taken round-robin: every window's 1st, then
    every window's 2nd, ... (a fact already taken is skipped). This is the order a top-k-per-window union fills."""
    lists = [order(items, score_window(w)) for w in windows(text)]
    out, seen = [], set()
    for depth in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if depth < len(x) and x[depth] not in seen:
                seen.add(x[depth])
                out.append(x[depth])
    return out


def best_rank(ranked: list[str], needed: set[str]) -> int | None:
    return next((n for n, c in enumerate(ranked, start=1) if c in needed), None)


def main(path: str, dense: bool = True) -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = [r for r in data['rows'] if r['needed'] and not r['needed_in_k1']]
    methods = {
        'lexical (стенд)': lambda r: lexical(r['pass'], r['scene_text']),
        'lexical по уривках': lambda r: lexical_windows(r['pass'], r['scene_text']),
        'BM25': lambda r: bm25(r['pass'], r['scene_text']),
        'персонажі + lexical': lambda r: entities(r['pass'], r['scene_text'], data['characters']),
        'BM25 по уривках, по черзі': lambda r: per_window(lambda w: bm25(r['pass'], w), r['pass'], r['scene_text']),
        'BM25 за записами сцени, по черзі': lambda r: per_query(
            lambda q: bm25(r['pass'], q), r['pass'], [o['text'] for o in r['own']], set(r['needed']),
            ('BM25 за записами сцени', r['patch'])),
        'lexical за записами сцени, по черзі': lambda r: per_query(
            lambda q: lexical(r['pass'], q), r['pass'], [o['text'] for o in r['own']], set(r['needed']),
            ('lexical за записами сцени', r['patch'])),
        'оракул: BM25 за реченням помилки': lambda r: bm25(r['pass'], r['after']),
        'оракул: lexical за реченням помилки': lambda r: lexical(r['pass'], r['after']),
    }
    timings = {}
    if dense:
        for name in DENSE:
            t0 = time.time()
            model = Dense(name)
            timings[f'load {name}'] = round(time.time() - t0, 1)
            methods[f'{name} по уривках'] = (lambda m: lambda r: m.score(r['pass'], r['scene_text']))(model)
            if name == 'bge-m3':
                methods['bge-m3 уся сцена'] = (lambda m: lambda r: m.score(r['pass'], r['scene_text'], whole=True))(model)
                methods['RRF: BM25 + bge-m3 по уривках'] = (
                    lambda m: lambda r: rrf(bm25(r['pass'], r['scene_text']), m.score(r['pass'], r['scene_text'])))(model)
                methods['bge-m3 по уривках, по черзі'] = (
                    lambda m: lambda r: per_window(lambda w: m.score(r['pass'], w, whole=True), r['pass'], r['scene_text']))(model)
                methods['bge-m3 за записами сцени, по черзі'] = (
                    lambda m: lambda r: per_query(lambda q: m.score(r['pass'], q, whole=True), r['pass'],
                                                  [o['text'] for o in r['own']], set(r['needed']),
                                                  ('bge-m3 за записами сцени', r['patch'])))(model)
                methods['RRF: BM25 + bge-m3 за записами сцени, по черзі'] = (
                    lambda m: lambda r: per_query(lambda q: rrf(bm25(r['pass'], q), m.score(r['pass'], q, whole=True)),
                                                  r['pass'], [o['text'] for o in r['own']], set(r['needed']),
                                                  ('RRF: BM25 + bge-m3 за записами сцени', r['patch'])))(model)
                methods['оракул: bge-m3 за реченням помилки'] = (
                    lambda m: lambda r: m.score(r['pass'], r['after'], whole=True))(model)
    table = {}
    for name, fn in methods.items():
        t0 = time.time()
        got = {r['patch']: fn(r) for r in rows}
        ranks = {r['patch']: best_rank(got[r['patch']] if isinstance(got[r['patch']], list) else order(r['pass'], got[r['patch']]),
                                       set(r['needed'])) for r in rows}
        timings[name] = round(time.time() - t0, 1)
        table[name] = ranks
    out = {'export_label': data['label'], 'rows': [{'patch': r['patch'], 'old': r['patch'] in OLD,
                                                   'error_scene': r['error_scene'], 'pass_facts': len(r['pass']),
                                                   'own_records': len(r['own']),
                                                   'k1_records': len(r['k1'])} for r in rows],
           'ranks': table, 'per_record_k': PER_RECORD_K, 'timings_s': timings,
           'hits': {name: {group: {n: sum(1 for p, k in ranks.items() if k and k <= n and (group == 'all' or
                                                                                         (p in OLD) == (group == 'old')))
                                   for n in NS} for group in ('old', 'new', 'all')}
                    for name, ranks in table.items()}}
    (APP / 'results.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    patches = [r['patch'] for r in rows]
    n_old = sum(p in OLD for p in patches)
    print(f'{"спосіб":32} ' + ' '.join(f'{p:>5}' for p in patches) + f'   ≤40 old/{n_old} new/{len(patches) - n_old}   ≤80')
    for name, ranks in table.items():
        h = out['hits'][name]
        print(f'{name:32} ' + ' '.join(f'{(ranks[p] or "-"):>5}' for p in patches)
              + f'   {h["old"][40]:>5} {h["new"][40]:>9}   {h["all"][80]:>4}')
    print('pass facts:', ' '.join(f'{r["patch"]}:{len(r["pass"])}' for r in rows))
    print('own records:', ' '.join(f'{r["patch"]}:{len(r["own"])}' for r in rows))
    print('k на запис сцени (найкращий ранг потрібного факту в списку одного запису):')
    for name, ks in PER_RECORD_K.items():
        print(f'  {name:40} ' + ' '.join(f'{(ks.get(p) or "-"):>5}' for p in patches)
              + '   k≤3: ' + str(sum(1 for p in patches if ks.get(p) and ks[p] <= 3))
              + '  k≤5: ' + str(sum(1 for p in patches if ks.get(p) and ks[p] <= 5)))
    print('timings s:', timings)


if __name__ == '__main__':
    main(sys.argv[1], dense='--no-dense' not in sys.argv[2:])
