"""Ізоляція: wire v5 у «JSON за промптом» (як база v4) — збірка K2 patched на Haiku 5.5.

Відрізняє вплив режиму відповіді (`json_schema` проти `prompt_json`) від впливу форми v5. Стенд підміняє лише
`mirror.MEMORY_RESPONSE_MODE` у цьому процесі; ключ збірки містить роль із режимом, тож збірка окрема від `v5-haiku-k2`.
Екстракція карток береться з кешу (тіло те саме).

    ISO_START=<сума spend.json до запуску> python docs/superpowers/specs/2026-11/2026-11-28-memory-wire-v5-quality/isolate_mode.py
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

LIMIT = Decimal('0.40')


class Guarded(Transport):
    def call(self, *args, **kwargs):
        if self.ledger.spent() - START > LIMIT:
            raise SystemExit(f'BUDGET STOP: {self.ledger.spent() - START}')
        return super().call(*args, **kwargs)


load_env_key()
START = Decimal(os.environ['ISO_START'])
mirror.MEMORY_RESPONSE_MODE = 'prompt_json'
corpus = load_corpus('dev', 'head-55k-each')
transport = Guarded('claude-haiku-5-5', Ledger(ROOT / 'spend.json'), ROOT / 'cache', billing_dir=ROOT / 'billing')
built = inputs.build_series(corpus.patched, corpus.books, 'K2', transport, cast=corpus.cast, bible=None, patches=[])
print(json.dumps({'built': built.stats.get('built'), 'stats': built.stats,
                  'spent_since_start': str(transport.ledger.spent() - START)}, ensure_ascii=False))
