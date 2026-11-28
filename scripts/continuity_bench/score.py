"""Scoring of the continuity stand (task 8): findings against the planted patches, baskets, metrics, thresholds and the
diagnosis of missed patches (brief 5.3, 6.1, 6.2a, 6.3).

Matching is positional on normalized scene text (`patches.normalize`): a finding hits a patch when it is in the error
scene and its `error_quote` overlaps the span of the patch's `after` by at least `min(20, len(after))` characters. A
finding with reversed roles (error place = the patch's fact place, fact place = `after`, both quotes verbatim) is a hit
with failed localization. Baskets are deterministic where possible: `planted`, `wrong_fact_place`, `duplicate` and
`fabricated` (quotes_ok False) never come from the judge; the judge (judge.py) bins only the remaining findings.

Finding ids are the indexes of the findings list of one run, everywhere: baskets, the judge, the review CSV.
Metrics are computed per run (one repeat); `aggregate` gives mean / min / max / sd over repeats and the thresholds
apply to the means.
"""
import statistics
from dataclasses import dataclass, field

from storygen.memory.projection import candidate_events

from .check import MIN_QUOTE_CHARS, Finding
from .corpus import Scene
from .patches import TYPES, Patch, locate, normalize

BASKETS = ('planted', 'original', 'explained', 'no_conflict', 'vague', 'fabricated', 'duplicate', 'wrong_fact_place',
           'arguable')
JUDGE_BASKETS = ('original', 'explained', 'no_conflict', 'vague', 'arguable')
HIT_BASKETS = ('planted', 'wrong_fact_place')
# 6.2a: the false-alarm baskets (a control book has no patches, so `original` and `arguable` are its only non-alarms)
FALSE_ALARM_BASKETS = ('explained', 'no_conflict', 'vague', 'fabricated')
OVERLAP_CHARS = 20
PER_WORDS = 10_000
# Brief 6.3, approved by the owner 28.11.2026; never change. `recall_type` applies to each type with patches;
# `k0_recall_gain` is checked separately within and between books, and also passes with the same recall at lower cost.
THRESHOLDS = {
    'recall': ('>=', 0.80),
    'recall_between': ('>=', 0.70),
    'recall_type': ('>=', 0.60),
    'precision': ('>=', 0.70),
    'control_false_alarms_per_10k': ('<=', 1.0),
    'arguable_per_10k': ('<=', 1.0),
    'quote_honesty': ('>=', 1.00),
    'k0_recall_gain': ('>=', 0.15),
}
FOUND = 0  # diagnose: the patch was found with honest quotes and the right fact place, nothing was lost
_RANK = {'planted': 0, 'wrong_fact_place': 1}


def _needle(text: str) -> str:
    return normalize(text).strip()


def _spans(text: str, quote: str) -> list[tuple[int, int]]:
    """Every occurrence of the normalized quote in the normalized text, as [start, end)."""
    needle, norm = _needle(quote), normalize(text)
    found, start = [], 0
    while needle and (pos := norm.find(needle, start)) != -1:
        found.append((pos, pos + len(needle)))
        start = pos + 1
    return found


def _overlaps(text: str, quote: str, target: str) -> bool:
    """`quote` occurs in `text` overlapping an occurrence of `target` by at least min(20, len(target)) characters."""
    need = min(OVERLAP_CHARS, len(_needle(target)))
    targets = _spans(text, target)
    return need > 0 and any(min(e, te) - max(s, ts) >= need for s, e in _spans(text, quote) for ts, te in targets)


def _verbatim(text: str, quote: str) -> bool:
    needle = _needle(quote)
    return len(needle) >= MIN_QUOTE_CHARS and needle in normalize(text)


def _place(scenes: list[Scene], book: str, fragment: str) -> str | None:
    try:
        return locate(scenes, book, fragment)
    except ValueError:
        return None


def localized(f: Finding, p: Patch, scenes: list[Scene]) -> bool:
    """The fact place is right (brief: scene OR quote): the finding names the scene holding the patch's `fact_quote`,
    or its fact quote overlaps `fact_quote` (≥ min(20, len(fact_quote)) chars) in that scene, e.g. a memory record cited
    as `<book>:start`. When the fact scene is the error scene itself (a within-scene patch), naming the scene says
    nothing, so the quotes must overlap."""
    fact_scene = _place(scenes, p.fact_book, p.fact_quote)
    if fact_scene is None:
        return False
    text = next(s.text for s in scenes if s.id == fact_scene)
    overlap = _overlaps(text, f.fact_quote, p.fact_quote)
    if f.fact_scene == fact_scene and fact_scene != _place(scenes, p.book, p.after):
        return True
    return overlap


