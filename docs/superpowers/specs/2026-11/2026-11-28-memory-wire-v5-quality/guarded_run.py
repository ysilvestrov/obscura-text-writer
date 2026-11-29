"""run.py стенду з межею бюджету периферії: зупиняє виклик, коли приріст spend.json від START сягає LIMIT.

    python docs/superpowers/specs/2026-11/2026-11-28-memory-wire-v5-quality/guarded_run.py --paid --set dev \
        --subset head-55k-each --configs K2 --model claude-haiku-5-5 --label v5c-haiku-k2
"""
import sys
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]
from continuity_bench import transport as T  # noqa: E402

START, LIMIT = Decimal('3.5139872'), Decimal(__import__('os').environ.get('PERIPHERY_LIMIT', '2.00'))  # 2.35 after the owner's +$0.35
orig = T.Transport.call


def call(self, *a, **k):
    if self.ledger.spent() - START + Decimal('0.02') > LIMIT:
        raise T.TransportError('budget', f'periphery budget ${LIMIT} reached: {self.ledger.spent() - START}')
    return orig(self, *a, **k)


T.Transport.call = call
from continuity_bench import run  # noqa: E402

sys.exit(run.main(sys.argv[1:]))
