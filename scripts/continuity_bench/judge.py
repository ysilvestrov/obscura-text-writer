"""The judge of the continuity stand (brief 6.2a) and the human review of its baskets.

The judge model bins each finding that matched no patch and has honest quotes (`score.classify(...).pending`) into one of
`original, explained, no_conflict, vague, arguable`. `fabricated`, `duplicate`, `planted` and `wrong_fact_place` are
deterministic (score.py), never the judge's. Calls go through the stand Transport (paid, cached), label `judge:…`,
at most RETRIES + 1 answers per finding.

The human checks every `arguable`, every `original` and a random share of the rest (REVIEW_SHARE, seed REVIEW_SEED) in a
CSV holding only the two quotes, never more scene text. If the judge and the human disagree on more than
DISAGREEMENT_LIMIT of the checked rows, the human checks the rest too.
"""
import csv
import hashlib
import json
import math
import random
from pathlib import Path

from .check import Finding
from .score import BASKETS, JUDGE_BASKETS

STAGE = 'continuity_judge'
PROMPT_VERSION = 'judge_en_v1'
PROMPT_PATH = Path(__file__).with_name('prompts') / f'{PROMPT_VERSION}.txt'
RETRIES = 2
ALWAYS_REVIEWED = ('arguable', 'original')
REVIEW_SEED = 288
REVIEW_SHARE = 0.2
DISAGREEMENT_LIMIT = 0.10
REVIEW_FIELDS = ('id', 'judge_basket', 'scene', 'fact_scene', 'error_quote', 'fact_quote', 'type', 'explanation',
                 'human_basket')
JUDGE_SCHEMA = {
    'type': 'object',
    'properties': {
        'basket': {'type': 'string', 'enum': list(JUDGE_BASKETS)},
        'reason': {'type': 'string'},
    },
    'required': ['basket', 'reason'],
    'additionalProperties': False,
}


def judge_prompt() -> str:
    return PROMPT_PATH.read_text(encoding='utf-8')


def prompt_id() -> str:
    digest = hashlib.sha256(judge_prompt().replace('\r\n', '\n').encode('utf-8')).hexdigest()[:12]
    return f'{PROMPT_VERSION}@{digest}'


def _user(f: Finding, scene_text: dict[str, str]) -> str:
    parts = [f'ERROR SCENE (id: {f.scene})\n\n{scene_text.get(f.scene, "")}']
    if f.fact_scene != f.scene and f.fact_scene in scene_text:
        parts.append(f'FACT SCENE (id: {f.fact_scene})\n\n{scene_text[f.fact_scene]}')
    elif f.fact_scene != f.scene:
        parts.append(f'FACT SCENE (id: {f.fact_scene}): text not available, the fact quote comes from the story memory')
    else:
        parts.append('FACT PLACE: earlier in the error scene')
    parts.append(f'ERROR QUOTE: {f.error_quote}\nFACT QUOTE: {f.fact_quote}\nTYPE: {f.type}\n'
                 f'CHECKER EXPLANATION: {f.explanation}')
    return '\n\n'.join(parts)


def _parse(reply: str) -> str | None:
    try:
        data = json.loads(reply)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get('basket') not in JUDGE_BASKETS or not isinstance(data.get('reason'), str):
        return None
    return data['basket']


def judge(unmatched: list[Finding] | dict[int, Finding], scene_text: dict[str, str], transport) -> dict[int, str]:
    """Basket per finding id (the list index, or the key when a dict of finding id -> finding is given). Findings with
    quotes_ok False are skipped: they are `fabricated` by the deterministic check."""
    items = unmatched.items() if isinstance(unmatched, dict) else enumerate(unmatched)
    system, pid = judge_prompt(), prompt_id()
    out: dict[int, str] = {}
    for i, f in items:
        if not f.quotes_ok:
            continue
        label = f'judge:{pid}:{f.scene}:{i}'
        for attempt in range(RETRIES + 1):
            basket = _parse(transport.call(STAGE, system, _user(f, scene_text), JUDGE_SCHEMA, label,
                                           salt=f'retry{attempt}' if attempt else ''))
            if basket is not None:
                out[i] = basket
                break
        else:
            raise RuntimeError(f'no valid judge answer for finding {i} ({f.scene}) after {RETRIES + 1} answers')
    return out


def review_sample(judged: dict[int, str], seed: int = REVIEW_SEED) -> list[int]:
    """Ids the human checks: every `arguable` and `original`, plus ceil(REVIEW_SHARE × rest) of the judge's other
    baskets drawn with `random.Random(seed)`; sorted."""
    always = [i for i, b in judged.items() if b in ALWAYS_REVIEWED]
    rest = sorted(i for i, b in judged.items() if b not in ALWAYS_REVIEWED)
    drawn = random.Random(seed).sample(rest, math.ceil(REVIEW_SHARE * len(rest))) if rest else []
    return sorted(always + drawn)


def review_items(findings: list[Finding], judged: dict[int, str], ids: list[int]) -> list[dict]:
    """Rows for `export_review`: the two quotes and the explanation of each finding, no other scene text."""
    rows = []
    for i in ids:
        f = findings[i]
        rows.append({'id': i, 'judge_basket': judged.get(i, ''), 'scene': f.scene, 'fact_scene': f.fact_scene,
                     'error_quote': f.error_quote, 'fact_quote': f.fact_quote, 'type': f.type,
                     'explanation': f.explanation, 'human_basket': ''})
    return rows


def export_review(path: Path, items: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=REVIEW_FIELDS, extrasaction='ignore')
        writer.writeheader()
        for item in items:
            writer.writerow({key: item.get(key, '') for key in REVIEW_FIELDS})


def import_review(path: Path) -> dict[int, str]:
    """Human baskets by finding id; rows with an empty `human_basket` are skipped, an unknown basket is an error."""
    out = {}
    with Path(path).open(encoding='utf-8-sig', newline='') as handle:
        for row in csv.DictReader(handle):
            basket = (row.get('human_basket') or '').strip()
            if not basket:
                continue
            if basket not in BASKETS:
                raise ValueError(f'row {row.get("id")}: unknown basket {basket!r}')
            out[int(row['id'])] = basket
    return out


def disagreement(judge: dict[int, str], human: dict[int, str]) -> float:
    """Share of the human-checked findings where the judge's basket differs (0.0 when nothing was checked)."""
    checked = [i for i in human if i in judge]
    return sum(judge[i] != human[i] for i in checked) / len(checked) if checked else 0.0


def needs_full_review(share: float) -> bool:
    return share > DISAGREEMENT_LIMIT
