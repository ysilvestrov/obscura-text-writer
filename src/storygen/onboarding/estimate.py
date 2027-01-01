"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 6): the expected price of a run by the words it reads, shown beside the
formula's upper bound (`memory_cost` / `upper_bound`), which counts the role's full input and scares by its size."""
import math
from decimal import Decimal

from ..characters.extract_plan import DEFAULT_GROUP_WORDS
from ..generation.audit_cost import current_tariff
from ..generation.typical_cost import rounded_usd

# Wizard polish #2: Ukrainian prose costs about 2.6 tokens a word (as bundles.ESTIMATE_TOKENS), English about 1.4.
TOKENS_PER_WORD = {'uk': Decimal('2.6'), 'en': Decimal('1.4')}
PROMPT_TOKENS = 2000  # the system prompt and frame of one call
OUTPUT_RATIO = Decimal('0.25')  # output as a share of the prose input
MILLION = Decimal(1_000_000)


def expected_usd(repo, role, words: int, calls: int, language: str = 'uk') -> str | None:
    """Expected dollars for `calls` calls reading `words` words in all, rounded up to a cent, or to a hundredth of a cent
    below one cent (the page shows «< $0.01»); None without a tariff."""
    tariff, _ = current_tariff(repo, role)
    if tariff is None:
        return None
    prose = Decimal(words) * TOKENS_PER_WORD.get(language, TOKENS_PER_WORD['uk'])
    cost = ((prose + PROMPT_TOKENS * calls) * tariff.input_per_million + prose * OUTPUT_RATIO * tariff.output_per_million) / MILLION
    cost += tariff.request_usd * calls
    return rounded_usd(cost)


def extract_calls(words: int) -> int:
    """Calls of a character search over `words` words: two per group plus two, as `extract_plan` bounds them."""
    return 2 * math.ceil(words / DEFAULT_GROUP_WORDS) + 2
