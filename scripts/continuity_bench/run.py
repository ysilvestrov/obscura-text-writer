"""CLI of the continuity stand (task 9): cost plan, paid run, report and the one-shot held-out gate.

    python scripts/continuity_bench/run.py --plan  --set dev --configs K0,K1 [--subset first-40k] [--repeats N]
    python scripts/continuity_bench/run.py --paid  --set dev --configs K0,K1 --label dev-k1
    python scripts/continuity_bench/run.py --report dev-k1
    python scripts/continuity_bench/run.py --gate  --set heldout --configs K0,K3 --repeats 3 --label gate-1

One phase list (`phases`) drives both the plan (priced) and the paid run (executed), so they cannot drift apart:
memory/cards/plans build for the patched books and for the control (the same books without patches), the check of
each config × repeats, one control check per config (false alarms, brief 6.2a), K0 × repeats, the judge.

Everything a run writes lives under ROOT (outside the repository): ROOT/runs/<label>/{run.json, calls.jsonl,
results.json, review.csv}; the report prints numbers and ids only, never scene text or quotes.
Single process only: the stand ledger (ROOT/spend.json) has no lock.
"""
import argparse
import csv
import hashlib
import json
import pickle
import math
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

_HERE = Path(__file__).resolve().parent
for _path in (_HERE.parent, _HERE.parents[1] / 'src'):  # `python scripts/continuity_bench/run.py` without PYTHONPATH
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from bench_paths import legacy_guard  # noqa: E402
from continuity_bench import check as check_mod  # noqa: E402
from continuity_bench import judge as judge_mod  # noqa: E402
from continuity_bench import k0 as k0_mod  # noqa: E402
from continuity_bench import fact_pass, mirror  # noqa: E402
from continuity_bench.check import Finding, run_check  # noqa: E402
from continuity_bench.corpus import ROOT, Scene, fetch, load_manifest, split_scenes  # noqa: E402
from continuity_bench.inputs import CARD_CONFIGS, CAST_CONFIGS, CONFIGS, build_series, code_hash, plan_prompt, prompt_hash  # noqa: E402
from continuity_bench.k0 import run_k0  # noqa: E402
from continuity_bench.ledger import CAP_USD, BudgetExceeded, Ledger, prices  # noqa: E402
from continuity_bench.patches import Patch, apply_patches, load_patches, locate, validate_patches  # noqa: E402
from continuity_bench.score import (BURIED, Classified, aggregate, classify, diagnose, final_baskets,  # noqa: E402
                                    matched_records, means, metrics, passes, THRESHOLDS)
from continuity_bench.transport import SCOPE, Transport  # noqa: E402
from storygen.generation.prompts import role_prompt  # noqa: E402
from storygen.language import load_prompt  # noqa: E402

DEV_DIR = _HERE.parents[1] / 'docs' / 'research' / 'data' / 'continuity'
DEFAULT_MODEL = 'claude-sonnet-5-5'
SUBSETS = {'first-40k': 40_000}
HEAD_EACH = re.compile(r'^head-(\d+)k-each$')  # the first N thousand words of every book, in series order


def subset_arg(value: str) -> str:
    if value in SUBSETS or HEAD_EACH.match(value):
        return value
    raise argparse.ArgumentTypeError(f'subset must be one of {", ".join(SUBSETS)} or head-<N>k-each')


ORDER = ('K1', 'K4', 'K1f', 'K2u', 'K2', 'K3')  # build order: K4 and K1f reuse the K1 memory requests, K3 the K2 ones
ALL_CONFIGS = ('K0',) + CONFIGS
MEMORY_GROUP = {'K1': 'plain', 'K4': 'plain', 'K1f': 'plain', 'K2u': 'raw', 'K2': 'cast', 'K3': 'cast'}
PARTNER = {'K4': 'K1', 'K1f': 'K1', 'K3': 'K2'}  # same memory requests (plan dedup; paid costs come from the cache-key record)
GATE_REPEATS = 3
PASS_CALL_USD = Decimal('0.052')  # mean cost of a Sonnet 5.5 stable-facts pass call (PR #376), plan assumption
TOKENS_PER_WORD = 1.3
CHARS_PER_TOKEN = 3
EXTRACT_GROUP_WORDS = 5000  # storygen.characters.extract_plan.DEFAULT_GROUP_WORDS

# Labelled assumptions for the plan when no measured calls of the model/effort exist (tokens per call).
ASSUMPTIONS = {
    'memory': {'prompt': 5000, 'per_earlier_scene': 250, 'out': 2500, 'thinking': 2000},
    'character_extract': {'prompt': 4000, 'out': 4000, 'thinking': 2000},
    'scene_plan': {'out': 500, 'thinking': 500},
    'continuity_check': {'memory_per_earlier_scene': 250, 'cards': 1500, 'out': 600, 'thinking': 2000},
    'k0_check': {'out': 6000, 'thinking': 10000},
    'k0_summary': {'out': 2700, 'thinking': 1000},
    'continuity_judge': {'findings_per_10k_words': 3, 'out': 150, 'thinking': 800},
}


def product_auditor_role(model: str, effort: str | None):
    """The product auditor (Ревізор) of a story with no saved auditor: `auditor_settings.resolve_auditor` borrows the
    editor's provider and the planner's limits. Editor and planner are unconfigured here, so they take the product's
    default for an unconfigured role (`chat_stages.chat_role_settings`, the path `default_memory_role` mirrors:
    CHAT_CONTEXT_TOKENS / CHAT_MAX_OUTPUT_TOKENS, default max_input_chars) with the stand's anthropic provider."""
    from storygen.application.chat_stages import CHAT_CONTEXT_TOKENS, CHAT_MAX_OUTPUT_TOKENS
    from storygen.generation.auditor_settings import resolve_auditor
    from storygen.providers.models import ProviderSettings, RoleSettings
    provider = ProviderSettings(provider='anthropic', model=model, response_mode='json_schema', anthropic_effort=effort)
    role = RoleSettings(provider=provider, context_tokens=CHAT_CONTEXT_TOKENS, max_output_tokens=CHAT_MAX_OUTPUT_TOKENS)
    return resolve_auditor({'editor': role, 'planner': role})


def product_char_budget(model: str, effort: str | None) -> int:
    """Default memory budget of K1-K3: the product auditor's input limit in characters (`max_input_chars`).

    The product audit (`generation/audit_context.py`) does not run MEMORY-SELECT: the prose link carries the full memory
    projection (`context.memory_projection` -> `project_memory`) and the audit is refused (AuditUnavailable) when the
    whole request exceeds `max_input_chars` or `context_tokens - max_output_tokens`. The stand keeps MEMORY-SELECT and
    uses that character limit as its budget (ruling 28.11.2026)."""
    return product_auditor_role(model, effort).max_input_chars


class Refused(RuntimeError):
    """A deliberate refusal (gate, budget, arguments); exit code 2, budget 3."""

    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- corpus

@dataclass
class Corpus:
    name: str
    series: str
    books: list
    patched: list[Scene]
    control: list[Scene]
    patches: list[Patch]
    cast: dict | None
    bible: str | None
    files: dict
    subset: str | None
    dropped_patches: int = 0


def set_files(name: str) -> dict:
    if name == 'dev':
        base = DEV_DIR
        return {'dir': base, 'manifest': base / 'manifest.json', 'patches': base / 'patches-dev.jsonl'}
    if name == 'heldout':
        base = Path(ROOT) / 'heldout'
        return {'dir': base, 'manifest': base / 'manifest-heldout.json', 'patches': base / 'patches-heldout.jsonl'}
    raise Refused(f'unknown set {name!r}')


def _sha_file(path: Path | None) -> str | None:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest() if path and Path(path).exists() else None


def load_corpus(name: str, subset: str | None) -> Corpus:
    files = set_files(name)
    series = load_manifest(files['manifest'])
    if len(series) != 1:
        raise Refused(f'the {name} manifest must hold exactly one series, found {len(series)}')
    (key, books), = series.items()
    files['cast'] = files['dir'] / f'cast-{key}.json'
    files['bible'] = files['dir'] / f'bible-{key}.md'
    originals = {book.key: fetch(book, Path(ROOT)) for book in books}
    patches = load_patches(files['patches'])
    texts = apply_patches(originals, patches)
    patched = [s for book in books for s in split_scenes(book.key, texts[book.key])]
    control = [s for book in books for s in split_scenes(book.key, originals[book.key])]
    validate_patches(patched, {b.key: b.order for b in books}, patches, originals)
    dropped = 0
    if subset:
        head = HEAD_EACH.match(subset)
        kept = []
        for group in ([[s for s in patched if s.book == b.key] for b in books] if head else [patched]):
            limit, total = (int(head.group(1)) * 1000 if head else SUBSETS[subset]), 0
            for s in group:
                if total >= limit:
                    break
                kept.append(s)
                total += s.words
        ids = {s.id for s in kept}
        patched, control = kept, [s for s in control if s.id in ids]
        reachable = []
        for p in patches:
            try:
                locate(patched, p.book, p.after), locate(patched, p.fact_book, p.fact_quote)
            except ValueError:
                continue
            reachable.append(p)
        dropped, patches = len(patches) - len(reachable), reachable
    cast = json.loads(files['cast'].read_text(encoding='utf-8')) if files['cast'].exists() else None
    bible = files['bible'].read_text(encoding='utf-8') if files['bible'].exists() else None
    return Corpus(name, key, books, patched, control, patches, cast, bible, files, subset, dropped)


