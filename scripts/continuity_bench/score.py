"""Scoring of the continuity stand (task 8): findings against the planted patches, baskets, metrics, thresholds and the
diagnosis of missed patches (brief 5.3, 6.1, 6.2a, 6.3).

Matching is positional on normalized scene text (`patches.normalize`): a finding hits a patch when it is in the error
scene and its `error_quote` overlaps the span of the patch's `after` by at least `min(20, len(after))` characters AND
intersects the changed span of the patch (the words of `after` that differ from `before`, word diff, `changed_spans`;
final review I4: a quote covering only the unchanged context of `after` is not a hit). A finding with reversed roles
(error place = the patch's fact place, fact place = `after` under the same two conditions, both quotes verbatim) is a
hit with failed localization. Baskets are deterministic where possible: `planted`, `wrong_fact_place`, `duplicate`,
`patch_echo` and `fabricated` (the words are not in the prose) never come from the judge; the judge (judge.py) bins only
the remaining findings.

`patch_echo` (final review I2): an unmatched finding whose fact quote is the planted text (overlaps a patch's `after`
under the same two conditions) and whose error place is later unchanged text. It is a true inconsistency of the patched
text, so it counts as correct in precision, but never in recall and never as `original` (the demo list); it skips the
judge and goes to the human review like a rule duplicate (`patch_echo` confirms it, a judge basket undoes it).

Finding ids are the indexes of the findings list of one run, everywhere: baskets, the judge, the review CSV.
Metrics are computed per run (one repeat); `aggregate` gives mean / min / max / sd over repeats and the thresholds
apply to the means.
"""
import re
import statistics
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache

from storygen.memory.projection import candidate_events

from .check import MIN_QUOTE_CHARS, Finding
from .corpus import Scene
from .patches import TYPES, Patch, normalize

BASKETS = ('planted', 'original', 'explained', 'no_conflict', 'vague', 'fabricated', 'duplicate', 'wrong_fact_place',
           'arguable', 'patch_echo')
JUDGE_BASKETS = ('original', 'explained', 'no_conflict', 'vague', 'arguable')
HIT_BASKETS = ('planted', 'wrong_fact_place')
# correct findings for precision: hits, true inconsistencies of the original, echoes of the planted text (I2)
CORRECT_BASKETS = ('planted', 'original', 'wrong_fact_place', 'patch_echo')
# 6.2a: the false-alarm baskets (a control book has no patches, so `original` and `arguable` are its only non-alarms)
FALSE_ALARM_BASKETS = ('explained', 'no_conflict', 'vague', 'fabricated')
OVERLAP_CHARS = 20
TEXT_OVERLAP_CHARS = 16  # a record's own claim text states the fact (diagnose step 1), with every name of the fact
_TOKEN = re.compile(r"[A-Za-z][A-Za-z'’]*|[.!?]")
BURIED = '1q'  # diagnose: the fact is only inside the quote of a memory record about something else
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


@lru_cache(maxsize=8192)
def _norm(text: str) -> str:
    """`patches.normalize`, memoized: scene texts are normalized once per process, not once per (finding, patch)."""
    return normalize(text)


def _needle(text: str) -> str:
    return _norm(text).strip()


def _spans_in(norm: str, quote: str) -> list[tuple[int, int]]:
    """Every occurrence of the normalized quote in the normalized text `norm`, as [start, end)."""
    needle = _needle(quote)
    found, start = [], 0
    while needle and (pos := norm.find(needle, start)) != -1:
        found.append((pos, pos + len(needle)))
        start = pos + 1
    return found


def _overlaps_in(norm: str, quote: str, target: str) -> bool:
    """`quote` occurs in the normalized text overlapping an occurrence of `target` by >= min(20, len(target)) chars."""
    need = min(OVERLAP_CHARS, len(_needle(target)))
    targets = _spans_in(norm, target)
    return need > 0 and any(min(e, te) - max(s, ts) >= need for s, e in _spans_in(norm, quote) for ts, te in targets)


