"""SCENE-OUTLINE: how many outline points a scene gets (spec §2, §0.7).

Measured 01.12.2026 on 177 draft heads of 13 works: ~23 Ghost Mode blocks per 1000 actual words, and actual length is
~0.87 of the target, so ~20 points per 1000 target words give Ghost Mode about as many blocks as an average draft."""
OUTLINE_BEATS_PER_1000_WORDS = 20
MIN_BEATS = 3


def beat_range(target_words: int) -> tuple[int, int, int]:
    """(minimum, target, maximum) points for a scene of `target_words`: the target ±20 %, never below MIN_BEATS."""
    n = max(MIN_BEATS, round(target_words * OUTLINE_BEATS_PER_1000_WORDS / 1000))
    return max(MIN_BEATS, round(n * 0.8)), n, max(MIN_BEATS, round(n * 1.2))


def beat_instruction(target_words: int, language: str = 'uk') -> str:
    low, n, high = beat_range(target_words)
    if language == 'en':
        return f'Number of points: about {n} (from {low} to {high}).'
    return f'Кількість пунктів: близько {n} (від {low} до {high}).'