# ---------------------------------------------------------------- identity, gate

def _lf_sha(text: str) -> str:
    return hashlib.sha256(text.replace('\r\n', '\n').encode('utf-8')).hexdigest()


def k0_prompt_id() -> str:
    return f'{k0_mod.PROMPT_VERSION}@{_lf_sha(k0_mod.PROMPT_PATH.read_text(encoding="utf-8"))[:12]}'


def code_version() -> str:
    """inputs.code_hash() (mirrored product modules + build modules) plus every stand module and prompt."""
    digest = hashlib.sha256(code_hash().encode('ascii'))
    for path in sorted(_HERE.glob('*.py')) + sorted((_HERE / 'prompts').glob('*.txt')):
        digest.update(path.name.encode('utf-8') + b'\0' + path.read_bytes().replace(b'\r\n', b'\n') + b'\0')
    return digest.hexdigest()


def _hash(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode('utf-8')).hexdigest()


def build_prompts_digest(model: str, effort: str | None) -> str:
    """SHA-256 of the product resource prompts the builds send (memory role prompt, `character_extract_v2`) and the
    stand plan prompt: they are edited in place under the same version name, and neither inputs.code_hash nor
    code_version reads them."""
    from storygen.providers.models import ProviderSettings
    provider = ProviderSettings(provider='anthropic', model=model, response_mode='json_schema', anthropic_effort=effort)
    memory = role_prompt('memory', mirror.memory_role(provider), mirror.LANGUAGE)
    extract = load_prompt('character_extract_v2', mirror.LANGUAGE)
    return _lf_sha(memory + '\0' + extract + '\0' + plan_prompt())


def identity(args, corpus: Corpus) -> dict:
    """`basis`: what a phase's answers depend on; `hash`: basis + configs + repeats (the gate hash)."""
    basis = {
        'set': corpus.name, 'subset': corpus.subset, 'model': args.model, 'effort': args.effort,
        'char_budget': args.char_budget, 'code': code_version(), 'memory_response_mode': mirror.MEMORY_RESPONSE_MODE,
        'build_prompts': build_prompts_digest(args.model, args.effort), 'check_prompt': check_mod.prompt_id(),
        'judge_prompt': judge_mod.prompt_id(), 'k0_prompt': k0_prompt_id(),
        'patches_sha256': _sha_file(corpus.files['patches']), 'manifest_sha256': _sha_file(corpus.files['manifest']),
        'cast_sha256': _sha_file(corpus.files['cast']), 'bible_sha256': _sha_file(corpus.files['bible']),
    }
    if 'K1f' in args.configs:
        basis.update(pass_model=args.pass_model, pass_effort=args.pass_effort, pass_id=fact_pass.pass_id())
    if getattr(args, 'memory_failure', 'stop') != 'stop':
        basis['memory_failure'] = args.memory_failure
    if getattr(args, 'fact_select', None) is not None:
        basis['fact_select'] = args.fact_select
    if getattr(args, 'fact_rank_file', None):
        basis['fact_rank_sha256'] = _sha_file(Path(args.fact_rank_file))
    if getattr(args, 'check_model', None):
        basis.update(check_model=args.check_model, check_effort=args.check_effort)
    if getattr(args, 'check_scenes', 'all') != 'all':
        basis.update(check_scenes=args.check_scenes, control_sample=args.control_sample)
    full = {**basis, 'configs': list(args.configs), 'repeats': args.repeats}
    if getattr(args, 'build_only', False):
        full['build_only'] = True
    # Builds do not read the check/judge/K0 prompts, the check budget nor the scoring code: the build cost memo is keyed
    # like the built-series pickle (inputs.code_hash), so it survives check-prompt and scoring iterations.
    check_only = ('check_prompt', 'judge_prompt', 'k0_prompt', 'char_budget', 'fact_select', 'check_model', 'check_effort',
                  'check_scenes', 'control_sample', 'fact_rank_sha256')
    build = {k: v for k, v in basis.items() if k not in check_only}
    build['code'] = code_hash()
    return {'basis': basis, 'basis_hash': _hash(basis)[:16], 'build_hash': _hash(build)[:16], 'items': full,
            'hash': _hash(full)}


def _commit() -> str | None:
    try:
        return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=_HERE, capture_output=True, text=True,
                              timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def gate_marker() -> Path:
    return Path(ROOT) / 'heldout' / 'GATE_USED'


def check_gate(args, ident: dict) -> dict | None:
    """Refuses a gate that cannot run; returns the existing marker for an identical-hash resume, else None."""
    if args.set != 'heldout':
        raise Refused('--gate runs on --set heldout only')
    build_only = bool(getattr(args, 'build_only', False))
    if not build_only and args.repeats != GATE_REPEATS:
        raise Refused(f'--gate needs --repeats {GATE_REPEATS}')
    if args.subset:
        raise Refused('--gate runs on the full held-out set; drop --subset')
    marker = gate_marker()
    if marker.exists():
        try:
            used = json.loads(marker.read_text(encoding='utf-8'))
        except ValueError as exc:
            raise Refused(f'{marker} is corrupt; the held-out set counts as used — inspect it by hand') from exc
        if used.get('hash') != ident['hash'] or (used.get('mode') == 'build-only') != build_only:
            raise Refused(f'held-out set already used by run {used.get("label")!r} (hash {str(used.get("hash"))[:16]}); '
                          f'a new attempt needs a new held-out set (brief 7)')
        if used.get('label') != args.label:
            raise Refused(f'the gate run with this hash is {used.get("label")!r}; resume it with --label {used.get("label")}')
        return used
    dev = [p for p in (Path(ROOT) / 'runs').glob('*/results.json')
           if (meta := json.loads(p.read_text(encoding='utf-8')).get('meta', {})).get('set') == 'dev'
           and meta.get('identity', {}).get('code') == ident['items']['code']
           and meta.get('identity', {}).get('build_prompts') == ident['items']['build_prompts'] and meta.get('complete')
           and bool(meta.get('build_only')) == build_only]
    if not dev and build_only:
        raise Refused('run --build-only on dev with the same code and build prompts first')
    if not dev:
        raise Refused('run the full gate path (judge, CSV, report) on dev with the same code and prompts first')
    return None


