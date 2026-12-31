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
def test_standard_draft_prompt_keeps_the_v3_text(language):
    assert default_prompt('draft', language).startswith(load_prompt('writer_v3', language)[:-1] + ' ')


@pytest.mark.req('STORY-TIME')
def test_draft_request_carries_the_rule_and_no_prompt_dependency(tmp_path):
    repo, story, _, scene = two_scenes(tmp_path)
    bundle = build_context(repo, with_brief(repo, story, scene).id, 'draft', role())
    assert UK_SENTENCE in bundle.system_text
    assert [id for id in bundle.input_refs if repo.get_version(id).kind == 'prompt'] == []
    assert [id for id in bundle.dependency_snapshot.refs if repo.get_version(id).kind == 'prompt'] == []
