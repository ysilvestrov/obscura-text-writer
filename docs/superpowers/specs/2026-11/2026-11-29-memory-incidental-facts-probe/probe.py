"""Точкова проба сталих побіжних фактів пам'яті (специфікація 2026-11-29-memory-incidental-facts-probe-design.md).

Відтворює запити пам'яті K2 зі збірок бекапу стенда без мережі, підміняє лише текст інструкцій вбудованого промпту v5
й робить платні виклики Haiku з межею бюджету. Бекап лише читається; нові відповіді, леджер і білінг — у теці --work.

Запуск із кореня репозиторію (.venv проєкту):
    python <цей файл> --check --work <тека>
"""
import argparse
import contextlib
import json
import pickle
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]
APP = Path(__file__).resolve().parent
BACKUP = Path(r'C:\backup\tmp-2026-11-29\continuity-bench')

import continuity_bench.corpus as corpus_mod  # noqa: E402

corpus_mod.ROOT = BACKUP
from continuity_bench import inputs, mirror, run, transport as transport_mod  # noqa: E402
from continuity_bench.ledger import Ledger  # noqa: E402
from continuity_bench.patches import normalize  # noqa: E402

for _module in (inputs, run, transport_mod):
    _module.ROOT = BACKUP

HAIKU = 'claude-haiku-5-5'
PATCH_BUILD = 'anne-K2-7919b7c1a6f0e371'
CONTROL_BUILD = 'anne-K2-89027e0d2c0b9fff'
MEASURE = ('d01', 'd13', 'd23', 'd24', 'd27')
REGRESS = ('d05', 'd14', 'd19', 'd26')
VARIANTS = ('V0', 'V1', 'V2', 'V3')
V1_ANCHOR = 'Go through the four categories in turn (facts, timeline, character_states, open_threads)'
V2_ANCHOR = 'Up to 3 add per category and up to 12 add in total;'
FACTS_LIMIT_V2 = 5


@dataclass
class Rec:
    scene: str
    book: object
    item: object
    past: object
    sources: dict
    numbers: dict
    text: str


class Offline:
    def complete(self, *args, **kwargs):
        raise SystemExit('UNCACHED CALL: відтворення збірки потребує мережі')


class ReadOnlyLedger(Ledger):
    def record(self, *args, **kwargs):
        raise SystemExit('LEDGER WRITE під час відтворення')


def prepare_work(work: Path) -> None:
    """Робоча копія кешу, леджера й білінгу з бекапу; бекап не змінюється."""
    work.mkdir(parents=True, exist_ok=True)
    for name in ('cache', 'billing'):
        if not (work / name).exists():
            shutil.copytree(BACKUP / name, work / name)
    if not (work / 'spend.json').exists():
        shutil.copy2(BACKUP / 'spend.json', work / 'spend.json')


def load_build(name: str):
    with (BACKUP / 'built' / f'{name}.pkl').open('rb') as handle:
        return pickle.load(handle)


def offline_transport(work: Path):
    return transport_mod.Transport(HAIKU, ReadOnlyLedger(work / 'spend.json'), work / 'cache', Offline(),
                                   billing_dir=work / 'billing')


def corpus():
    return run.load_corpus('dev', 'head-55k-each')


def fact_scenes(corp) -> dict[str, str]:
    """Латка → сцена, де вперше стоїть її fact_quote (у тексті з латками)."""
    result = {}
    for patch in corp.patches:
        quote = normalize(patch.fact_quote)
        hits = [s.id for s in sorted(corp.patched, key=lambda s: (s.book, s.index)) if quote in normalize(s.text)]
        if not hits:
            raise SystemExit(f'fact_quote латки {patch.id} не знайдено')
        result[patch.id] = hits[0]
    return result


def capture(work: Path, build: str, scene_ids: set[str] | None, corp=None) -> dict[str, Rec]:
    """Відтворення збірки K2: пам'ять кожної сцени береться з pickle збірки, запити запам'ятовуються."""
    corp = corp or corpus()
    built = load_build(build)
    scenes = corp.patched if build == PATCH_BUILD else corp.control
    seen: dict[str, Rec] = {}
    original = inputs._memory

    def replay(transport, role, book, scene, past, sources, numbers, text, stats):
        if scene_ids is None or scene.id in scene_ids:
            seen[scene.id] = Rec(scene.id, book, scene, past, dict(sources), dict(numbers), text)
        return built.journals[scene.id]

    inputs._memory = replay
    try:
        haiku = offline_transport(work)
        role = mirror.memory_role(haiku.settings.provider)
        inputs._build(scenes, sorted(corp.books, key=lambda b: b.order), 'K2', haiku, role,
                      cast=corp.cast, bible=None, patches=[])
    finally:
        inputs._memory = original
    return seen


