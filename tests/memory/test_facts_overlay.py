"""MEMORY-FACTS-S04: the overlay the pass reads as its previous memory (neutral texts)."""
import pytest

from storygen.memory.facts_overlay import facts_overlay
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.storage.memory_facts import SceneFacts

TEXTS = {'p1': 'Том — брат Анни. Млин у Фордгемі.', 'p2': 'Анна йде до млина.'}


class View:
    """Prose sources only: what `facts_overlay` reads of a context view."""
    def __init__(self, texts=TEXTS):
        self.texts = texts

    def peek_version(self, id):
        return type('Ref', (), {'id': id, 'scene_id': 's' + id[1:], 'kind': 'manual'})

    def read_text(self, id):
        return self.texts[id]


def fact(text, quote, prose='p1', **kwargs):
    return _add_event('facts', text, prose, quote, 0, scene_id='s' + prose[1:], **kwargs)


def past(*events, version=3, sources=('p1', 'p2')):
    return MemoryJournal(schema_version=version, source_prose_ids=list(sources), events=list(events))


def texts(journal):
    return [e.text for e in journal.events]


J1, J2 = fact('Журнал 1', 'Том'), fact('Журнал 2', 'Анна', 'p2')
F1, F2 = fact('Факт 1', 'Млин у Фордгемі.'), fact('Факт 2', 'йде', 'p2')


@pytest.mark.req('MEMORY-FACTS')
def test_facts_follow_the_journal_of_their_source():
    overlay = facts_overlay(View(), past(J1, J2), [SceneFacts('s1', True, [F1]), SceneFacts('s2', True, [F2])])
    assert texts(overlay) == ['Журнал 1', 'Факт 1', 'Журнал 2', 'Факт 2']
    assert overlay.source_prose_ids == ['p1', 'p2'] and overlay.schema_version == 3


@pytest.mark.req('MEMORY-FACTS')
def test_no_facts_is_the_journal_itself():
    assert facts_overlay(View(), past(J1, J2), []) == past(J1, J2)


@pytest.mark.req('MEMORY-FACTS')
def test_known_claim_is_skipped():
    overlay = facts_overlay(View(), past(J1), [SceneFacts('s1', True, [J1, F1, F1])])
    assert texts(overlay) == ['Журнал 1', 'Факт 1']


@pytest.mark.req('MEMORY-FACTS')
def test_fact_takes_the_source_the_journal_names():
    newer = fact('Факт 1', 'Том').model_copy(update={'source_version_id': 'p1-new'})
    overlay = facts_overlay(View(), past(), [SceneFacts('s1', True, [newer])])
    assert [e.source_version_id for e in overlay.events] == ['p1']


@pytest.mark.req('MEMORY-FACTS')
def test_fact_without_its_quotes_in_the_source_is_dropped():
    gone = fact('Немає цитати', 'Чого тут немає')
    support = fact('Немає підтримки', 'Том', supporting=('Чого тут немає',))
    assert texts(facts_overlay(View(), past(), [SceneFacts('s1', True, [gone, support, F1])])) == ['Факт 1']


@pytest.mark.req('MEMORY-FACTS')
def test_facts_of_scenes_outside_the_journal_are_dropped():
    overlay = facts_overlay(View(), past(sources=('p1',)), [SceneFacts('s2', True, [F2]), SceneFacts('s1', True, [F1])])
    assert texts(overlay) == ['Факт 1']


@pytest.mark.req('MEMORY-FACTS')
def test_participants_raise_the_version():
    person = fact('Факт', 'Том', participant_ids=['c1'])
    assert facts_overlay(View(), past(), [SceneFacts('s1', True, [person])]).schema_version == 4


@pytest.mark.req('MEMORY-FACTS')
def test_broken_journal_is_refused():
    with pytest.raises(ValueError):
        facts_overlay(View({**TEXTS, 'p1': 'Інше'}), past(J1), [])
