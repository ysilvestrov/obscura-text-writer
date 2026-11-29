"""Жива проба wire v5 на Sonnet 5.5 зі справжнім тілом запиту пам’яті (#365, план периферії, задача 3).

Відтворює збірку K2 прогону `v5-haiku-k2` лише з кешу відповідей Haiku (клієнт без мережі: кожен некешований
виклик зупиняє скрипт), перехоплює запити пам’яті всіх сцен, бере сцену з найбільшою схемою v5 і надсилає той самий
запит, побудований для ролі пам’яті на Sonnet, через стендовий Transport (продуктовий `anthropic_complete`). Відповідь
розбирає продуктовий парсер (`mirror.parse_answer`), як у збірці.

Запуск із кореня репозиторію:
    PROBE_START=<сума spend.json до запуску> python docs/superpowers/specs/2026-11/2026-11-28-memory-wire-v5-quality/probe_sonnet.py [--paid]
Без --paid лише друкує вибрану сцену й розміри схем.
"""
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]

from continuity_bench import inputs, mirror  # noqa: E402
from continuity_bench.corpus import ROOT  # noqa: E402
from continuity_bench.ledger import Ledger  # noqa: E402
from continuity_bench.run import load_corpus  # noqa: E402
from continuity_bench.transport import Transport, load_env_key  # noqa: E402

HAIKU, SONNET = 'claude-haiku-5-5', 'claude-sonnet-5-5'
LIMIT = Decimal('0.20')
PAID = '--paid' in sys.argv


class Offline:
    def complete(self, *args, **kwargs):
        raise SystemExit('некешований виклик Haiku: збірка K2 прогону v5-haiku-k2 неповна')


def capture():
    corpus = load_corpus('dev', 'head-55k-each')
    haiku = Transport(HAIKU, Ledger(ROOT / 'spend.json'), ROOT / 'cache', Offline(), billing_dir=ROOT / 'billing')
    seen = []
    original = inputs._memory

    def recording(transport, role, book, scene, past, sources, numbers, text, stats):
        request = mirror.memory_request(role, book, scene, past, text, numbers)
        body = transport._body('memory', request.system, request.user, None, request.fragments, role)
        size = len(json.dumps(body.get('response_format', {})))
        bounds = json.loads(request.fragments['memory_schema_bounds'])
        seen.append({'scene': scene.id, 'size': size, 'bounds': bounds, 'book': book, 'item': scene,
                     'past': past, 'sources': dict(sources), 'numbers': dict(numbers), 'text': text})
        return original(transport, role, book, scene, past, sources, numbers, text, stats)

    inputs._memory = recording
    try:
        role = mirror.memory_role(haiku.settings.provider)
        inputs._build(corpus.patched, sorted(corpus.books, key=lambda b: b.order), 'K2', haiku, role,
                      cast=corpus.cast, bible=None, patches=[])
    finally:
        inputs._memory = original
    return seen


def describe(rec):
    b = rec['bounds']
    return {'scene': rec['scene'], 'schema_bytes': rec['size'], 'threads': len(b.get('threads', [])),
            'tracked': len(b.get('tracked', {})), 'core_rows': sum(len(v) for v in b.get('tracked', {}).values()),
            'fragments': len(b.get('fragment_ids', [])), 'participants': len(b.get('participant_ids', [])),
            'locations': len(b.get('location_ids', [])),
            'states': len(b.get('mutable', {}).get('character_states', []))}


def main():
    seen = capture()
    pick = max(seen, key=lambda r: r['size'])
    print(json.dumps({'scenes': len(seen), 'picked': describe(pick),
                      'largest_core': describe(max(seen, key=lambda r: describe(r)['core_rows']))}, ensure_ascii=False))
    if not PAID:
        return
    load_env_key()
    start = Decimal(os.environ['PROBE_START'])
    ledger = Ledger(ROOT / 'spend.json')
    sonnet = Transport(SONNET, ledger, ROOT / 'cache', billing_dir=ROOT / 'billing')
    role = mirror.memory_role(sonnet.settings.provider)
    request = mirror.memory_request(role, pick['book'], pick['item'], pick['past'], pick['text'], pick['numbers'])
    body = sonnet._body('memory', request.system, request.user, None, request.fragments, role)
    if ledger.spent() - start + sonnet._estimate(body) > LIMIT:
        raise SystemExit(f'BUDGET STOP: spent {ledger.spent() - start}, estimate {sonnet._estimate(body)}')
    result = {'model': SONNET, 'scene': pick['scene']}
    try:
        reply = sonnet.call('memory', request.system, request.user, None, f'probe-v5-sonnet:{pick["scene"]}',
                            fragments=request.fragments, settings=role)
        result['accepted'] = True
        result['finish'] = sonnet.last.finish
        journal = mirror.parse_answer(role, request, pick['past'], pick['sources'], reply, pick['scene'], pick['text'],
                                      pick['item'].heads['prose'])
        new = [e for e in journal.events if e.source_version_id == pick['item'].heads['prose']]
        result['parsed'] = True
        result['events'] = len(new)
    except Exception as exc:  # report the refusal or the parser verdict, never the model text
        result.setdefault('accepted', False)
        result['parsed'] = False
        result['error'] = f'{type(exc).__name__}: {str(exc)[:300]}'
    last = sonnet.last
    if last is not None:
        result.update(prompt_tokens=last.prompt_tokens, completion_tokens=last.completion_tokens, usd=str(last.usd))
    result['spent_since_start'] = str(ledger.spent() - start)
    print(json.dumps(result, ensure_ascii=False))
    with (Path(__file__).parent / 'probe_sonnet_result.jsonl').open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(result, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    main()