def variant_text(name: str) -> str:
    return (APP / 'variants' / f'{name}.txt').read_text(encoding='utf-8').strip()


def apply_variant(system: str, variant: str) -> str:
    if variant == 'V0':
        return system
    out = system
    if variant in ('V1', 'V3'):
        if out.count(V1_ANCHOR) != 1:
            raise SystemExit(f'якір V1 знайдено {out.count(V1_ANCHOR)} раз')
        start = out.index(V1_ANCHOR)
        end = out.index('\n', start)
        out = out[:end + 1] + variant_text('V1') + '\n' + out[end + 1:]
    if variant in ('V2', 'V3'):
        if out.count(V2_ANCHOR) != 1:
            raise SystemExit(f'якір V2 знайдено {out.count(V2_ANCHOR)} раз')
        out = out.replace(V2_ANCHOR, variant_text('V2'))
    return out


def role_for(transport):
    return mirror.memory_role(transport.settings.provider)


def request_for(rec: Rec, variant: str, role):
    request = mirror.memory_request(role, rec.book, rec.item, rec.past, rec.text, rec.numbers)
    return request, apply_variant(request.system, variant)


@contextlib.contextmanager
def limit_patch(active: bool):
    """V2/V3: порушення add_limit для facts.add відкидається, якщо додавань facts не більше FACTS_LIMIT_V2."""
    from storygen.memory import wire_v5
    original = wire_v5.check_v5

    def patched(data, previous, bounds):
        found, split = original(data, previous, bounds)
        facts = sum(1 for item in (data.get('add') or []) if isinstance(item, dict) and item.get('category') == 'facts')
        if facts <= FACTS_LIMIT_V2:
            found = [v for v in found if not (v.code == 'add_limit' and v.operation == 'facts.add')]
        return found, split

    if active:
        wire_v5.check_v5 = patched
    try:
        yield
    finally:
        wire_v5.check_v5 = original


def has_rule(text: str, rule: list[list[str]]) -> bool:
    low = (text or '').lower()
    return all(any(word.lower() in low for word in group) for group in rule)


def score(new_events, past_events, rule) -> dict:
    hit = any(has_rule(e.text, rule) for e in new_events)
    quote_only = not hit and any(
        has_rule(' '.join([e.quote or '', *e.supporting_quotes]), rule) for e in new_events)
    known = any(has_rule(e.text, rule) for e in past_events)
    return {'hit': hit, 'quote_only': quote_only, 'known': known}


def candidates(work: Path, corp, fact_scene_ids: set[str]) -> list[str]:
    recs = capture(work, CONTROL_BUILD, None, corp)
    haiku = offline_transport(work)
    role = role_for(haiku)
    good = []
    for scene_id, rec in sorted(recs.items()):
        if scene_id in fact_scene_ids or not scene_id.startswith(('anne1-', 'anne2-')):
            continue
        try:
            request, _ = request_for(rec, 'V0', role)
        except Exception:  # MemoryOverflow: сцена не відтворюється
            continue
        if not request.narrowed:
            good.append(scene_id)
    return good


def cmd_check(work: Path) -> None:
    prepare_work(work)
    corp = corpus()
    facts = fact_scenes(corp)
    haiku = offline_transport(work)
    role = role_for(haiku)
    for build in (PATCH_BUILD, CONTROL_BUILD):
        recs = capture(work, build, set(facts.values()), corp)
        assert set(recs) == set(facts.values()), (build, sorted(recs))
        for scene_id, rec in sorted(recs.items()):
            base = mirror.memory_request(role, rec.book, rec.item, rec.past, rec.text, rec.numbers)
            req0, sys0 = request_for(rec, 'V0', role)
            assert sys0 == base.system and req0.user == base.user and req0.fragments == base.fragments, scene_id
            for variant in ('V1', 'V2', 'V3'):
                req, system = request_for(rec, variant, role)
                assert req.user == base.user and req.fragments == base.fragments, (scene_id, variant)
                assert system != base.system, (scene_id, variant)
                if variant in ('V1', 'V3'):
                    assert variant_text('V1') in system
                if variant in ('V2', 'V3'):
                    assert V2_ANCHOR not in system and variant_text('V2') in system
    pool = candidates(work, corp, set(facts.values()))
    print(json.dumps({'check': 'ok', 'fact_scenes': facts, 'candidates': len(pool)}, ensure_ascii=False))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(argv)
    if args.check:
        cmd_check(args.work)


if __name__ == '__main__':
    main()