def _relation(f: Finding, p: Patch, scenes: list[Scene], texts: dict[str, str]) -> str | None:
    """'direct' (error place right), 'reversed' (roles swapped, both quotes verbatim) or None."""
    error_scene = _place(scenes, p.book, p.after)
    if error_scene is None:
        return None
    if f.scene == error_scene and _overlaps(texts[error_scene], f.error_quote, p.after):
        return 'direct'
    fact_scene = _place(scenes, p.fact_book, p.fact_quote)
    if (fact_scene is not None and f.scene == fact_scene and f.fact_scene == error_scene
            and _verbatim(texts[fact_scene], f.error_quote) and _verbatim(texts[error_scene], f.fact_quote)
            and _overlaps(texts[fact_scene], f.error_quote, p.fact_quote)
            and _overlaps(texts[error_scene], f.fact_quote, p.after)):
        return 'reversed'
    return None


@dataclass
class Classified:
    baskets: dict[int, str] = field(default_factory=dict)  # deterministic baskets by finding id
    hits: dict[str, int] = field(default_factory=dict)     # patch id -> finding id representing the hit
    pending: list[int] = field(default_factory=list)       # finding ids for the judge
    at_patch: set[int] = field(default_factory=set)        # further hits and fabricated findings at a patch's place


def classify(findings: list[Finding], patches: list[Patch], scenes: list[Scene]) -> Classified:
    """Deterministic baskets. Per patch, the best hit represents it (`planted` before `wrong_fact_place`, then the
    lower id); other hits of the patch are `duplicate`. A finding at a patch's error place with quotes_ok False is
    `fabricated`, not a hit. Unmatched findings: quotes_ok False → `fabricated`; the same error and fact places as an
    earlier unmatched finding (same scene, same fact scene, error quotes overlapping ≥ min(20, len)) → `duplicate`;
    the rest go to the judge."""
    texts = {s.id: s.text for s in scenes}
    out = Classified()
    candidates: dict[str, list[tuple[int, int]]] = {}  # patch id -> [(rank, finding id)]
    unmatched: list[int] = []
    for i, f in enumerate(findings):
        for p in patches:
            relation = _relation(f, p, scenes, texts)
            if relation is None:
                continue
            out.at_patch.add(i)
            if relation == 'direct' and not f.quotes_ok:
                out.baskets[i] = 'fabricated'
            else:
                ok = relation == 'direct' and localized(f, p, scenes)
                candidates.setdefault(p.id, []).append((_RANK['planted' if ok else 'wrong_fact_place'], i))
            break
        else:
            unmatched.append(i)
    for patch_id, items in candidates.items():
        items.sort()
        rank, best = items[0]
        out.hits[patch_id] = best
        out.baskets[best] = 'planted' if rank == 0 else 'wrong_fact_place'
        for _, other in items[1:]:
            out.baskets[other] = 'duplicate'
    kept: list[int] = []
    for i in unmatched:
        f = findings[i]
        if not f.quotes_ok:
            out.baskets[i] = 'fabricated'
        elif any(findings[k].scene == f.scene and findings[k].fact_scene == f.fact_scene and _overlaps(texts.get(f.scene, ''), f.error_quote, findings[k].error_quote)
                 for k in kept):
            out.baskets[i] = 'duplicate'
        else:
            kept.append(i)
    out.pending = kept
    return out


def match(findings: list[Finding], patches: list[Patch], scenes: list[Scene], *,
          duplicates: list | None = None) -> tuple[dict[str, Finding], list[Finding]]:
    """Patch id -> the finding that hits it, and the findings that match no patch. `duplicates`, when given, gets the
    further hits of an already hit patch. A fabricated finding at an error place is in neither (see `classify`)."""
    c = classify(findings, patches, scenes)
    hit_ids = set(c.hits.values())
    if duplicates is not None:
        duplicates.extend(findings[i] for i in sorted(c.at_patch - hit_ids) if c.baskets[i] == 'duplicate')
    rest = [f for i, f in enumerate(findings) if i not in c.at_patch]
    return {p: findings[i] for p, i in c.hits.items()}, rest


def final_baskets(c: Classified, judged: dict[int, str], human: dict[int, str] | None = None) -> dict[int, str]:
    """Deterministic baskets + the judge's for pending findings, overridden by the human's (pending findings only:
    deterministic baskets are not the judge's, so the review never sees them)."""
    foreign = sorted(set(human or {}) - set(c.pending))
    if foreign:
        raise ValueError(f'human baskets for findings outside the judged ones: {foreign}')
    missing = [i for i in c.pending if i not in judged and i not in (human or {})]
    if missing:
        raise ValueError(f'findings without a basket: {missing}')
    out = {**c.baskets, **{i: judged[i] for i in c.pending if i in judged}, **(human or {})}
    unknown = sorted({b for b in out.values() if b not in BASKETS})
    if unknown:
        raise ValueError(f'unknown baskets {unknown}')
    return out


