"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 6): the expected price of a run by the words it reads, shown beside the
formula's upper bound (`memory_cost` / `upper_bound`), which counts the role's full input and scares by its size."""
import math
from decimal import ROUND_CEILING, Decimal

from ..characters.extract_plan import DEFAULT_GROUP_WORDS
from ..generation.audit_cost import current_tariff

TOKENS_PER_WORD = Decimal('1.4')
PROMPT_TOKENS = 2000  # the system prompt and frame of one call
OUTPUT_RATIO = Decimal('0.25')  # output as a share of the prose input
MILLION = Decimal(1_000_000)


def expected_usd(repo, role, words: int, calls: int) -> str | None:
    """Expected dollars for `calls` calls reading `words` words in all, rounded up to a cent; None without a tariff."""
    tariff, _ = current_tariff(repo, role)
    if tariff is None:
        return None
    prose = Decimal(words) * TOKENS_PER_WORD
    cost = ((prose + PROMPT_TOKENS * calls) * tariff.input_per_million + prose * OUTPUT_RATIO * tariff.output_per_million) / MILLION
    cost += tariff.request_usd * calls
    return str(cost.quantize(Decimal('0.01'), rounding=ROUND_CEILING))


def extract_calls(words: int) -> int:
    """Calls of a character search over `words` words: two per group plus two, as `extract_plan` bounds them."""
    return 2 * math.ceil(words / DEFAULT_GROUP_WORDS) + 2
