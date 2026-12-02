"""Крок 1 проби карток фактів (спека 2026-12-01-fact-cards-design.md, розд. 2–3): версії записів K1f і факти сцен.

Для кожної сцени, яку перевіряє `--check-scenes errors --control-sample K`, обох плечей:
- `past` — версії пунктів входу K1f перед сценою (ті самі claim id, що `selection._inputs`, текст запису на той час);
- `own` — власні факти сцени: записи, які сцена додала або змінила (текст після неї);
- `prior` — для зміненого власного факту: версія того самого claim id перед сценою (перехід стану, не кандидат).
Версія — (claim id, текст) з id `v_<sha1[:12]>`; цитата й сцена походження — з події запису.

Запуск із кореня репозиторію інтерпретатором .venv основної теки:
    python <цей файл> LABEL OUT.json [--control-sample 20]
OUT містить текст пам'яті й книжки — кладіть його в теку сесії, не в репозиторій.
"""
import argparse
import hashlib
import importlib.util
import json
import pickle
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
REPO = APP.parents[4]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]

from continuity_bench import run, score  # noqa: E402
from continuity_bench import selection as sel  # noqa: E402
from continuity_bench.corpus import ROOT  # noqa: E402

_spec = importlib.util.spec_from_file_location('rs_analyze', APP.parent / '2026-12-01-record-search-run' / 'analyze.py')
rs_analyze = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rs_analyze)


def vid(claim: str, text: str) -> str:
    return 'v_' + hashlib.sha1(f'{claim}\n{text}'.encode('utf-8')).hexdigest()[:12]


def _where(event, origins, fallback: str) -> str:
    prose, by_event, by_quote = origins
    source = event.evidence_version_id or event.source_version_id
    return prose.get(source) or by_event.get(event.event_id) or by_quote.get(event.quote) or fallback


class Versions:
    def __init__(self):
        self.items: dict[str, dict] = {}

    def add(self, claim: str, event, where: str) -> str:
        text = event.text or ''
        key = vid(claim, text)
        self.items.setdefault(key, {'claim': claim, 'text': text, 'quote': event.quote, 'origin': where})
        return key


def scene_entry(scene, scenes, built, origins, versions: Versions) -> dict:
    book, inp, _ = sel._inputs(scene, built, 'K1f')
    past_journal = sel._past(built, scene, book)
    past_events = score.candidate_events(past_journal)
    fallback = f'{scene.book}:start'
    past = {}
    for item in inp.items:
        event = past_events[item.claim_id]
        past[item.claim_id] = versions.add(item.claim_id, event, _where(event, origins, fallback))
    before = score._memory_before(built, scenes, scene.id)
    before_text = {c: e.text or '' for c, e in (score.candidate_events(before).items() if before is not None else ())}
    journal = built.journals.get(scene.id)
    own, prior = [], {}
    for claim, event in (score.candidate_events(journal).items() if journal else ()):
        if before_text.get(claim) == (event.text or ''):
            continue
        key = versions.add(claim, event, scene.id)
        own.append(key)
        if claim in past:
            prior[key] = past[claim]
    return {'past': list(past.values()), 'own': own, 'prior': prior, 'words': len(scene.text.split())}


def errors_of(corpus, set_name: str, label: str) -> dict:
    """Error id -> its scene, needed claims and the old-nine flag. Only dev has the needed-claims map and old errors."""
    dev = set_name == 'dev'
    needed = rs_analyze.needed_claims(label) if dev else {}
    return {p.id: {'scene': run.error_scene(corpus, p), 'needed': sorted(needed.get(p.id, ())),
                   'old': dev and p.id in rs_analyze.OLD9} for p in corpus.patches}


def export(label: str, control_sample: int) -> dict:
    results = json.loads((Path(ROOT) / 'runs' / label / 'results.json').read_text(encoding='utf-8'))
    stats = results['build_stats']
    corpus = run.load_corpus(results['meta']['set'], results['meta']['subset'])
    args = argparse.Namespace(check_scenes='errors', control_sample=control_sample)
    set_name = results['meta']['set']
    out = {'label': label, 'set': set_name, 'control_sample': control_sample, 'builds': {}, 'arms': {},
           'errors': errors_of(corpus, set_name, label)}
    for arm, scenes in (('patched', corpus.patched), ('control', corpus.control)):
        with (Path(ROOT) / 'built' / f'{stats[f"K1f:{arm}"]["built"]}.pkl').open('rb') as handle:
            built = pickle.load(handle)
        out['builds'][arm] = stats[f'K1f:{arm}']['built']
        origins = sel._origins(built)
        versions = Versions()
        only = run.checked_scenes(args, corpus, arm)
        entries = {s.id: scene_entry(s, scenes, built, origins, versions) for s in scenes if s.id in only}
        out['arms'][arm] = {'versions': versions.items, 'scenes': entries}
    return out


def main(argv=None) -> None:
    p = argparse.ArgumentParser()
    p.add_argument('label')
    p.add_argument('out')
    p.add_argument('--control-sample', type=int, default=20)
    a = p.parse_args(argv)
    data = export(a.label, a.control_sample)
    Path(a.out).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({arm: {'versions': len(v['versions']), 'scenes': len(v['scenes']),
                            'own_median': sorted(len(s['own']) for s in v['scenes'].values())[len(v['scenes']) // 2]}
                      for arm, v in data['arms'].items()}))


if __name__ == '__main__':
    main()