def write_gate(args, ident: dict) -> None:
    marker = gate_marker()
    marker.parent.mkdir(parents=True, exist_ok=True)
    tmp = marker.with_name(marker.name + '.tmp')
    mode = {'mode': 'build-only'} if getattr(args, 'build_only', False) else {}
    tmp.write_text(json.dumps({'label': args.label, 'hash': ident['hash'], **mode, 'identity': ident['items'],
                               'commit': _commit(), 'at': datetime.now(timezone.utc).isoformat()},
                              ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, marker)


# ---------------------------------------------------------------- phases and the plan

@dataclass(frozen=True)
class Phase:
    kind: str     # build | check | k0 | judge
    config: str
    arm: str      # patched | control
    repeat: int

    @property
    def key(self) -> str:
        return f'{self.kind}:{self.config}:{self.arm}:r{self.repeat}'


def k_configs(configs) -> list[str]:
    return [c for c in ORDER if c in configs]


def control_sample(scenes: list, k: int) -> list:
    """Every ceil(n/k)-th scene from the first (deterministic, spread over the books)."""
    step = max(1, -(-len(scenes) // k))
    return scenes[::step]


def error_scene(corpus, patch) -> str:
    from continuity_bench.score import _Index
    return _Index(corpus.patched, corpus.patches).place_of(patch)[0]


def load_ranks(args, corpus) -> dict:
    """--fact-rank-file: {"builds": {arm: K1f build stem}, "rank": {arm: {scene id: [claim id, ...]}}, ...}; every scene
    the run checks must have its order (spec 2026-12-01-record-search-run)."""
    try:
        data = json.loads(Path(args.fact_rank_file).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise Refused(f'--fact-rank-file: cannot read {args.fact_rank_file}: {exc}') from exc
    if not isinstance(data, dict) or not isinstance(data.get('rank'), dict) or not isinstance(data.get('builds'), dict):
        raise Refused('--fact-rank-file: expected an object with "builds" and "rank" objects')
    for arm, scenes in (('patched', corpus.patched), ('control', corpus.control)):
        rank = data['rank'].get(arm)
        if not isinstance(rank, dict) or not isinstance(data['builds'].get(arm), str):
            raise Refused(f'--fact-rank-file: no build or rank of the {arm} arm')
        only = checked_scenes(args, corpus, arm)
        missing = [s.id for s in scenes if (only is None or s.id in only) and s.id not in rank]
        if missing:
            raise Refused(f'--fact-rank-file: the {arm} arm order is missing for {len(missing)} checked scenes '
                          f'({", ".join(missing[:5])})')
    return data


def check_ranks(args, corpus, ranks: dict) -> None:
    """Before any model call (and before run.json): the K1f and K1 builds are cached, the file ranks these very K1f
    builds, and each checked scene's order is a permutation of its pass facts."""
    from continuity_bench.selection import check_input
    for arm, scenes in (('patched', corpus.patched), ('control', corpus.control)):
        k1f, base = _load_built(args, corpus, 'K1f', arm), _load_built(args, corpus, 'K1', arm)
        if k1f is None or base is None:
            raise Refused(f'--fact-rank-file ranks cached builds: the {arm} K1f or K1 build is not cached; '
                          'build them first (e.g. a run with K1,K1f)')
        stem = k1f.stats.get('built')
        if ranks['builds'][arm] != stem:
            raise Refused(f'--fact-rank-file ranks the {arm} K1f build {ranks["builds"][arm]!r}, this run has {stem!r}')
        only = checked_scenes(args, corpus, arm)
        for scene in scenes:
            if only is None or scene.id in only:
                try:
                    check_input(scene, k1f, 'K1f', args.char_budget,
                                fact_select=(args.fact_select, base, ranks['rank'][arm]))
                except ValueError as exc:
                    raise Refused(f'--fact-rank-file, {arm} arm: {exc}') from exc


def checked_scenes(args, corpus, arm: str) -> set[str] | None:
    """--check-scenes errors: the error scenes of the patches (patched arm) or the control sample; None = every scene."""
    if getattr(args, 'check_scenes', 'all') != 'errors':
        return None
    if arm == 'patched':
        return {error_scene(corpus, p) for p in corpus.patches} - {None}
    return {s.id for s in control_sample(corpus.control, args.control_sample)}


def phases(configs, repeats: int, build_only: bool = False) -> list[Phase]:
    if build_only:
        return [Phase('build', config, arm, 0) for config in k_configs(configs) for arm in ('patched', 'control')]
    out = []
    for config in k_configs(configs):
        out += [Phase('build', config, 'patched', 0), Phase('build', config, 'control', 0),
                Phase('check', config, 'control', 1)]
        out += [Phase('check', config, 'patched', r) for r in range(1, repeats + 1)]
    if 'K0' in configs:
        out += [Phase('k0', 'K0', 'patched', r) for r in range(1, repeats + 1)]
    out.append(Phase('judge', 'all', 'all', 0))
    return out


def measured_stats(model: str, effort: str | None) -> dict:
    """Per stage: (calls, mean prompt, mean completion, mean reasoning, subsets the calls came from, mean cost per call)
    over the paid calls of earlier runs. The cost is priced call by call (`Price.cost` on each logged call), so a
    long-context tier applies only to the calls that crossed it. A per-call mean ignores scene position, so a mean
    from a subset run (early scenes, short memory) may underestimate a full run."""
    price = prices([model])[model]
    sums: dict[str, list] = {}
    subsets: dict[str, set] = {}
    for log in (Path(ROOT) / 'runs').glob('*/calls.jsonl'):
        for line in log.read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            if row['cached'] or row['model'] != model or row.get('effort') != effort:
                continue
            item = sums.setdefault(row['stage'], [0, 0, 0, 0, Decimal('0')])
            item[0] += 1
            item[1] += row['prompt']
            item[2] += row['completion']
            item[3] += row['reasoning']
            item[4] += price.cost(int(row['prompt']), int(row['completion']))
            subsets.setdefault(row['stage'], set()).add(row.get('subset'))
    return {stage: (n, p / n, c / n, r / n, subsets[stage], usd / n) for stage, (n, p, c, r, usd) in sums.items()}


@dataclass
class Line:
    component: str
    stage: str
    calls: int = 0
    prompt: float = 0
    out: float = 0
    thinking: float = 0
    source: str = ''
    usd: Decimal = Decimal('0')


def _built_exists(scenes, corpus, config, model, effort, patches, pass_model=None, pass_effort=None,
                  memory_failure='stop') -> bool:
    return _built_path(scenes, corpus, config, model, effort, patches, pass_model, pass_effort, memory_failure).exists()


def _built_path(scenes, corpus, config, model, effort, patches, pass_model=None, pass_effort=None,
                memory_failure='stop') -> Path:
    from storygen.providers.models import ProviderSettings, RoleSettings
    provider = ProviderSettings(provider='anthropic', model=model, response_mode='json_schema', anthropic_effort=effort)
    stub = SimpleNamespace(model=model, effort=effort, settings=RoleSettings(provider=provider))
    role = mirror.memory_role(provider)
    passer = SimpleNamespace(model=pass_model, effort=pass_effort) if config == 'K1f' else None
    digest = prompt_hash(scenes, corpus.books, config, stub, role, cast=corpus.cast, bible=corpus.bible, patches=patches,
                         pass_transport=passer, memory_failure=memory_failure)
    return Path(ROOT) / 'built' / f'{corpus.books[0].series}-{config}-{digest}.pkl'


def _load_built(args, corpus, config: str, arm: str):
    """The cached build of `config` on `arm` as this run would read it (the K1 base of --fact-select is built without
    patches, like `_run_phases`), or None when it is not cached."""
    scenes = corpus.patched if arm == 'patched' else corpus.control
    patches = corpus.patches if arm == 'patched' and config != 'K1' else []
    policy = getattr(args, 'memory_failure', 'stop')
    path = _built_path(scenes, corpus, config, args.model, args.effort, patches,
                       args.pass_model if config == 'K1f' else None, args.pass_effort if config == 'K1f' else None,
                       policy)
    if not path.exists():
        return None
    with path.open('rb') as handle:
        built = pickle.load(handle)
    built.stats['built'] = path.stem
    return built


def plan(args, corpus: Corpus) -> list[Line]:
    price = prices([args.model])[args.model]
    stats = measured_stats(args.model, args.effort)
    lines: list[Line] = []

    check_model = getattr(args, 'check_model', None)
    check_price = prices([check_model])[check_model] if check_model else price
    check_stats = measured_stats(check_model, getattr(args, 'check_effort', None)) if check_model else stats

    def add(component, stage, calls, prompts, *, out_each, thinking_each):
        """`prompts`: the prompt tokens of each call (a list), or their total when the calls are alike. Every call is
        priced on its own prompt (`Price.cost`), so a long-context tier applies only to the calls that cross it."""
        if not calls:
            return
        per_call = list(prompts) if isinstance(prompts, (list, tuple)) else [prompts / calls] * calls
        n_stats = (check_stats if stage == 'continuity_check' else stats).get(stage)
        if n_stats:
            n, p, c, r, subsets, usd_each = n_stats
            partial = sorted(str(x) for x in subsets if x is not None and x != corpus.subset)
            source = f'measured n={n}' + (f' (from subset {",".join(partial)}: may underestimate)' if partial else '')
            line = Line(component, stage, calls, calls * p, calls * c, calls * r, source)
            line.usd = usd_each * calls
        else:
            out = out_each + thinking_each
            line = Line(component, stage, calls, sum(per_call), calls * out, calls * thinking_each, 'assumption')
            rate = check_price if stage == 'continuity_check' else price
            line.usd = sum((rate.cost(int(x), int(out)) for x in per_call), Decimal('0'))
        lines.append(line)

    def memory_tokens(scenes, with_cards, config) -> list[float]:
        """The memory part of each check call's prompt, scene by scene (memory grows with the position)."""
        a = ASSUMPTIONS['continuity_check']
        out = []
        for pos, s in enumerate(scenes):
            memory = a['memory_per_earlier_scene'] * pos
            if args.char_budget and config != 'K4':
                memory = min(memory, args.char_budget / CHARS_PER_TOKEN)
            memory += a['cards'] if with_cards else 0
            if config == 'K3':
                memory += ASSUMPTIONS['scene_plan']['out'] + len(corpus.bible or '') / CHARS_PER_TOKEN
            out.append(memory)
        return out

    check_prompt = len(check_mod.check_prompt()) / CHARS_PER_TOKEN
    counted: set = set()
    for ph in phases(args.configs, args.repeats, getattr(args, 'build_only', False)):
        scenes = corpus.patched if ph.arm == 'patched' else corpus.control
        words = [s.words for s in scenes]
        name = f'{ph.kind} {ph.config} {ph.arm}' + (f' r{ph.repeat}' if ph.repeat else '')
        if ph.kind == 'build':
            patches = corpus.patches if (ph.arm == 'patched' and ph.config == 'K4') else []
            group = (ph.arm, MEMORY_GROUP[ph.config])
            if _built_exists(scenes, corpus, ph.config, args.model, args.effort, patches,
                             getattr(args, 'pass_model', None), getattr(args, 'pass_effort', None),
                             getattr(args, 'memory_failure', 'stop')):
                lines.append(Line(name, '-', source='built cache'))
                counted.add(group)
                continue
            if group not in counted:
                counted.add(group)
                a = ASSUMPTIONS['memory']
                prompt = [TOKENS_PER_WORD * w + a['prompt'] + a['per_earlier_scene'] * i for i, w in enumerate(words)]
                add(name, 'memory', len(scenes), prompt, out_each=a['out'], thinking_each=a['thinking'])
                if ph.config in CARD_CONFIGS:
                    a = ASSUMPTIONS['character_extract']
                    calls = sum(math.ceil(sum(s.words for s in scenes if s.book == b.key) / EXTRACT_GROUP_WORDS)
                                for b in corpus.books)
                    add(name, 'character_extract', calls,
                        calls * (TOKENS_PER_WORD * EXTRACT_GROUP_WORDS + a['prompt']),
                        out_each=a['out'], thinking_each=a['thinking'])
            else:
                lines.append(Line(name, 'memory', source=f'shares {PARTNER.get(ph.config, ph.config)} requests'))
            if ph.config == 'K1f':
                line = Line(name, 'memory_pass', len(scenes), source=f'assumption: {args.pass_model} '
                            f'{args.pass_effort}, ${PASS_CALL_USD} per call (PR #376 mean)')
                line.usd = PASS_CALL_USD * len(scenes)
                lines.append(line)
            if ph.config == 'K3':
                a = ASSUMPTIONS['scene_plan']
                prompt = [TOKENS_PER_WORD * w + len(plan_prompt()) / CHARS_PER_TOKEN for w in words]
                add(name, 'scene_plan', len(scenes), prompt, out_each=a['out'], thinking_each=a['thinking'])
        elif ph.kind == 'check':
            a = ASSUMPTIONS['continuity_check']
            prompt = [TOKENS_PER_WORD * w + check_prompt + m
                      for w, m in zip(words, memory_tokens(scenes, ph.config in CARD_CONFIGS, ph.config))]
            only = checked_scenes(args, corpus, ph.arm)
            if only is not None:  # memory still grows with the scene's position in the whole arm
                prompt = [x for x, s in zip(prompt, scenes) if s.id in only]
            add(name, 'continuity_check', len(prompt), prompt, out_each=a['out'], thinking_each=a['thinking'])
        elif ph.kind == 'k0':
            system = len(k0_mod.PROMPT_PATH.read_text(encoding='utf-8')) / CHARS_PER_TOKEN
            total = TOKENS_PER_WORD * sum(words)
            a, s = ASSUMPTIONS['k0_check'], ASSUMPTIONS['k0_summary']
            if total + system <= 1_000_000:
                add(name, 'k0_check', 1, [total + system], out_each=a['out'], thinking_each=a['thinking'])
            else:
                n = len(corpus.books)
                per_book = [TOKENS_PER_WORD * sum(x.words for x in scenes if x.book == b.key) for b in corpus.books]
                summary = TOKENS_PER_WORD * k0_mod.SUMMARY_WORDS
                add(name, 'k0_check', n, [t + system + summary for t in per_book],
                    out_each=a['out'], thinking_each=a['thinking'])
                add(name, 'k0_summary', n - 1, [t + summary for t in per_book[:-1]],
                    out_each=s['out'], thinking_each=s['thinking'])
        else:
            a = ASSUMPTIONS['continuity_judge']
            kc = k_configs(args.configs)
            p_words, c_words = sum(s.words for s in corpus.patched), sum(s.words for s in corpus.control)
            runs_words = len(kc) * args.repeats * p_words + len(kc) * c_words
            runs_words += args.repeats * p_words if 'K0' in args.configs else 0
            calls = math.ceil(a['findings_per_10k_words'] * runs_words / 10_000)
            mean_scene = TOKENS_PER_WORD * p_words / max(1, len(corpus.patched))
            judge_prompt = len(judge_mod.judge_prompt()) / CHARS_PER_TOKEN
            add('judge (unmatched findings)', 'continuity_judge', calls, calls * (2 * mean_scene + judge_prompt),
                out_each=a['out'], thinking_each=a['thinking'])
    return lines


def plan_total(lines: list[Line]) -> Decimal:
    return sum((line.usd for line in lines), Decimal('0'))


def billing_line() -> str:
    path = Path(ROOT) / 'billing'
    if not path.exists():
        return f'Product billing {SCOPE}: no billing repo yet ({path})'
    try:
        from storygen.billing.service import summary
        from storygen.storage.repository import Repository
        s = summary(Repository(path), SCOPE)
    except Exception as exc:  # noqa: BLE001 - the plan stays usable without the product summary
        return f'Product billing {SCOPE}: summary unavailable ({type(exc).__name__})'
    nano = lambda v: 'n/a' if v is None else f'{Decimal(v) / Decimal(10**9):.4f}'  # noqa: E731
    return (f'Product billing {SCOPE}: calls {s.get("calls")}, usage {nano(s.get("exposure_nanos"))} / limit '
            f'{nano(s.get("limit_nanos"))} USD, available {nano(s.get("available_nanos"))}, unresolved '
            f'{nano(s.get("unresolved_nanos"))} (a killed run may leave reserved calls here that the ledger lacks)')


def print_plan(args, corpus: Corpus, lines: list[Line], already: Decimal = Decimal('0')) -> Decimal:
    ledger = Ledger(Path(ROOT) / 'spend.json')
    price = prices([args.model])[args.model]
    pw, cw = sum(s.words for s in corpus.patched), sum(s.words for s in corpus.control)
    within = sum(p.scope == 'within' for p in corpus.patches)
    print(f'Plan: set {corpus.name} ({corpus.series}), configs {",".join(args.configs)}, repeats {args.repeats}, '
          f'model {args.model} (in ${price.input_per_m}/M, out ${price.output_per_m}/M'
          + (f'; above {price.long_threshold} prompt tokens in ${price.long_input_per_m}/M, out '
             f'${price.long_output_per_m}/M' if price.long_threshold else '') + f'), effort {args.effort}, '
          f'char budget {args.char_budget}')
    auditor = product_auditor_role(args.model, args.effort)
    print(f'Char budget {args.char_budget}: {getattr(args, "char_budget_source", "")}; product auditor limits: '
          f'max_input_chars {auditor.max_input_chars}, context {auditor.context_tokens} - output '
          f'{auditor.max_output_tokens} tokens (the product audit sends the full memory projection and refuses above '
          f'these; the stand selects with MEMORY-SELECT under the char budget)')
    print(f'Corpus: {len({s.book for s in corpus.patched})} of {len(corpus.books)} books, {len(corpus.patched)} scenes, {pw} patched words, {cw} control words'
          + (f', subset {corpus.subset}' if corpus.subset else ''))
    if corpus.name == 'heldout':  # the controller stays blind to the held-out composition
        print(f'Patches in scope: {len(corpus.patches)}')
    else:
        types = {}
        for patch in corpus.patches:
            types[patch.type] = types.get(patch.type, 0) + 1
        print(f'Patches in scope: {len(corpus.patches)} (within {within}, between {len(corpus.patches) - within}; '
              + ', '.join(f'{t} {n}' for t, n in sorted(types.items())) + ')'
          + (f'; {corpus.dropped_patches} outside the subset dropped' if corpus.dropped_patches else ''))
    head = f'{"component":<28} {"stage":<18} {"calls":>6} {"in tok":>11} {"out tok":>10} {"thinking":>10} {"USD":>9}  source'
    print(head)
    print('-' * len(head))
    for line in lines:
        print(f'{line.component:<28} {line.stage:<18} {line.calls:>6} {int(line.prompt):>11} {int(line.out):>10} '
              f'{int(line.thinking):>10} {line.usd:>9.4f}  {line.source}')
    total = plan_total(lines)
    print('-' * len(head))
    print(f'{"total":<28} {"":<18} {sum(x.calls for x in lines):>6} {int(sum(x.prompt for x in lines)):>11} '
          f'{int(sum(x.out for x in lines)):>10} {int(sum(x.thinking for x in lines)):>10} {total:>9.4f}')
    print('Out tokens include thinking (billed as output). "assumption" rows use ASSUMPTIONS in run.py; '
          '"measured" rows use per-call means of paid calls of earlier runs of this model/effort (a mean from a subset '
          'run may underestimate a full run). Check/K0/judge cache hits are not predicted. The estimate is an upper '
          'bound only with assumptions or full-run measurements; the per-call ledger guard caps spend either way.')
    if getattr(args, 'fact_select', None) is not None:
        print(f'--fact-select {args.fact_select}: the K1f check rows use the measured mean of all continuity checks of this '
              'model; the selected input is near the K1 size, so the real K1f check cost is nearer the K1 one.')
    spent = ledger.spent()
    remaining = CAP_USD - spent
    print(f'Ledger: spent {spent} / cap {CAP_USD} USD, remaining {remaining}')
    if already:
        print(f'This label already spent {already} USD on a resumable run; the estimate counts it off.')
    estimate = max(Decimal('0'), total - already)
    verdict = 'fits' if estimate <= remaining else 'EXCEEDS the remaining budget: --paid would refuse'
    print(f'Estimate {estimate:.4f} USD {verdict}')
    print(billing_line())
    return estimate


# ---------------------------------------------------------------- paid run

class Metered(Transport):
    """The stand Transport plus a per-call log of this run (tokens incl. reasoning, cost, seconds, phase).

    A paid answer's cost and time are also kept by its cache key in ROOT/call-costs.jsonl, so a later cache hit (a
    resume, another label) is logged with the original cost (`orig_usd`), never as a free call."""

    def __init__(self, *a, log_path: Path, **kw):
        super().__init__(*a, **kw)
        self.log_path = Path(log_path)
        self.phase = ''
        self.subset = None
        self.costs_path = Path(ROOT) / 'call-costs.jsonl'
        self.known: dict[str, dict] = {}
        if self.costs_path.exists():
            for line in self.costs_path.read_text(encoding='utf-8').splitlines():
                row = json.loads(line)
                self.known[row['key']] = row

    def call(self, stage, system, user, schema, label, **kw):
        self.last = None
        key = self._key(self._body(stage, system, user, schema, kw.get('fragments'), kw.get('settings')),
                        kw.get('salt', ''))
        start = time.perf_counter()
        try:
            return super().call(stage, system, user, schema, label, **kw)
        finally:
            last = self.last
            if last is not None:
                seconds = round(time.perf_counter() - start, 3)
                if not last.cached and last.usd > 0:
                    self.known[key] = {'key': key, 'usd': str(last.usd), 'seconds': seconds}
                    self.costs_path.parent.mkdir(parents=True, exist_ok=True)
                    with self.costs_path.open('a', encoding='utf-8') as handle:
                        handle.write(json.dumps(self.known[key]) + '\n')
                orig = self.known.get(key, {}) if last.cached else {}
                row = {'phase': self.phase, 'subset': self.subset, 'stage': stage, 'label': label, 'key': key, 'model': self.model,
                       'effort': self.effort, 'cached': last.cached, 'prompt': last.prompt_tokens,
                       'completion': last.completion_tokens, 'reasoning': last.reasoning_tokens, 'usd': str(last.usd),
                       'seconds': seconds, 'orig_usd': orig.get('usd'), 'orig_seconds': orig.get('seconds')}
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open('a', encoding='utf-8') as handle:
                    handle.write(json.dumps(row) + '\n')


def _label_spent(out_dir: Path) -> Decimal:
    log = out_dir / 'calls.jsonl'
    if not log.exists():
        return Decimal('0')
    return sum((Decimal(json.loads(line)['usd']) for line in log.read_text(encoding='utf-8').splitlines()), Decimal('0'))


def _phase_cost(out_dir: Path, basis_hash: str, phase: Phase, wall: float = 0.0) -> dict:
    """Original cost and time of a phase over every attempt of this label: each answer counted once by its cache key,
    a cache hit at the cost recorded when it was paid. A build served whole from the built-series pickle makes no call;
    it takes the cost memoized when it was paid (ROOT/phase-costs.json)."""
    paid: dict[str, list] = {}    # key -> [usd sum, seconds sum] of the paid attempts (a failed one is paid too)
    cached: dict[str, tuple] = {}  # key -> (orig usd or None, orig seconds) of cache hits
    log = out_dir / 'calls.jsonl'
    if log.exists():
        for line in log.read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            if row['phase'] != phase.key:
                continue
            if row['cached']:
                cached[row['key']] = (row['orig_usd'], row['orig_seconds'] or 0.0)
            else:
                item = paid.setdefault(row['key'], [Decimal('0'), 0.0])
                item[0] += Decimal(row['usd'])
                item[1] += row['seconds']
    usd = sum((v[0] for v in paid.values()), Decimal('0'))
    seconds = sum(v[1] for v in paid.values())
    unknown = False
    for key, (orig, orig_seconds) in cached.items():
        if key in paid:
            continue
        if orig is None:  # an answer cached before the cost record existed
            unknown = True
            continue
        usd += Decimal(orig)
        seconds += orig_seconds
    seconds = max(seconds, wall)
    source = 'unknown' if unknown else ('calls' if paid or cached else 'no calls')
    if phase.kind == 'build':
        memo_path = Path(ROOT) / 'phase-costs.json'
        memo = json.loads(memo_path.read_text(encoding='utf-8')) if memo_path.exists() else {}
        key = f'{basis_hash}:{phase.key}'
        if usd > 0 and not unknown:
            memo[key] = {'usd': str(usd), 'seconds': seconds}
            memo_path.parent.mkdir(parents=True, exist_ok=True)
            memo_path.write_text(json.dumps(memo, indent=1), encoding='utf-8')
        elif key in memo:
            return {**memo[key], 'source': 'memo'}
    return {'usd': str(usd), 'seconds': seconds, 'source': source}


def _texts(scenes):
    return {s.id: s.text for s in scenes}


def _scene_meta(scenes):
    return [[s.id, s.book, s.index, s.words] for s in scenes]


def _patch_meta(patches):
    return [{'id': p.id, 'book': p.book, 'type': p.type, 'scope': p.scope, 'fact_book': p.fact_book} for p in patches]


def _cls_dict(c: Classified) -> dict:
    return {'baskets': {str(k): v for k, v in c.baskets.items()}, 'hits': c.hits, 'pending': c.pending,
            'at_patch': sorted(c.at_patch), 'duplicates': list(c.duplicates),
            'duplicate_of': {str(k): v for k, v in c.duplicate_of.items()},
            'echo': {str(k): v for k, v in c.echo.items()}, 'patch_of': {str(k): v for k, v in c.patch_of.items()}}


def _cls_load(d: dict) -> Classified:
    return Classified({int(k): v for k, v in d['baskets'].items()}, dict(d['hits']), list(d['pending']),
                      set(d['at_patch']), list(d.get('duplicates', [])),
                      {int(k): v for k, v in d.get('duplicate_of', {}).items()},
                      {int(k): v for k, v in d.get('echo', {}).items()},
                      {int(k): v for k, v in d.get('patch_of', {}).items()})


def _review(results: dict) -> tuple[dict[int, str], list[int], list[int]]:
    """Global (offset) ids over all runs: judge baskets, rule duplicates and the human review sample (which also holds
    every patch echo, `_rule_baskets`)."""
    judged, duplicates = {}, []
    for run in results['runs']:
        start, _ = results['review_index'][run['key']]
        judged.update({start + int(k): v for k, v in run['judged'].items()})
        duplicates += [start + i for i in run['classified'].get('duplicates', [])]
    echoes = list(_rule_baskets(results)[1])
    return judged, duplicates, judge_mod.review_sample(judged, duplicates=duplicates, echoes=echoes)


def _rule_baskets(results: dict) -> tuple[dict[int, str], dict[int, str]]:
    """Global (offset) ids: the linked patch of every finding (`patch_of`) and the patch echoes (id -> patch id)."""
    patch_of, echoes = {}, {}
    for run in results['runs']:
        start, _ = results['review_index'][run['key']]
        patch_of.update({start + int(k): v for k, v in run['classified'].get('patch_of', {}).items()})
        echoes.update({start + int(k): v for k, v in run['classified'].get('echo', {}).items()})
    return patch_of, echoes


def _review_has_human(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return any((row.get('human_basket') or '').strip() for row in csv.DictReader(handle))


def run_ledger(spend: Path, out_dir: Path, run_cap: Decimal | None) -> Ledger:
    """The stand ledger; with `run_cap`, its cap is min(CAP_USD, spent at the label's first start + run_cap). The start
    is kept in out_dir/spend-start.json, written once, so a resumed label counts from its first start."""
    ledger = Ledger(spend)
    if run_cap is None:
        return ledger
    marker = Path(out_dir) / 'spend-start.json'
    if not marker.exists():
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({'spent': str(ledger.spent())}), encoding='utf-8')
    start = Decimal(json.loads(marker.read_text(encoding='utf-8'))['spent'])
    ledger.cap = min(CAP_USD, start + Decimal(run_cap))
    return ledger


def execute(args, corpus: Corpus, ident: dict, out_dir: Path, client=None) -> dict:
    ledger = run_ledger(Path(ROOT) / 'spend.json', out_dir, getattr(args, 'run_cap', None))
    transport = Metered(args.model, ledger, Path(ROOT) / 'cache', client,
                        effort=args.effort, billing_dir=Path(ROOT) / 'billing', log_path=out_dir / 'calls.jsonl')
    transport.pass_transport = None
    transports = [transport]
    if 'K1f' in args.configs:  # the pass model shares the ledger, so the cap holds over both transports
        transport.pass_transport = Metered(args.pass_model, ledger, Path(ROOT) / 'cache', client, effort=args.pass_effort,
                                           billing_dir=Path(ROOT) / 'billing', log_path=out_dir / 'calls.jsonl')
        transports.append(transport.pass_transport)
    transport.check_transport = transport
    if getattr(args, 'check_model', None):  # the Reviewer alone on another model, same ledger and cap
        transport.check_transport = Metered(args.check_model, ledger, Path(ROOT) / 'cache', client, effort=args.check_effort,
                                            billing_dir=Path(ROOT) / 'billing', log_path=out_dir / 'calls.jsonl')
        transports.append(transport.check_transport)
    costs: dict[str, dict] = {}

    for t in transports:
        t.subset = corpus.subset

    def run_phase(ph: Phase, fn):
        for t in transports:
            t.phase = ph.key
        print(f'[{ph.key}] ...', flush=True)
        start = time.perf_counter()
        value = fn()
        basis = ident['build_hash'] if ph.kind == 'build' else ident['basis_hash']
        costs[ph.key] = _phase_cost(out_dir, basis, ph, time.perf_counter() - start)
        return value

    built, control_built, runs = {}, {}, []
    budget = args.char_budget
    try:
        _run_phases(args, corpus, transport, run_phase, built, control_built, runs, budget)
    except Refused:
        raise
    except (BudgetExceeded, RuntimeError):
        partial = {'label': args.label, 'complete': False, 'stopped_in': transport.phase, 'costs': costs,
                   'finished_runs': [{'key': r['key'], 'findings': len(r['findings'])} for r in runs],
                   'label_spent_usd': str(_label_spent(out_dir)), 'at': datetime.now(timezone.utc).isoformat()}
        (out_dir / 'partial.json').write_text(json.dumps(partial, indent=1), encoding='utf-8')
        raise
    return _finish(args, corpus, ident, out_dir, costs, built, control_built, runs)


def _run_phases(args, corpus, transport, run_phase, built, control_built, runs, budget) -> None:
    base_builds: dict = {}  # arm -> K1 build lent to the K1f check of --fact-select
    ranks = getattr(args, 'fact_ranks', None)

    def base_of(arm):
        # The K1 build of the same arm tells the K1 records from the pass facts. Taken from this run's builds or loaded
        # (built cache; the build code does not change with the selection) and kept apart from the run's builds, so K1
        # stays out of build_stats when not in --configs.
        base = (built if arm == 'patched' else control_built).get('K1') or base_builds.get(arm)
        if base is None:
            kept = {'memory_failure': args.memory_failure} if getattr(args, 'memory_failure', 'stop') != 'stop' else {}
            arm_scenes = corpus.patched if arm == 'patched' else corpus.control
            base = base_builds[arm] = build_series(arm_scenes, corpus.books, 'K1', transport, cast=corpus.cast,
                                                   bible=corpus.bible, patches=[], **kept)
        return base

    for ph in phases(args.configs, args.repeats, getattr(args, 'build_only', False)):
        c = ph.config
        extra = {'pass_transport': transport.pass_transport} if c == 'K1f' else {}
        if getattr(args, 'memory_failure', 'stop') != 'stop':
            extra['memory_failure'] = args.memory_failure
        if ph.kind == 'build' and ph.arm == 'patched':
            built[c] = run_phase(ph, lambda: build_series(corpus.patched, corpus.books, c, transport, cast=corpus.cast,
                                                          bible=corpus.bible, patches=corpus.patches, **extra))
        elif ph.kind == 'build':
            control_built[c] = run_phase(ph, lambda: build_series(corpus.control, corpus.books, c, transport,
                                                                  cast=corpus.cast, bible=corpus.bible, patches=[],
                                                                  **extra))
        elif ph.kind == 'check':
            scenes = corpus.patched if ph.arm == 'patched' else corpus.control
            source = built[c] if ph.arm == 'patched' else control_built[c]
            log: dict = {}
            def check(scenes=scenes, source=source, c=c, ph=ph, log=log):
                extra = {}
                if c == 'K1f' and getattr(args, 'fact_select', None) is not None:
                    extra['fact_select'] = ((args.fact_select, base_of(ph.arm)) if ranks is None else
                                            (args.fact_select, base_of(ph.arm), ranks['rank'][ph.arm]))
                only = checked_scenes(args, corpus, ph.arm)
                if only is not None:
                    extra['only'] = only
                return run_check(scenes, source, c, getattr(transport, 'check_transport', transport), repeat=ph.repeat,
                                 char_budget=None if c == 'K4' else budget, inputs_log=log, **extra)

            found = run_phase(ph, check)
            runs.append({'key': f'{c}/r{ph.repeat}/{ph.arm}', 'config': c, 'repeat': ph.repeat, 'arm': ph.arm,
                         'findings': found, 'inputs_log': log, 'phase': ph.key})
        elif ph.kind == 'k0':
            info: dict = {}
            found = run_phase(ph, lambda: run_k0(corpus.patched, corpus.books, transport,
                                                 context_tokens=transport.settings.context_tokens, repeat=ph.repeat,
                                                 info=info))
            runs.append({'key': f'K0/r{ph.repeat}/patched', 'config': 'K0', 'repeat': ph.repeat, 'arm': 'patched',
                         'findings': found, 'inputs_log': {}, 'k0_info': info, 'phase': ph.key})
        else:
            def judge_all():
                for run in runs:
                    scenes = corpus.patched if run['arm'] == 'patched' else corpus.control
                    patches = corpus.patches if run['arm'] == 'patched' else []
                    cls = classify(run['findings'], patches, scenes)
                    run['classified'] = cls
                    tag = (f'{run["config"]}:r{run["repeat"]}' if run['arm'] == 'patched'
                           else f'control:{run["config"]}:r{run["repeat"]}')
                    run['judged'] = judge_mod.judge({i: run['findings'][i] for i in cls.pending}, _texts(scenes),
                                                    transport, tag=tag)
            run_phase(ph, judge_all)


def _finish(args, corpus, ident, out_dir, costs, built, control_built, runs) -> dict:
    def build_usd(config: str) -> Decimal | None:
        """The build's own phase cost: its cache hits (e.g. K4 on the K1 requests) already count at their original
        cost. A build served whole from the pickle with no memoized cost is unknown (None), never $0."""
        cost = costs[f'build:{config}:patched:r0']
        if cost['source'] == 'unknown' or (cost['source'] == 'no calls' and Decimal(cost['usd']) == 0):
            return None
        return Decimal(cost['usd'])

    control_runs = {run['config']: run for run in runs if run['arm'] == 'control'}
    p_words, c_words = sum(s.words for s in corpus.patched), sum(s.words for s in corpus.control)
    sample = checked_scenes(args, corpus, 'control')
    if sample is not None:  # false alarms per 10k words of the control scenes actually checked
        c_words = sum(s.words for s in corpus.control if s.id in sample)
    results_runs, offset, review_index = [], 0, {}
    global_findings = []
    for run in runs:
        cls, judged = run['classified'], run['judged']
        review_index[run['key']] = [offset, len(run['findings'])]
        global_findings += run['findings']
        offset += len(run['findings'])
        entry = {'key': run['key'], 'config': run['config'], 'repeat': run['repeat'], 'arm': run['arm'],
                 'findings': [asdict(f) for f in run['findings']], 'classified': _cls_dict(cls),
                 'judged': {str(k): v for k, v in judged.items()}, 'phase': run['phase'],
                 'inputs_log': run.get('inputs_log') or {}}
        if run['arm'] == 'patched':
            phase_cost = costs[run['phase']]
            build = build_usd(run['config']) if run['config'] != 'K0' else Decimal('0')
            known = build is not None and phase_cost['source'] != 'unknown'  # never $0 for an unknown cost
            usd = Decimal(phase_cost['usd']) + build if known else None
            seconds = phase_cost['seconds'] + (costs[f'build:{run["config"]}:patched:r0']['seconds']
                                               if run['config'] != 'K0' else 0.0)
            entry['usd'], entry['seconds'] = (None if usd is None else float(usd)), seconds
            k_built = built.get(run['config'])
            entry['diagnostics'] = {p.id: diagnose(p, k_built, run['inputs_log'], run['findings'], corpus.patched)
                                    for p in corpus.patches}
            entry['memory_records'] = {p.id: matched_records(p, k_built, corpus.patched) for p in corpus.patches
                                       if entry['diagnostics'][p.id] in (3, BURIED)}
            if 'k0_info' in run:
                entry['k0_info'] = run['k0_info']
        results_runs.append(entry)
    results = {
        'meta': {'label': args.label, 'set': corpus.name, 'series': corpus.series, 'model': args.model,
                 'effort': args.effort, 'configs': list(args.configs), 'repeats': args.repeats, 'subset': corpus.subset,
                 'char_budget': args.char_budget, 'identity': ident['items'], 'hash': ident['hash'],
                 'gate': bool(args.gate), 'build_only': bool(getattr(args, 'build_only', False)),
                 'commit': _commit(), 'complete': True,
                 'at': datetime.now(timezone.utc).isoformat()},
        'scenes': {'patched': _scene_meta(corpus.patched), 'control': _scene_meta(corpus.control)},
        'words': {'patched': p_words, 'control': c_words},
        'patches': _patch_meta(corpus.patches),
        'build_stats': {f'{c}:patched': built[c].stats for c in built} | {f'{c}:control': control_built[c].stats
                                                                           for c in control_built},
        'card_corrections': {c: (built[c].cards or {}).get('corrections') for c in built if built[c].cards},
        'runs': results_runs,
        'review_index': review_index,
        'costs': costs,
        'cost_total_usd': str(sum((Decimal(v['usd']) for v in costs.values()), Decimal('0'))),
        'label_spent_usd': str(_label_spent(out_dir)),
    }
    review = out_dir / 'review.csv'
    if _review_has_human(review):
        print(f'{review} already holds human baskets; not overwritten')
    else:
        judged, duplicates, ids = _review(results)
        patch_of, echoes = _rule_baskets(results)
        baskets = {**judged, **{i: 'duplicate' for i in duplicates}, **{i: 'patch_echo' for i in echoes}}
        judge_mod.export_review(review, judge_mod.review_items(global_findings, baskets, ids, patch_of))
    results['metrics'] = score_runs(results, {})
    tmp = out_dir / 'results.json.tmp'
    tmp.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(out_dir / 'results.json')
    return results


# ---------------------------------------------------------------- scoring and the report

def _stub_scenes(meta) -> list[Scene]:
    return [Scene(book, index, id, '', '', words) for id, book, index, words in meta]


def _stub_patches(meta) -> list[Patch]:
    return [Patch(p['id'], p['book'], '', '', p['type'], p['scope'], p['fact_book'], '', '') for p in meta]


def score_runs(results: dict, human: dict[int, str]) -> dict:
    """Per run metrics from the stored findings and baskets (judge, overridden by the human's)."""
    patched, control = _stub_scenes(results['scenes']['patched']), _stub_scenes(results['scenes']['control'])
    patches = _stub_patches(results['patches'])
    _, _, sample = _review(results)
    left = judge_mod.unreviewed(sample, human)
    finals = {}
    for run in results['runs']:
        start, count = results['review_index'][run['key']]
        local = {gid - start: b for gid, b in human.items() if start <= gid < start + count}
        judged = {int(k): v for k, v in run['judged'].items()}
        finals[run['key']] = final_baskets(_cls_load(run['classified']), judged, local)
    out = {}
    for run in results['runs']:
        if run['arm'] != 'patched':
            continue
        findings = [Finding(**f) for f in run['findings']]
        cls = _cls_load(run['classified'])
        ctl = next((r for r in results['runs'] if r['arm'] == 'control' and r['config'] == run['config']), None)
        ranges = [results['review_index'][r['key']] for r in (run, ctl) if r is not None]
        mine = [g for g in left if any(start <= g < start + count for start, count in ranges)]
        control_in = None
        if ctl is not None:
            control_in = {'findings': [Finding(**f) for f in ctl['findings']], 'baskets': finals[ctl['key']],
                          'words': results['words']['control']}
        m = metrics(findings, patches, patched, finals[run['key']], hits=cls.hits, control=control_in,
                    usd=run.get('usd'), seconds=run.get('seconds'), unreviewed=mine)
        m['duplicates'] = sum(1 for b in finals[run['key']].values() if b == 'duplicate')
        m['patch_duplicates'] = len(cls.patch_duplicates)
        m['rule_duplicates'] = sum(1 for i in cls.duplicates if finals[run['key']].get(i) == 'duplicate')
        out.setdefault(run['config'], []).append(m)
    return out


def _fmt(value) -> str:
    if value is None:
        return '-'
    return f'{value:.3f}' if isinstance(value, float) else str(value)


def _mark(value) -> str:
    return '-' if value is None else ('PASS' if value else 'FAIL')


def report(label: str) -> str:
    out_dir = Path(ROOT) / 'runs' / label
    path = out_dir / 'results.json'
    if not path.exists():
        raise Refused(f'no results for run {label!r} ({path})')
    results = json.loads(path.read_text(encoding='utf-8'))
    meta = results['meta']
    review = out_dir / 'review.csv'
    try:
        human = judge_mod.import_review(review, allow_missing=True) if _review_has_human(review) else {}
    except ValueError as exc:
        raise Refused(f'{review}: {exc}') from exc
    global_judged, duplicates, sample = _review(results)
    lines = [f'Run {label}: set {meta["set"]} ({meta["series"]}), model {meta["model"]}, effort {meta["effort"]}, '
             f'repeats {meta["repeats"]}, subset {meta["subset"]}, char budget {meta["char_budget"]}, gate {meta["gate"]}',
             f'Identity hash {meta["hash"][:16]}, code {meta["identity"]["code"][:12]}, commit {meta.get("commit")}',
             f'Words: patched {results["words"]["patched"]}, control {results["words"]["control"]}; '
             f'patches {len(results["patches"])}; cost {results["cost_total_usd"]} USD (label spent '
             f'{results["label_spent_usd"]})']
    if meta['identity'].get('check_scenes') == 'errors':
        checked = max((len(r.get('inputs_log') or {}) for r in results['runs'] if r['arm'] == 'control'), default=0)
        lines.append(f'--check-scenes errors: checked the error scenes only and {checked} '
                     f'control scenes; precision covers the findings in the error scenes only; per-10k rates other than '
                     f'control false alarms divide by the words of every scene, so they understate')
    left = judge_mod.unreviewed(sample, human)
    _, echoes = _rule_baskets(results)
    share = judge_mod.disagreement({**global_judged, **{i: 'duplicate' for i in duplicates},
                                    **{i: 'patch_echo' for i in echoes}}, human)
    random_share = judge_mod.random_disagreement(global_judged, human)
    full = judge_mod.needs_full_review(share)
    reviewable = set(global_judged) | set(duplicates) | set(echoes)
    provisional = bool(left) or (full and any(i not in human for i in reviewable))
    lines.append(f'Baskets: judge {len(global_judged)} findings, rule duplicates {len(duplicates)}, patch echoes '
                 f'{len(echoes)}; human rows '
                 f'{len(human)}; sample {len(sample)}, unreviewed {len(left)}; disagreement {share:.3f} '
                 f'(random part {random_share:.3f})' + ('; FULL REVIEW NEEDED' if full else ''))
    if provisional:
        lines.append('GATE RESULT NOT VALID: metrics PROVISIONAL until review.csv is complete')
    try:
        per_config = score_runs(results, human)
    except ValueError as exc:  # e.g. a human basket the rules do not allow for that row
        raise Refused(f'{review}: {exc}') from exc
    unknown = [r['key'] for r in results['runs'] if r['arm'] == 'patched' and r.get('usd') is None]
    if unknown:
        lines.append(f'Cost unknown (cache without a recorded original cost) for {", ".join(unknown)}: '
                     f'usd metrics and the K0 cost comparison are not measured there')
    k0_means = means(aggregate(per_config['K0'])) if 'K0' in per_config else None
    for config, runs in per_config.items():
        agg = aggregate(runs)
        avg = means(agg)
        verdict = passes(avg, k0=k0_means if config != 'K0' else None)
        lines += ['', f'== {config} ({len(runs)} repeats) ==']
        if config == 'K0':
            lines.append('K0: no control (ruling 28.11.2026: false-alarm thresholds apply to K1-K4)')
        lines += [
                  f'{"metric":<30} {"mean":>7} {"min":>7} {"max":>7} {"sd":>7}  {"threshold":<10} result']
        for key in ('recall', 'recall_within', 'recall_between', 'precision', 'localization', 'quote_honesty',
                    'control_false_alarms_per_10k', 'arguable_per_10k', 'usd_per_10k', 'seconds_per_10k',
                    'duplicates', 'rule_duplicates', 'patch_duplicates', 'patch_echo', 'control_false_alarms',
                    'fabricated',
                    'unreviewed'):
            a = agg.get(key, {})
            limit = THRESHOLDS.get(key)
            lines.append(f'{key:<30} {_fmt(a.get("mean")):>7} {_fmt(a.get("min")):>7} {_fmt(a.get("max")):>7} '
                         f'{_fmt(a.get("sd")):>7}  {(f"{limit[0]} {limit[1]}" if limit else ""):<10} '
                         f'{_mark(verdict.get(key)) if key in verdict else ""}')
        for t, a in (agg.get('recall_type') or {}).items():
            op, limit = THRESHOLDS['recall_type']
            lines.append(f'{"recall_type:" + t:<30} {_fmt(a.get("mean")):>7} {_fmt(a.get("min")):>7} '
                         f'{_fmt(a.get("max")):>7} {_fmt(a.get("sd")):>7}  {f"{op} {limit}":<10} '
                         f'{_mark(verdict.get("recall_type:" + t))}')
        lines.append(f'{"review_complete":<30} {"":>7} {"":>7} {"":>7} {"":>7}  {"all rows":<10} '
                     f'{_mark(verdict.get("review_complete"))}')
        if k0_means is not None and config != 'K0':
            for scope in ('within', 'between'):
                ours, theirs = avg.get(f'recall_{scope}'), k0_means.get(f'recall_{scope}')
                gain = None if ours is None or theirs is None else ours - theirs
                lines.append(f'{"K0 gain " + scope:<30} {_fmt(gain):>7} (K0 {_fmt(theirs)}, cost/10k {_fmt(avg.get("usd_per_10k"))} '
                             f'vs K0 {_fmt(k0_means.get("usd_per_10k"))})  {">= 0.15":<10} '
                             f'{_mark(verdict.get(f"k0_advantage_{scope}"))}')
    lines += ['', 'Diagnostics (brief 5.3): 0 found, 1 memory, 1q fact only inside a record quote (memory), 2 selection/budget, 3 checker missed, '
              '4 wrong quote/place, - K0 no finding']
    patched_runs = [r for r in results['runs'] if r['arm'] == 'patched']
    keys = [r['key'].rsplit('/', 1)[0] for r in patched_runs]
    lines.append(f'{"patch":<8} {"type":<13} {"scope":<8} ' + ' '.join(f'{k:>7}' for k in keys))
    for p in results['patches']:
        steps = [r['diagnostics'].get(p['id']) for r in patched_runs]
        lines.append(f'{p["id"]:<8} {p["type"]:<13} {p["scope"]:<8} '
                     + ' '.join(f'{"-" if s is None else s:>7}' for s in steps))
    totals = []
    for r in patched_runs:
        counts = {}
        for s in r['diagnostics'].values():
            counts['-' if s is None else s] = counts.get('-' if s is None else s, 0) + 1
        totals.append(f'{r["key"].rsplit("/", 1)[0]}: ' + ', '.join(f'{k}={v}' for k, v in sorted(counts.items(), key=str)))
    lines += ['Totals: ' + '; '.join(totals)]
    records = [(r['key'].rsplit('/', 1)[0], pid, found) for r in patched_runs
               for pid, found in sorted((r.get('memory_records') or {}).items())]
    if records:
        lines.append('Memory records behind 1q/3 (text = the claim states the fact, quote = only inside its quote; '
                     'a 3 whose text lost the contradicted detail is a memory miss): check by hand')
        for key, pid, found in records:
            lines.append(f'  {pid} {key}: ' + (' | '.join(f'[{where}] {text[:140]}' for where, text in found) or '-'))
    lines.append('Timings (s) / cost (USD) per phase: ' + '; '.join(
        f'{k} {v["seconds"]:.1f}s {Decimal(v["usd"]):.4f} ({v["source"]})' for k, v in results['costs'].items()))
    return '\n'.join(lines)


# ---------------------------------------------------------------- CLI

def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description='Continuity stand: cost plan, paid run, report, one-shot held-out gate. '
                    'Single process only: the stand ledger (ROOT/spend.json) has no lock; never run two at once.',
        epilog=f'ROOT = {ROOT}. Results stay under ROOT/runs/<label>/, outside the repository.')
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--plan', action='store_true', help='estimate tokens and dollars; no model call')
    mode.add_argument('--paid', action='store_true', help='paid run on dev (Ledger.ensure(estimate) first)')
    mode.add_argument('--gate', action='store_true', help='the one-shot held-out run (--set heldout --repeats 3)')
    mode.add_argument('--report', metavar='LABEL', help='metrics vs thresholds, K0 comparison, diagnostics')
    p.add_argument('--set', choices=('dev', 'heldout'), default='dev')
    p.add_argument('--configs', default='K0,K1', help=f'comma list of {",".join(ALL_CONFIGS)}')
    p.add_argument('--model', default=DEFAULT_MODEL, help='claude-sonnet-5-5 (default) or claude-haiku-5-5 for a pilot')
    p.add_argument('--effort', choices=('low', 'medium', 'high', 'xhigh', 'max'), default=None,
                   help='Anthropic effort; part of the cache key and the gate hash')
    p.add_argument('--subset', type=subset_arg, default=None,
                   help='first-40k: first ~40k words of the series; head-<N>k-each: first ~N thousand words of each book')
    p.add_argument('--repeats', type=int, default=1)
    p.add_argument('--char-budget', type=int, default=None,
                   help='memory budget of K1-K3 in product-section characters (default: the product auditor input '
                        'limit, max_input_chars of the derived auditor role)')
    p.add_argument('--label', default=None, help='run label (default: <set>-<UTC time>)')
    p.add_argument('--pass-model', default=None, help='model of the stable-facts pass of K1f (e.g. claude-sonnet-5-5)')
    p.add_argument('--pass-effort', choices=('low', 'medium', 'high', 'xhigh', 'max'), default=None,
                   help='Anthropic effort of the K1f pass')
    p.add_argument('--memory-failure', choices=('stop', 'keep-past'), default='stop',
                   help='scene memory rejected after all retries: stop the run (default) or keep the memory before the '
                        'scene and go on (counted in stats.memory_failed); the same for every config')
    p.add_argument('--fact-select', type=int, default=None, metavar='N',
                   help='K1f check input: every K1 record plus only the N pass facts nearest to the scene text')
    p.add_argument('--fact-rank-file', default=None, metavar='PATH',
                   help='JSON order of the K1f pass facts per arm and scene for --fact-select '
                        '(spec 2026-12-01-record-search-run)')
    p.add_argument('--check-model', default=None, help='model of the continuity check alone (memory, pass, judge keep theirs)')
    p.add_argument('--check-effort', choices=('low', 'medium', 'high', 'xhigh', 'max'), default=None,
                   help='Anthropic effort of --check-model')
    p.add_argument('--check-scenes', choices=('all', 'errors'), default='all',
                   help='errors: check only the error scenes of the patches and a control sample (recall needs no more)')
    p.add_argument('--control-sample', type=int, default=20, help='control scenes checked with --check-scenes errors')
    p.add_argument('--build-only', action='store_true',
                   help='only the memory builds of both arms (no check, no judge); with --gate it spends the held-out set')
    p.add_argument('--run-cap', type=Decimal, default=None,
                   help='experiment cap in USD over the ledger at the first start of the label (checked before every call)')
    return p


def main(argv=None, *, client=None) -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        except (ValueError, OSError):
            pass
    args = parser().parse_args(argv)
    try:
        legacy_guard('continuity-bench', ROOT)  # before any read or write of the ledger under ROOT
        if args.report:
            print(report(args.report))
            return 0
        args.configs = [c.strip() for c in args.configs.split(',') if c.strip()]
        unknown = [c for c in args.configs if c not in ALL_CONFIGS]
        if unknown or not args.configs:
            raise Refused(f'unknown configs {unknown}; choose from {",".join(ALL_CONFIGS)}')
        if args.repeats < 1:
            raise Refused('--repeats must be at least 1')
        prices([args.model])  # KeyError for a model without a price
        if 'K1f' in args.configs:
            if not args.pass_model:
                raise Refused('K1f needs --pass-model (the model of the stable-facts pass)')
            prices([args.pass_model])
        if getattr(args, 'check_model', None):
            prices([args.check_model])
        elif getattr(args, 'check_effort', None):
            raise Refused('--check-effort sets the effort of --check-model; add --check-model')
        if getattr(args, 'check_scenes', 'all') == 'errors' and args.control_sample < 1:
            raise Refused('--control-sample must be at least 1')
        if getattr(args, 'fact_select', None) is not None and ('K1f' not in args.configs or args.fact_select < 1):
            raise Refused('--fact-select N (N >= 1) selects the pass facts of K1f; add K1f to --configs')
        if getattr(args, 'fact_rank_file', None) and getattr(args, 'fact_select', None) is None:
            raise Refused('--fact-rank-file orders the pass facts of --fact-select; add --fact-select N')
        if getattr(args, 'fact_rank_file', None) and (list(args.configs) != ['K1f'] or args.gate):
            raise Refused('--fact-rank-file runs K1f alone on cached builds; use --configs K1f and no --gate')
        if args.gate and args.set != 'heldout':
            raise Refused('--gate runs on --set heldout only')
        if 'K0' in args.configs and (getattr(args, 'check_model', None) or getattr(args, 'check_scenes', 'all') != 'all'):
            raise Refused('K0 checks the whole book on --model; drop --check-model / --check-scenes or K0 from --configs')
        if args.build_only and 'K0' in args.configs:
            raise Refused('--build-only builds memory; K0 has none, drop it from --configs')
        if args.gate and getattr(args, 'check_scenes', 'all') != 'all':
            raise Refused('--gate grades the whole book; drop --check-scenes')
        if args.paid and args.set == 'heldout':
            raise Refused('the held-out set runs only through --gate')
        args.label = args.label or f'{args.set}-{datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")}'
        if args.gate:
            # Cheap argument checks before the corpus (the held-out files) is read.
            if not args.build_only and args.repeats != GATE_REPEATS:
                raise Refused(f'--gate needs --repeats {GATE_REPEATS}')
            if args.subset:
                raise Refused('--gate runs on the full held-out set; drop --subset')
        args.char_budget_source = 'explicit --char-budget'
        if args.char_budget is None:
            args.char_budget = product_char_budget(args.model, args.effort)
            args.char_budget_source = 'product auditor max_input_chars (resolve_auditor over default role limits)'
        corpus = load_corpus(args.set, args.subset)
        if any(c in CAST_CONFIGS for c in args.configs) and corpus.cast is None:
            raise Refused(f'K2/K3 need {corpus.files["cast"].name}')
        if getattr(args, 'fact_rank_file', None):
            args.fact_ranks = load_ranks(args, corpus)
            check_ranks(args, corpus, args.fact_ranks)
        ident = identity(args, corpus)
        if args.plan:
            print_plan(args, corpus, plan(args, corpus))
            return 0
        out_dir = Path(ROOT) / 'runs' / args.label
        resume = check_gate(args, ident) if args.gate else None
        run_file = out_dir / 'run.json'
        already = Decimal('0')
        if run_file.exists():
            previous = json.loads(run_file.read_text(encoding='utf-8'))
            if previous.get('hash') != ident['hash']:
                raise Refused(f'label {args.label!r} exists with other settings; choose another --label')
            already = _label_spent(out_dir)
        estimate = print_plan(args, corpus, plan(args, corpus), already)
        try:
            Ledger(Path(ROOT) / 'spend.json').ensure(estimate)
            if args.run_cap is not None:
                marker = out_dir / 'spend-start.json'
                start = (Decimal(json.loads(marker.read_text(encoding='utf-8'))['spent']) if marker.exists()
                         else Ledger(Path(ROOT) / 'spend.json').spent())
                Ledger(Path(ROOT) / 'spend.json', cap=min(CAP_USD, start + args.run_cap)).ensure(estimate)
        except BudgetExceeded as exc:
            raise Refused(f'refused before any model call: {exc}', code=3) from exc
        if args.gate and resume is None:
            write_gate(args, ident)  # before the first paid call
        out_dir.mkdir(parents=True, exist_ok=True)
        run_file.write_text(json.dumps({'label': args.label, 'hash': ident['hash'], 'identity': ident['items']},
                                       ensure_ascii=False, indent=1), encoding='utf-8')
        try:
            execute(args, corpus, ident, out_dir, client)
        except Refused:
            raise
        except BudgetExceeded as exc:
            raise Refused(f'partial run stopped by the budget guard ({exc}); paid answers are cached, partial.json '
                          f'saved; resume with --label {args.label}', code=3) from exc
        except RuntimeError as exc:
            raise Refused(f'partial run stopped: {exc}; paid answers are cached, partial.json saved; resume with '
                          f'--label {args.label}', code=4) from exc
        if args.build_only:
            print(f'built {args.label}: label spent ${_label_spent(out_dir)}')
            return 0
        print(report(args.label))
        return 0
    except Refused as exc:
        print(f'REFUSED: {exc}', file=sys.stderr)
        return exc.code


if __name__ == '__main__':
    raise SystemExit(main())