def _share(num: int, den: int) -> float | None:
    return num / den if den else None


def _rate(count: int, words: int) -> float | None:
    return count * PER_WORDS / words if words else None


def metrics(findings: list[Finding], patches: list[Patch], scenes: list[Scene], baskets: dict[int, str], *,
            hits: dict[str, int], control: dict | None = None, usd: float | None = None,
            seconds: float | None = None) -> dict:
    """Metrics of one run on the patched books (6.1).

    - recall: patches whose hit finding ends in `planted` or `wrong_fact_place`; also within / between books and per
      type (only types that have patches).
    - precision: (planted + original + wrong_fact_place) / (all − duplicate − arguable), patched books only.
    - localization: planted / (planted + wrong_fact_place) over the hits.
    - quote_honesty: share of findings (patched and control) that are not `fabricated`.
    - control: {'findings', 'baskets', 'words'} of the unpatched books; false alarms = findings in the false-alarm
      baskets of 6.2a (FALSE_ALARM_BASKETS), per 10k control words; the raw count goes alongside.
    - arguable per 10k words: arguable findings of both runs over the words of both.
    - usd / seconds (supplied by the caller from its own accounting: the ledger has no durations and cached calls cost
      nothing) per 10k words and per book of `scenes`.
    Empty denominators give None."""
    counts = {b: 0 for b in BASKETS}
    for i in range(len(findings)):
        counts[baskets[i]] += 1
    found = {p.id for p in patches if p.id in hits and baskets.get(hits[p.id]) in HIT_BASKETS}

    def recall(subset: list[Patch]) -> float | None:
        return _share(sum(p.id in found for p in subset), len(subset))

    words = sum(s.words for s in scenes)
    books = len({s.book for s in scenes})
    control = control or {'findings': [], 'baskets': {}, 'words': 0}
    c_counts = {b: 0 for b in BASKETS}
    for i in range(len(control['findings'])):
        c_counts[control['baskets'][i]] += 1
    alarms = sum(c_counts[b] for b in FALSE_ALARM_BASKETS)
    every = len(findings) + len(control['findings'])
    planted, wrong = counts['planted'], counts['wrong_fact_place']
    return {
        'recall': recall(patches),
        'recall_within': recall([p for p in patches if p.scope == 'within']),
        'recall_between': recall([p for p in patches if p.scope == 'between']),
        'recall_type': {t: recall([p for p in patches if p.type == t]) for t in TYPES if any(p.type == t for p in patches)},
        'precision': _share(planted + counts['original'] + wrong, len(findings) - counts['duplicate'] - counts['arguable']),
        'localization': _share(planted, planted + wrong),
        'quote_honesty': 1.0 if not every else (every - counts['fabricated'] - c_counts['fabricated']) / every,
        'control_false_alarms': alarms,
        'control_findings': len(control['findings']),
        'control_false_alarms_per_10k': _rate(alarms, control['words']),
        'arguable': counts['arguable'] + c_counts['arguable'],
        'arguable_per_10k': _rate(counts['arguable'] + c_counts['arguable'], words + control['words']),
        'fabricated': counts['fabricated'] + c_counts['fabricated'],
        'baskets': counts,
        'control_baskets': c_counts,
        'patches': len(patches),
        'found': len(found),
        'words': words,
        'books': books,
        'usd': usd,
        'seconds': seconds,
        'usd_per_10k': None if usd is None else _rate(usd, words),
        'usd_per_book': None if usd is None or not books else usd / books,
        'seconds_per_10k': None if seconds is None else _rate(seconds, words),
        'seconds_per_book': None if seconds is None or not books else seconds / books,
    }


