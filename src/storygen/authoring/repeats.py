"""LITERARY-EDITOR: phrases of a scene that other scenes of the book already have. No model; verbatim up to word endings."""
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field

from .literary_notes import Span, paragraphs

LANGUAGES = ('uk', 'en')
MIN_WORDS, MAX_WORDS, PER_SCENE = 3, 12, 10
STOP = {
    'uk': frozenset(('а або але б без би бо був буде була були було бути в вас ваш ви від він вже вона вони воно все всі всього вся '
                     'далі де десь для до ж же з за зі знову зовсім й його йому її їй їм їх їхній і із інший коли ледь лише майже мене '
                     'мені мій між ми мої моя на навіть над нам нас наш не нею неї нього ним них ні ніби ніколи ніхто нічого ніщо '
                     'о об один одна одне одного от оце перед під по поки потім при про просто раз сам сама саме самий себе свій '
                     'свого своє своєї своєму свої своїм своїх свою своя собі собою так така таке такий такі там твій те теж тебе тепер '
                     'ти тим тих то тобі тобто того той тільки тому тоді тут ту ті у уже усе усі хіба хоч хто це цей цього цьому цю ця ці '
                     'час через чи чим чому що щоб щось ще як яка яке який якийсь якого які якби якщо я є').split()),
    'en': frozenset(("a about after again all almost also am an and any are as at be because been before being but by can could did didn't "
                     "do does don't down even for from had has have he her here hers herself him himself his how i if in into is it it's its "
                     "itself just like me more my myself no nor not now of off on once one only or other our out over own she should so some "
                     "still such than that the their them then there these they this those through to too under until up us very was we were "
                     "what when where which while who whom why will with would yet you your").split()),
}
_ENDINGS = frozenset(("а я у ю е є о и і ї й ь ий ій ої ею єю ою ом ем єм ові еві єві ого ому им їм ім их їх ими їми ів їв ам ям ами ями ах ях "
                      "'ю 's s").split()) | {''}
_SOFT = {'г': ('зі', 'же'), 'к': ('ці', 'че'), 'х': ('сі', 'ше')}
_WORD = re.compile(r"[^\W\d_]+(?:['’ʼ-][^\W\d_]+)*")
_SENTENCE_END = re.compile(r'[.!?…]')


@dataclass(frozen=True)
class Repeat:
    span: Span
    key: str  # SHA-256 of the word stems
    scenes: tuple[int, ...]  # numbers of the other scenes that have the phrase


@dataclass
class Repeats:
    items: list[Repeat] = field(default_factory=list)  # in the order of strength
    dropped: int = 0  # over PER_SCENE


@dataclass(frozen=True)
class _Place:
    scene: int  # index of the text
    order: int  # of the first word in the scene
    words: int
    content: int
    span: Span


def _plain(word: str) -> str:
    return word.lower().replace('’', "'").replace('ʼ', "'")


def _stem(word: str) -> str:
    return word if len(word) <= 4 else word[:max(4, len(word) - 2)]


def _name_stems(word: str) -> set[str]:
    """The beginnings a name has in its cases, each to be followed by one of _ENDINGS."""
    if len(word) < 3:
        return {word}
    stems = {word, re.sub('[аеєиіїйоуьюя]$', '', word)}
    if len(word) > 4 and word.endswith('ий'):
        stems.add(word[:-2])
    stems |= {re.sub(r'і([^аеєиіїоуюя]+)$', vowel + r'\1', stem) for stem in stems for vowel in 'ое'}  # Федір — Федора
    return stems | {re.sub(r'[ео]([цк])$', r'\1', stem) for stem in stems}  # Кравець — Кравця


def _name_test(names):
    """A word is a name when it, or a part of it at a hyphen, is a form of a name of the cards."""
    parts = {part for name in names for word in _WORD.findall(name) for part in _plain(word).split('-') if len(part) > 1}
    stems = {stem for part in parts for stem in _name_stems(part)}
    forms = parts | {stem[:-1] + soft for stem in stems for soft in _SOFT.get(stem[-1], ())}  # Ольга — Ользі

    def form_of_name(part):
        return part in forms or any(part[:at] in stems and part[at:] in _ENDINGS for at in range(max(1, len(part) - 4), len(part) + 1))
    return lambda word: any(map(form_of_name, word.split('-')))