def _overlaps(text: str, quote: str, target: str) -> bool:
    return _overlaps_in(_norm(text), quote, target)


def _shared(a: str, b: str) -> bool:
    """Two quotes share at least min(20, len) consecutive normalized characters (no scene text needed, e.g. a fact
    quote cited from a `<book>:start` memory record)."""
    a, b = _needle(a), _needle(b)
    need = min(OVERLAP_CHARS, len(a), len(b))
    return need > 0 and any(b[i:i + need] in a for i in range(len(b) - need + 1))


def _verbatim_in(norm: str, quote: str) -> bool:
    """The quote is long enough to be evidence (MIN_QUOTE_CHARS) and in the normalized text: the reversed-role match."""
    needle = _needle(quote)
    return len(needle) >= MIN_QUOTE_CHARS and needle in norm


def _present_in(norm: str, quote: str) -> bool:
    """Honesty (6.2a, final review I1): the words are in the prose, any length; an empty quote is not present. The
    15-character minimum is an attribution rule of `check.quotes_ok`, not of honesty."""
    needle = _needle(quote)
    return bool(needle) and needle in norm


_WORD = re.compile(r'\S+')


def changed_spans(before: str, after: str) -> list[tuple[int, int]]:
    """[start, end) spans of `_needle(after)` that the patch changed: a word diff of the normalized `before` and `after`
    (whole words, so a changed letter marks its word). A pure deletion marks the neighbouring word on each side. No
    change at all (a degenerate patch) gives the whole `after`."""
    old = [m.group() for m in _WORD.finditer(_needle(before))]
    words = list(_WORD.finditer(_needle(after)))
    if not words:
        return []
    spans = []
    for tag, _, _, j1, j2 in SequenceMatcher(None, old, [m.group() for m in words], autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        if j2 > j1:
            spans.append((words[j1].start(), words[j2 - 1].end()))
        else:
            lo, hi = max(j1 - 1, 0), min(j1, len(words) - 1)
            spans.append((words[lo].start(), words[hi].end()))
    return spans or [(0, words[-1].end())]


class _Index:
    """Normalized scene texts and the (error scene, fact scene) of each patch, computed once per scoring call."""

    def __init__(self, scenes: list[Scene], patches: list[Patch] = ()):
        self.scenes = scenes
        self.norm = {s.id: _norm(s.text) for s in scenes}
        self.order = {s.id: i for i, s in enumerate(scenes)}
        self.places: dict[str, tuple[str | None, str | None]] = {}
        self.changed: dict[str, list[tuple[int, int]]] = {}
        for p in patches:
            self.place_of(p)

    def locate(self, book: str, fragment: str) -> str | None:
        """`patches.locate` on the cached normalized texts; None instead of ValueError."""
        needle = _norm(fragment)
        if not needle:
            return None
        return next((s.id for s in self.scenes if s.book == book and needle in self.norm[s.id]), None)

    def place_of(self, p: Patch) -> tuple[str | None, str | None]:
        if p.id not in self.places:
            self.places[p.id] = (self.locate(p.book, p.after), self.locate(p.fact_book, p.fact_quote))
        return self.places[p.id]

    def changed_of(self, p: Patch) -> list[tuple[int, int]]:
        if p.id not in self.changed:
            self.changed[p.id] = changed_spans(p.before, p.after)
        return self.changed[p.id]

    def planted_spans(self, p: Patch, quote: str) -> list[tuple[int, int]]:
        """Occurrences of `quote` in the patch's error scene that overlap an occurrence of `after` by >= min(20,
        len(after)) characters and intersect its changed span (I4); [] when there is none."""
        error_scene, _ = self.place_of(p)
        if error_scene is None:
            return []
        norm = self.norm[error_scene]
        need = min(OVERLAP_CHARS, len(_needle(p.after)))
        if need <= 0:
            return []
        changed = self.changed_of(p)
        targets = _spans_in(norm, p.after)
        return [(s, e) for s, e in _spans_in(norm, quote)
                if any(min(e, te) - max(s, ts) >= need
                       and any(min(e, ts + ce) > max(s, ts + cs) for cs, ce in changed) for ts, te in targets)]

    def touches(self, p: Patch, quote: str) -> bool:
        """The quote touches (>= 1 character) an occurrence of the patch's `after` in its error scene: the loose link
        behind the `patch_id` column of the review CSV."""
        error_scene, _ = self.place_of(p)
        if error_scene is None:
            return False
        norm = self.norm[error_scene]
        return any(min(e, te) > max(s, ts) for s, e in _spans_in(norm, quote) for ts, te in _spans_in(norm, p.after))

    def honest(self, f: Finding) -> bool:
        """The words are in the prose (6.2a: a fabricated quote is one that is not in the prose): the error quote is in
        the finding's scene and the fact quote in some scene (memory quotes are prose quotes), normalized, any length
        (final review I1). The attribution (fact scene id, reading order, MIN_QUOTE_CHARS) is `quotes_ok`'s business."""
        return (_present_in(self.norm.get(f.scene, ''), f.error_quote)
                and any(_present_in(norm, f.fact_quote) for norm in self.norm.values()))


def _localized(f: Finding, p: Patch, index: _Index) -> bool:
    error_scene, fact_scene = index.place_of(p)
    if fact_scene is None:
        return False
    overlap = _overlaps_in(index.norm[fact_scene], f.fact_quote, p.fact_quote)
    if f.fact_scene == fact_scene and fact_scene != error_scene:
        return True
    return overlap


def localized(f: Finding, p: Patch, scenes: list[Scene]) -> bool:
    """The fact place is right (brief: scene OR quote): the finding names the scene holding the patch's `fact_quote`,
    or its fact quote overlaps `fact_quote` (>= min(20, len(fact_quote)) chars) in that scene, e.g. a memory record cited
    as `<book>:start`. When the fact scene is the error scene itself (a within-scene patch), naming the scene says
    nothing, so the quotes must overlap."""
    return _localized(f, p, _Index(scenes, [p]))


def _relation(f: Finding, p: Patch, index: _Index) -> str | None:
    """'direct' (error place right), 'reversed' (roles swapped, both quotes verbatim) or None."""
    error_scene, fact_scene = index.place_of(p)
    if error_scene is None:
        return None
    if f.scene == error_scene and index.planted_spans(p, f.error_quote):
        return 'direct'
    if (fact_scene is not None and f.scene == fact_scene and f.fact_scene == error_scene
            and _verbatim_in(index.norm[fact_scene], f.error_quote) and _verbatim_in(index.norm[error_scene], f.fact_quote)
            and _overlaps_in(index.norm[fact_scene], f.error_quote, p.fact_quote)
            and index.planted_spans(p, f.fact_quote)):
        return 'reversed'
    return None


def _echo(f: Finding, p: Patch, index: _Index) -> bool:
    """`patch_echo` (I2): the fact quote is the planted text of `p` (`planted_spans`, the I4 rule) and the error place
    is later unchanged text: a later scene in reading order, or the patch's error scene after the end of the planted
    occurrence."""
    error_scene, _ = index.place_of(p)
    spans = index.planted_spans(p, f.fact_quote)
    if not spans or f.scene not in index.order:
        return False
    if index.order[f.scene] > index.order[error_scene]:
        return True
    if f.scene != error_scene:
        return False
    norm = index.norm[error_scene]
    end = max(te for ts, te in _spans_in(norm, p.after) if any(min(e, te) > max(s, ts) for s, e in spans))
    return any(s >= end for s, _ in _spans_in(norm, f.error_quote))


@dataclass
class Classified:
    baskets: dict[int, str] = field(default_factory=dict)  # deterministic baskets by finding id
    hits: dict[str, int] = field(default_factory=dict)     # patch id -> finding id representing the hit
    pending: list[int] = field(default_factory=list)       # finding ids for the judge
    # every finding related to a patch: hits, their duplicates, fabricated findings at a patch's place
    at_patch: set[int] = field(default_factory=set)
    # unmatched findings merged into an earlier one (rule `duplicate`, reviewable: a human basket undoes the merge)
    duplicates: list[int] = field(default_factory=list)
    duplicate_of: dict[int, int] = field(default_factory=dict)  # rule duplicate id -> the finding it repeats
    echo: dict[int, str] = field(default_factory=dict)  # `patch_echo` finding id -> patch id (reviewable)
    # finding id -> patch id for every finding linked to a patch: hits and their duplicates, echoes, and any finding
    # whose quote touches a patch's `after` in its error scene (the `patch_id` column of the review CSV)
    patch_of: dict[int, str] = field(default_factory=dict)

    @property
    def patch_duplicates(self) -> list[int]:
        """Further hits of an already hit patch (not reviewable: the patch is counted once)."""
        return sorted(i for i in self.at_patch if self.baskets.get(i) == 'duplicate')

    @property
    def reviewable(self) -> list[int]:
        """Ids a human basket may be given to: the judged findings, the rule duplicates and the patch echoes."""
        return sorted(self.pending + self.duplicates + list(self.echo))


def classify(findings: list[Finding], patches: list[Patch], scenes: list[Scene]) -> Classified:
    """Deterministic baskets (6.2a).

    - `fabricated`: the words are not in the prose (error quote not in the finding's scene, or fact quote in no scene).
    - At a patch's error place with honest words: `planted` when quotes_ok and localized, else `wrong_fact_place` (a
      hit with failed localization, also for quotes_ok False from a wrong fact scene id or reading order). Reversed
      roles: `wrong_fact_place`. Per patch the best hit represents it (`planted` first, then the lower id); its other
      hits are `duplicate`. A finding is bound to the first patch (in `patches` order) it relates to.
    - Unmatched, honest words: `duplicate` of an earlier unmatched finding with the same scene and fact scene, error
      quotes overlapping in the scene and fact quotes sharing >= min(20, len) chars; else `patch_echo` when the fact
      quote is a patch's planted text and the error is later unchanged text (`_echo`, bound to the first such patch);
      otherwise pending for the judge (also when quotes_ok is False: the judge sees the misplaced fact).
    - `patch_of` links each finding to the patch it is bound to, or the first patch whose `after` one of its quotes
      touches in the patch's error scene (see `Classified.patch_of`)."""
    index = _Index(scenes, patches)
    out = Classified()
    candidates: dict[str, list[tuple[int, int]]] = {}  # patch id -> [(rank, finding id)]
    unmatched: list[int] = []
    for i, f in enumerate(findings):
        for p in patches:
            relation = _relation(f, p, index)
            if relation is None:
                continue
            out.at_patch.add(i)
            out.patch_of[i] = p.id
            if relation == 'direct' and not index.honest(f):
                out.baskets[i] = 'fabricated'
            else:
                ok = relation == 'direct' and f.quotes_ok and _localized(f, p, index)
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
        if not index.honest(f):
            out.baskets[i] = 'fabricated'
            continue
        norm = index.norm.get(f.scene, '')
        first = next((k for k in kept if findings[k].scene == f.scene and findings[k].fact_scene == f.fact_scene
                      and _overlaps_in(norm, f.error_quote, findings[k].error_quote)
                      and _shared(f.fact_quote, findings[k].fact_quote)), None)
        if first is not None:
            out.baskets[i] = 'duplicate'
            out.duplicates.append(i)
            out.duplicate_of[i] = first
            continue
        kept.append(i)  # echoes stay in `kept`: a repeated echo is a rule duplicate, not a second correct finding
        echo = next((p for p in patches if _echo(f, p, index)), None)
        if echo is not None:
            out.baskets[i] = 'patch_echo'
            out.echo[i] = echo.id
    out.pending = [i for i in kept if i not in out.echo]
    for i, f in enumerate(findings):
        if i in out.patch_of:
            continue
        if i in out.echo:
            out.patch_of[i] = out.echo[i]
            continue
        linked = next((p for p in patches if (f.scene == index.place_of(p)[0] and index.touches(p, f.error_quote))
                       or index.touches(p, f.fact_quote)), None)
        if linked is not None:
            out.patch_of[i] = linked.id
    return out


def match(findings: list[Finding], patches: list[Patch], scenes: list[Scene], *,
          duplicates: list | None = None) -> tuple[dict[str, Finding], list[Finding]]:
    """Patch id -> the finding that hits it, and the findings that match no patch. `duplicates`, when given, gets the
    further hits of an already hit patch. A fabricated finding at an error place is in neither (see `classify`)."""
    c = classify(findings, patches, scenes)
    if duplicates is not None:
        duplicates.extend(findings[i] for i in c.patch_duplicates)
    rest = [f for i, f in enumerate(findings) if i not in c.at_patch]
    return {p: findings[i] for p, i in c.hits.items()}, rest


HUMAN_BASKETS = JUDGE_BASKETS + ('duplicate', 'patch_echo')


def final_baskets(c: Classified, judged: dict[int, str], human: dict[int, str] | None = None) -> dict[int, str]:
    """Deterministic baskets + the judge's for pending findings, overridden by the human's. A human basket is allowed
    only for `c.reviewable` (judged findings and rule duplicates; a basket other than `duplicate` undoes the merge) and
    only from HUMAN_BASKETS. Whether the review is complete is `judge.unreviewed`'s check, surfaced by `metrics`."""
    human = human or {}
    foreign = sorted(set(human) - set(c.reviewable))
    if foreign:
        raise ValueError(f'human baskets for findings outside the reviewable ones: {foreign}')
    wrong = sorted(i for i, b in human.items() if b not in HUMAN_BASKETS)
    if wrong:
        raise ValueError(f'human baskets must be one of {HUMAN_BASKETS}: {wrong}')
    echo = sorted(i for i, b in human.items() if b == 'patch_echo' and i not in c.echo)
    if echo:
        raise ValueError(f'patch_echo is a rule basket; a human may only confirm it: {echo}')
    planted_original = sorted(i for i, b in human.items() if b == 'original' and i in c.echo)
    if planted_original:
        raise ValueError(f'a patch echo cites planted text, it is never an original inconsistency: {planted_original}')
    missing = [i for i in c.pending if i not in judged and i not in human]
    if missing:
        raise ValueError(f'findings without a basket: {missing}')
    out = {**c.baskets, **{i: judged[i] for i in c.pending if i in judged}, **human}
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
            seconds: float | None = None, unreviewed: list[int] | None = None) -> dict:
    """Metrics of one run on the patched books (6.1).

    - recall: patches whose hit finding ends in `planted` or `wrong_fact_place`; also within / between books and per
      type (only types that have patches).
    - precision: (planted + original + wrong_fact_place + patch_echo) / (all − duplicate − arguable), patched books
      only; `patch_echo` (I2) is correct but never a recall hit.
    - localization: planted / (planted + wrong_fact_place) over the hits.
    - quote_honesty: share of findings (patched and control) that are not `fabricated`.
    - control: {'findings', 'baskets', 'words'} of the unpatched books; false alarms = findings in the false-alarm
      baskets of 6.2a (FALSE_ALARM_BASKETS), per 10k control words; the raw count goes alongside.
    - arguable per 10k words: arguable findings of both runs over the words of both.
    - unreviewed: ids of the human review sample (`judge.unreviewed`, patched and control runs) still without a human
      basket; `review_complete` is False when any is left (the run is not valid for the gate), None when not given.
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
        'precision': _share(sum(counts[b] for b in CORRECT_BASKETS),
                            len(findings) - counts['duplicate'] - counts['arguable']),
        'localization': _share(planted, planted + wrong),
        'quote_honesty': 1.0 if not every else (every - counts['fabricated'] - c_counts['fabricated']) / every,
        'control_false_alarms': alarms,
        'control_findings': len(control['findings']),
        'control_false_alarms_per_10k': _rate(alarms, control['words']),
        'arguable': counts['arguable'] + c_counts['arguable'],
        'arguable_per_10k': _rate(counts['arguable'] + c_counts['arguable'], words + control['words']),
        'fabricated': counts['fabricated'] + c_counts['fabricated'],
        'patch_echo': counts['patch_echo'],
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
        'unreviewed': None if unreviewed is None else len(unreviewed),
        'review_complete': None if unreviewed is None else not unreviewed,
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


def _costs(run: dict, k0: dict):
    """Both costs in the same unit: usd per 10k words when both have it, else total usd when both have it, else None."""
    for key in ('usd_per_10k', 'usd'):
        if run.get(key) is not None and k0.get(key) is not None:
            return run[key], k0[key]
    return None, None


def passes(run: dict, k0: dict | None = None) -> dict[str, bool | None]:
    """Pass / fail of each threshold for one run or for the means of the repeats; None = not measured.
    Per type: `recall_type:<type>`. With `k0`: `k0_advantage_within` / `k0_advantage_between` — recall at least
    +0.15 over K0, or not lower at a strictly lower cost (usd per 10k words, else usd, the same unit for both).
    `review_complete`: the human review sample is fully checked (False = the run is not valid for the gate; a mean
    of repeats counts as complete only at 0 unreviewed)."""
    out: dict[str, bool | None] = {}
    for key, (op, limit) in THRESHOLDS.items():
        if key == 'k0_recall_gain':
            continue
        if key == 'recall_type':
            for t, value in (run.get('recall_type') or {}).items():
                out[f'recall_type:{t}'] = _holds(value, op, limit)
            continue
        out[key] = _holds(run.get(key), op, limit)
    left = run.get('unreviewed')
    out['review_complete'] = None if left is None else round(left, 9) == 0
    if k0 is not None:
        op, gain = THRESHOLDS['k0_recall_gain']
        for scope in ('within', 'between'):
            ours, theirs = run.get(f'recall_{scope}'), k0.get(f'recall_{scope}')
            if ours is None or theirs is None:
                out[f'k0_advantage_{scope}'] = None
                continue
            cost, k0_cost = _costs(run, k0)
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


def _names(fact_quote: str) -> set[str]:
    """Capitalized words of the quote that do not start a sentence (names: «Hopeton», «Bertha»), without a possessive."""
    names, start = set(), True
    for token in _TOKEN.findall(fact_quote):
        if token in '.!?':
            start = True
            continue
        if not start and token[0].isupper() and len(token) > 2:
            names.add(re.sub(r"['’]s$", '', token).casefold())
        start = False
    return names


def _in_record(event, fact_quote: str) -> str | None:
    """Where a memory record carries the patch fact: 'text' when its own claim text shares TEXT_OVERLAP_CHARS
    consecutive normalized characters with `fact_quote` and holds every name of it (a capitalized word inside the
    quote: «Hopeton», «Bertha»), 'quote' when only its quote or a supporting quote shares OVERLAP_CHARS (the fact is
    buried in the evidence of a record about something else), else None. The pilot of 29.11.2026 showed the second case
    is common: the product memory summarizes an event and keeps an incidental fact (a relation, a place name) only inside
    the long quote, so the checker barely sees it. A text sharing a phrase but losing an uncapitalized detail («with his
    grandmother» without «near the shore») still reads as 'text': the report lists the matched records for a hand check."""
    fact = _needle(fact_quote).casefold()
    if not fact:
        return None
    if event.text:
        need = min(TEXT_OVERLAP_CHARS, len(fact))
        norm = _needle(event.text).casefold()
        if (any(fact[i:i + need] in norm for i in range(len(fact) - need + 1))
                and all(name in norm for name in _names(fact_quote))):
            return 'text'
    need = min(OVERLAP_CHARS, len(fact))
    for text in (event.quote, *event.supporting_quotes):
        if not text:
            continue
        norm = _needle(text).casefold()
        if any(fact[i:i + need] in norm for i in range(len(fact) - need + 1)):
            return 'quote'
    return None


def matched_records(patch: Patch, built, scenes: list[Scene], limit: int = 3) -> list[list[str]]:
    """[(where, claim text)] of the memory records before the error scene that carry the patch fact (`_in_record`),
    text matches first: the evidence behind a 1q or 3 diagnosis, for the report's hand check. Empty for K0, a
    same-scene fact or an unplaced patch."""
    if built is None:
        return []
    index = _Index(scenes, [patch])
    error_scene, fact_scene = index.place_of(patch)
    if error_scene is None or fact_scene is None or error_scene == fact_scene:
        return []
    past = _memory_before(built, scenes, error_scene)
    found = [[place, event.text or ''] for event in (candidate_events(past).values() if past is not None else ())
             if (place := _in_record(event, patch.fact_quote))]
    return sorted(found, key=lambda item: item[0] != 'text')[:limit]


def diagnose(patch: Patch, built, check_inputs: dict, findings: list[Finding], scenes: list[Scene]) -> int | str | None:
    """Where a patch was lost (brief 5.3). `scenes` (the patched scenes) is an addition to the plan's signature: the
    error and fact scenes are located from them.

    - FOUND (0): a finding hits the patch with honest quotes and the right fact place;
    - 4: a finding is at the error place (or with reversed roles), but its words are not in the prose, quotes_ok is
      False or the localization failed;
    - 3: the fact is in the error scene itself (memory not involved), or it reached the checker's input, no finding;
    - 1: no record of the memory before the error scene carries the patch's fact (memory building);
    - BURIED ('1q', memory building too): no record states the fact in its claim text, but the fact sits inside the
      quote of a record about something else (`_in_record`); counted apart from 3 so a fact the memory did not record
      as its own claim is not read as a checker miss;
    - 2: such a record exists, but its claim id is not in `check_inputs[error_scene]['claim_ids']` (selection, budget).
    For K0 (`built` is None, no memory) a miss without any finding at the place returns None.
    Step 1 is a heuristic: a record states the fact when its claim text shares TEXT_OVERLAP_CHARS consecutive
    normalized characters with `fact_quote` (a name or a short phrase); a paraphrase reads as 1 or BURIED, and a text
    sharing a phrase but losing the detail (e.g. «with his grandmother» without «near the shore») still reads as 3. The
    gate run checks each miss by hand (brief 9).
    Call cost: the scene texts are normalized once (memoized), so diagnosing every patch of a run stays in seconds."""
    index = _Index(scenes, [patch])
    relations = [(f, _relation(f, patch, index)) for f in findings]
    if any(r == 'direct' and f.quotes_ok and index.honest(f) and _localized(f, patch, index) for f, r in relations):
        return FOUND
    if any(r is not None for _, r in relations):
        return 4
    if built is None:
        return None
    error_scene, fact_scene = index.place_of(patch)
    if error_scene is None or fact_scene is None:
        raise ValueError(f'patch {patch.id}: error or fact place not found in the scenes')
    if fact_scene == error_scene:
        return 3
    past = _memory_before(built, scenes, error_scene)
    where = {claim: _in_record(event, patch.fact_quote)
             for claim, event in (candidate_events(past).items() if past is not None else ())}
    claims = {claim for claim, place in where.items() if place == 'text'}
    if not claims:
        return BURIED if any(place == 'quote' for place in where.values()) else 1
    if not claims & set((check_inputs.get(error_scene) or {}).get('claim_ids', ())):
        return 2
    return 3