def aggregate(runs: list[dict]) -> dict:
    """Mean, min, max, population sd and count of every numeric metric over repeats (None values skipped); nested
    dicts (per type, baskets) are aggregated key by key."""
    keys = list(dict.fromkeys(k for run in runs for k in run))
    out = {}
    for key in keys:
        values = [run.get(key) for run in runs]
        if any(isinstance(v, dict) for v in values):
            out[key] = aggregate([v for v in values if isinstance(v, dict)])
            continue
        numbers = [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
        out[key] = ({'mean': statistics.fmean(numbers), 'min': min(numbers), 'max': max(numbers),
                     'sd': statistics.pstdev(numbers), 'n': len(numbers)} if numbers
                    else {'mean': None, 'min': None, 'max': None, 'sd': None, 'n': 0})
    return out


def means(agg: dict) -> dict:
    """The means of an `aggregate` result, in the shape of one run (for `passes`)."""
    return {k: (v['mean'] if 'mean' in v and not isinstance(v['mean'], dict) else means(v)) for k, v in agg.items()}


def _holds(value: float | None, op: str, limit: float) -> bool | None:
    if value is None:
        return None
    value = round(value, 9)  # a mean of three repeats may be 0.7999999999999998
    return value >= limit if op == '>=' else value <= limit


def _cost(run: dict):
    return run.get('usd_per_10k') if run.get('usd_per_10k') is not None else run.get('usd')


def passes(run: dict, k0: dict | None = None) -> dict[str, bool | None]:
    """Pass / fail of each threshold for one run or for the means of the repeats; None = not measured.
    Per type: `recall_type:<type>`. With `k0`: `k0_advantage_within` / `k0_advantage_between` — recall at least
    +0.15 over K0, or not lower at a strictly lower cost (usd per 10k words, else usd)."""
    out: dict[str, bool | None] = {}
    for key, (op, limit) in THRESHOLDS.items():
        if key == 'k0_recall_gain':
            continue
        if key == 'recall_type':
            for t, value in (run.get('recall_type') or {}).items():
                out[f'recall_type:{t}'] = _holds(value, op, limit)
            continue
        out[key] = _holds(run.get(key), op, limit)
    if k0 is not None:
        op, gain = THRESHOLDS['k0_recall_gain']
        for scope in ('within', 'between'):
            ours, theirs = run.get(f'recall_{scope}'), k0.get(f'recall_{scope}')
            if ours is None or theirs is None:
                out[f'k0_advantage_{scope}'] = None
                continue
            cost, k0_cost = _cost(run), _cost(k0)
            cheaper = cost is not None and k0_cost is not None and cost < k0_cost
            out[f'k0_advantage_{scope}'] = bool(_holds(ours - theirs, op, gain)) or (round(ours - theirs, 9) >= 0 and cheaper)
    return out


def _memory_before(built, scenes: list[Scene], scene_id: str):
    """The checker's memory before the scene: the previous scene's journal in the same book, the book start snapshot
    for the first scene of book 2+, otherwise empty (None)."""
    item = next(s for s in scenes if s.id == scene_id)
    earlier = sorted((s for s in scenes if s.book == item.book and s.index < item.index), key=lambda s: s.index)
    if earlier:
        return built.journals.get(earlier[-1].id)
    start = built.starts.get(item.book)
    return start[0] if start is not None else None


def _in_record(event, fact_quote: str) -> bool:
    fact = _needle(fact_quote).casefold()
    need = min(OVERLAP_CHARS, len(fact))
    for text in (event.quote, *event.supporting_quotes, event.text):
        if not text or not need:
            continue
        norm = _needle(text).casefold()
        if any(fact[i:i + need] in norm for i in range(len(fact) - need + 1)):
            return True
    return False


def diagnose(patch: Patch, built, check_inputs: dict, findings: list[Finding], scenes: list[Scene]) -> int | None:
    """Where a patch was lost (brief 5.3). `scenes` (the patched scenes) is an addition to the plan's signature: the
    error and fact scenes are located from them.

    - FOUND (0): a finding hits the patch with honest quotes and the right fact place;
    - 4: a finding is at the error place (or with reversed roles), but quotes_ok is False or the localization failed;
    - 3: the fact is in the error scene itself (memory not involved), or it reached the checker's input, no finding;
    - 1: no record of the memory before the error scene overlaps the patch's fact quote (memory building);
    - 2: such a record exists, but its claim id is not in `check_inputs[error_scene]['claim_ids']` (selection, budget).
    For K0 (`built` is None, no memory) a miss without any finding at the place returns None."""
    texts = {s.id: s.text for s in scenes}
    relations = [(f, _relation(f, patch, scenes, texts)) for f in findings]
    if any(r == 'direct' and f.quotes_ok and localized(f, patch, scenes) for f, r in relations):
        return FOUND
    if any(r is not None for _, r in relations):
        return 4
    if built is None:
        return None
    error_scene = locate(scenes, patch.book, patch.after)
    if locate(scenes, patch.fact_book, patch.fact_quote) == error_scene:
        return 3
    past = _memory_before(built, scenes, error_scene)
    claims = {claim for claim, event in (candidate_events(past).items() if past is not None else ())
              if _in_record(event, patch.fact_quote)}
    if not claims:
        return 1
    if not claims & set((check_inputs.get(error_scene) or {}).get('claim_ids', ())):
        return 2
    return 3