def _stems_of(text: str) -> list[str]:
    return [_stem(_plain(word)) for word in _WORD.findall(text)]


def phrase_stands(parts, phrase: str) -> bool:
    """The phrase is in one of the paragraphs, up to word endings: as `find_repeats` sees it."""
    wanted = _stems_of(phrase)
    return any(stems[at:at + len(wanted)] == wanted for stems in (_stems_of(part.text) for part in parts) for at in range(len(stems)))


def _places(index: int, text, counts) -> dict[tuple[str, ...], list[_Place]]:
    """Every phrase of the scene with at least two content words, by its stems."""
    result = defaultdict(list)
    try:
        parts = paragraphs(text.source, text.content_format)
    except ValueError:  # a text comments cannot be attached to
        return result
    order = 0
    for part in parts:
        words = [(match.start(), match.end(), _plain(match[0])) for match in _WORD.finditer(part.text)]
        stems = [_stem(word) for _, _, word in words]
        content = [counts(word) for _, _, word in words]
        for first in range(len(words)):
            for last in range(first, min(first + MAX_WORDS, len(words))):
                if last > first and _SENTENCE_END.search(part.text, words[last - 1][1], words[last][0]):
                    break
                size, weight = last - first + 1, sum(content[first:last + 1])
                if size >= MIN_WORDS and weight >= 2:
                    result[tuple(stems[first:last + 1])].append(
                        _Place(index, order + first, size, weight, Span(part, words[first][0], words[last][1])))
        order += len(words)
    return result


def _qualifies(places: list[_Place]) -> bool:
    scenes, weight = len({place.scene for place in places}), min(place.content for place in places)
    return scenes >= 4 or scenes >= 2 and weight >= 3


def find_repeats(texts, names, language: str, dismissed: dict[str, set[str]]) -> dict[str, Repeats]:
    """Repeats by scene id for the working texts of the book, in reading order.

    The first scene of the book with a phrase is not marked, and a scene marks a phrase once. A longer phrase takes the
    place of a shorter one, also when the author dismissed it: a part of it must not come back instead."""
    if language not in LANGUAGES:
        return {}
    is_name, stop = _name_test(names), STOP['uk'] | STOP['en']  # a scene may be written in the other language
    known = {}

    def counts(word):
        if word not in known:
            known[word] = word not in stop and not is_name(word)
        return known[word]

    phrases = defaultdict(list)
    for index, text in enumerate(texts):
        for stems, places in _places(index, text, counts).items():
            phrases[stems] += places
    by_scene = defaultdict(list)
    for stems, places in phrases.items():
        if not _qualifies(places):
            continue
        scenes = sorted({place.scene for place in places})
        key = hashlib.sha256(' '.join(stems).encode('utf-8')).hexdigest()
        for scene in scenes[1:]:
            others = tuple(texts[other].number for other in scenes if other != scene)
            by_scene[scene] += [(place, key, others) for place in places if place.scene == scene]
    result = {}
    for scene, found in by_scene.items():
        chosen, busy, seen = [], set(), set()
        for place, key, others in sorted(found, key=lambda item: (-item[0].words, -len(item[2]), item[0].order)):
            words = range(place.order, place.order + place.words)
            if busy.isdisjoint(words):
                busy.update(words)
                chosen.append((place, key, others))
        kept = []
        for place, key, others in sorted(chosen, key=lambda item: item[0].order):
            if key not in seen and key not in dismissed.get(texts[scene].scene_id, ()):
                kept.append((place, key, others))
            seen.add(key)
        kept.sort(key=lambda item: (-len(item[2]), -item[0].content, item[0].order))
        result[texts[scene].scene_id] = Repeats([Repeat(place.span, key, others) for place, key, others in kept[:PER_SCENE]],
                                                max(0, len(kept) - PER_SCENE))
    return result
