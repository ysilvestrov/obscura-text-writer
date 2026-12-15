# План: Белетрист не називає точного часу без потреби

Спека: `docs/superpowers/specs/2026-12/2026-12-15-belletrist-no-clock-time-design.md` (затверджено 2026-12-15).
Один PR, без ядра й обв'язки: механізм (версійовані вбудовані інструкції) уже існує. Рефакторингу немає.

Виконання: усі три задачі малі (повний текст тут, ≤ 2 файли плюс тести, без нових рішень), тож inline,
кожна з повним гейтом і своїм комітом.

## Задача 1 — `writer_v3` і реєстр

1. `src/storygen/generation/resources/writer_uk_v3.txt` = `writer_uk_v2.txt` + пробіл + речення:
   «Не називай у прозі точного часу за годинником (на кшталт «20:10»), якщо він не конче потрібен для сюжету: позначки часу в плані й завданні — для тебе, а не для читача, тож передавай час доби наближено, якщо він важливий. Якщо точний час справді потрібен сюжету, умотивуй його дією персонажа: він дивиться на годинник чи питає, котра година.»
2. `writer_en_v3.txt` = `writer_en_v2.txt` + пробіл + речення:
   «Do not state an exact clock time in the prose (such as "8:10 pm") unless the plot truly needs it: the time marks in the plan and the brief are for you, not for the reader, so convey the time of day loosely if it matters. If the plot really needs an exact time, motivate it through a character's action: they look at a clock or ask what time it is.»
   Кінцевий перевід рядка — як у v2.
3. `src/storygen/language.py`: після `'writer_v2'` рядок
   `'writer_v3': ('storygen.generation', 'writer', BOTH),  # STORY-TIME-S08: no exact clock time`.
4. `src/storygen/generation/prompts.py::default_prompt`: `'writer':'v2'` → `'writer':'v3'`.
5. `tests/generation/test_prompt_language.py`: `UK_BASELINE['role:draft']` — новий відбиток; ключ
   `'writer_v2': '529d616e36b657dc'` (колишній `role:draft`) з коментарем; `UK_COMPOSED['draft']` — новий
   відбиток; коментарі «brief_v3/writer_v2» → «writer_v3 (STORY-TIME-S08)».

## Задача 2 — тест STORY-TIME-S08

Файли v2 мають один рядок і закінчуються одним `\n`; `load_prompt` текст не обрізає. Новий файл
`tests/generation/test_writer_clock_time.py`:

```python
"""STORY-TIME-S08: the built-in Belletrist prompt forbids an exact clock time in prose without a plot need."""
import pytest

from storygen.generation.context import build_context
from storygen.generation.prompts import default_prompt
from storygen.language import load_prompt
from tests.generation.test_writer_day_change import role, two_scenes, with_brief

UK_SENTENCE = ('Не називай у прозі точного часу за годинником (на кшталт «20:10»), якщо він не конче потрібен для сюжету: позначки часу в плані й завданні — для тебе, а не для читача, тож передавай час доби наближено, якщо він важливий. Якщо точний час справді потрібен сюжету, умотивуй його дією персонажа: він дивиться на годинник чи питає, котра година.')
EN_SENTENCE = ('Do not state an exact clock time in the prose (such as "8:10 pm") unless the plot truly needs it: the time marks in the plan and the brief are for you, not for the reader, so convey the time of day loosely if it matters. If the plot really needs an exact time, motivate it through a character\'s action: they look at a clock or ask what time it is.')


@pytest.mark.req('STORY-TIME')
@pytest.mark.parametrize('language,sentence', [('uk', UK_SENTENCE), ('en', EN_SENTENCE)])
def test_v3_is_v2_plus_the_clock_rule(language, sentence):
    v2 = load_prompt('writer_v2', language)
    assert sentence not in v2
    assert load_prompt('writer_v3', language) == v2[:-1] + ' ' + sentence + '\n'


@pytest.mark.req('STORY-TIME')
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_standard_draft_prompt_is_writer_v3(language):
    assert default_prompt('draft', language) == load_prompt('writer_v3', language)


@pytest.mark.req('STORY-TIME')
def test_draft_request_carries_the_rule_and_no_prompt_dependency(tmp_path):
    repo, story, _, scene = two_scenes(tmp_path)
    bundle = build_context(repo, with_brief(repo, story, scene).id, 'draft', role())
    assert UK_SENTENCE in bundle.system_text
    assert [id for id in bundle.input_refs if repo.get_version(id).kind == 'prompt'] == []
    assert [id for id in bundle.dependency_snapshot.refs if repo.get_version(id).kind == 'prompt'] == []
```

## Задача 3 — специфікація й простежуваність

1. `docs/spec-sections/STORY-TIME.md`: новий абзац вимоги після абзацу про спогад:
   «Вбудовані інструкції Белетриста (`writer_{uk,en}_v3`) SHALL забороняти точний час за годинником у прозі без сюжетної потреби й вимагати, щоб потрібний точний час мотивувала дія персонажа (дивиться на годинник чи питає, котра година). Позначки `Початок:`/`Кінець:` плану MUST NOT змінюватися. `writer_v2` лишається в реєстрі для відтворення; власні інструкції Белетриста правила не отримують, а вбудована інструкція не є залежністю, тож наявні чернетки свіжі (дизайн `docs/superpowers/specs/2026-12/2026-12-15-belletrist-no-clock-time-design.md`).»
   Сценарій STORY-TIME-S08 «Час за годинником у прозі» з якорем `story-time-s08` після S07; рядок «Перевірки:»
   доповнюється `tests/generation/test_writer_clock_time.py`.
2. `docs/spec-sections/CONTEXT-002.md` рядок 65: «(`writer_{uk,en}_v2`)» → «(`writer_{uk,en}_v2` і новіші, STORY-TIME-S08)».
3. `docs/spec-sections/STORY-LANGUAGE.md` S02: «(`brief_v3`, `writer_v2`, CONTEXT-002-S06)» →
   «(`brief_v3`, `writer_v2`, CONTEXT-002-S06; `writer_v3`, STORY-TIME-S08)».
4. `docs/verification/traceability/STORY-TIME.json`: об'єкт S08 з трьома тестами задачі 2.
5. Гейт: `python scripts/check_docs.py && python -m pytest -q`.

## Після злиття

Перевірка, дозволена власником 15.12.2026: перегенерувати сцену 1 «Ціна» моделями GPT-6 Luna, GPT-5.6 Luna й
Ergo 1.0 і порівняти з #1686, #1689, #1687 (≈ $0,07).
