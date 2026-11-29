"""LOCATION-DETAILS-S02: «у пам’яті: …» lines under the place in the request and MCP; no duplicate in memory and selection."""
import pytest

from storygen.application.writing_context import writing_context
from storygen.generation import audit_context
from storygen.generation.context import SELECTED_PROJECTION, build_context, memory_projection
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.storage.location_details import set_detail_mark
from tests.generation.test_context_selection import settings
from tests.generation.test_location_context import HEAD, lid, memory_scene, role, section, setup, with_brief
from tests.link_helpers import approve_links

MEMORY_HEAD = 'ЗДІЙСНЕНІ ПОДІЇ — ПЕРЕВІРЕНА ПАМ’ЯТЬ\n'
PLAIN = '— Дім\n— Дім / кухня'
DETAIL = PLAIN + '\n  · у пам’яті: Один монітор'


def prepared(tmp_path, language='uk', long_state=None, with_details=True, filler=0, extra=None):
    beats = 'Characters: Юлія\nLocation: House / kitchen' if language == 'en' else None
    kwargs = {'language': language, 'other': 'Location: House / kitchen' if language == 'en' else 'Локація: Дім / кухня'}
    if beats:
        kwargs['beats'] = beats
    repo, story, first, second = setup(tmp_path, **kwargs)
    place = ('House', 'kitchen') if language == 'en' else ('Дім', 'кухня')
    kitchen = lid(story, *place)
    text = 'One monitor' if language == 'en' else 'Один монітор'
    prose = repo.save_version(story.id, first.id, 'manual', 'Юлія чекала у кухні.', [])
    repo.set_head(first.id, 'prose', prose.id, repo.get_scene(first.id).revision)
    events = [_add_event('character_states', 'Юлія в синьому', prose.id, 'Юлія чекала у кухні.', 3, ['j'])]
    if with_details:
        events += [_add_event('character_states', long_state or text, prose.id, 'Юлія чекала у кухні.', 0, location_ids=[kitchen]),
                   _add_event('facts', 'Маяк видно', prose.id, 'Юлія чекала у кухні.', 1, location_ids=[kitchen])]
    else:
        events += [_add_event('facts', 'Маяк видно', prose.id, 'Юлія чекала у кухні.', 1)]
    events += [_add_event('facts', f'Подія номер {n}: ' + 'довгий опис ' * 8, prose.id, 'Юлія чекала у кухні.', 10 + n) for n in range(filler)]
    if extra:   # extra(prose_id, kitchen_id) -> more events of the previous memory
        events += extra(prose.id, kitchen)
    journal = MemoryJournal(schema_version=3, source_prose_ids=[prose.id], events=events)
    memory = repo.save_version(story.id, first.id, 'memory', journal.model_dump_json(), [prose.id])
    repo.set_head(first.id, 'memory', memory.id, repo.get_scene(first.id).revision)
    approve_links(repo, story.id)
    return repo, story, second, journal, {e.text: e.claim_id for e in events}, kitchen


def memory_text(text):
    return text.split(MEMORY_HEAD)[1].split('\n\nЗАВЕРШЕННЯ ПОПЕРЕДНЬОЇ СЦЕНИ')[0]


def revision(repo, story):
    return repo.get_story(story.id).revision


def with_stages(repo, story, scene):
    scene = with_brief(repo, story, scene)
    draft = repo.save_version(story.id, scene.id, 'draft', 'Юлія чекала.', [])
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)
    prose = repo.save_version(story.id, scene.id, 'manual', 'Юлія чекала.', [])
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    approve_links(repo, story.id)
    return repo.get_scene(scene.id)


@pytest.mark.req('LOCATION-DETAILS')
def test_brief_shows_the_detail_under_the_place_and_not_in_memory(tmp_path):   # І3
    repo, story, second, *_ = prepared(tmp_path)
    text = build_context(repo, second.id, 'brief', role()).user_text
    assert section(text) == DETAIL
    assert text.count('Один монітор') == 1 and 'Маяк видно' in memory_text(text)   # факт — у пам'яті


@pytest.mark.req('LOCATION-DETAILS')
def test_draft_full_edit_and_rewrite_get_it_and_patches_and_memory_do_not(tmp_path):
    repo, story, second, *_ = prepared(tmp_path)
    scene = with_stages(repo, story, second)
    for stage, settings_ in (('draft', role()), ('edit', role('prose')), ('rewrite', role())):
        source = scene.heads['draft'] if stage == 'rewrite' else None
        text = build_context(repo, scene.id, stage, settings_, editor_source_id=source).user_text
        assert section(text) == DETAIL and text.count('Один монітор') == 1
    assert HEAD not in build_context(repo, scene.id, 'edit', role('patches')).user_text
    memory = build_context(repo, scene.id, 'memory', role()).user_text
    assert 'Один монітор' in memory and '  · у пам’яті' not in memory   # І4: the catalog of the stage keeps the record


@pytest.mark.req('LOCATION-DETAILS')
def test_hidden_mark_returns_the_record_to_memory_and_shown_moves_a_fact(tmp_path):
    repo, story, second, journal, ids, kitchen = prepared(tmp_path)
    set_detail_mark(repo, story.id, ids['Один монітор'], 'hidden', revision(repo, story))
    text = build_context(repo, second.id, 'brief', role()).user_text
    assert section(text) == PLAIN and 'Один монітор' in memory_text(text)
    set_detail_mark(repo, story.id, ids['Один монітор'], None, revision(repo, story))
    set_detail_mark(repo, story.id, ids['Маяк видно'], 'shown', revision(repo, story))
    text = build_context(repo, second.id, 'brief', role()).user_text
    assert section(text) == PLAIN + '\n  · у пам’яті: Один монітор\n  · у пам’яті: Маяк видно'
    assert 'Маяк видно' not in memory_text(text) and 'Один монітор' not in memory_text(text)


@pytest.mark.req('LOCATION-DETAILS')
def test_scene_without_details_has_a_byte_identical_request(tmp_path):   # І1
    repo, story, second, *_ = prepared(tmp_path, with_details=False)
    context = build_context(repo, second.id, 'brief', role())
    assert section(context.user_text) == PLAIN
    view = repo.context_view(story.id)
    expected = memory_projection(view, view.get_story(story.id), view.get_scene(second.id), view.list_scenes(story.id), 'uk',
                                 place_details=False)[-1]
    assert memory_text(context.user_text) == expected.text
    assert 'place_details' not in context.memory_metrics and context.memory_metrics == expected.metrics


@pytest.mark.req('LOCATION-DETAILS')
def test_simple_flashback_with_locations_keeps_the_plain_section(tmp_path):   # Р16
    repo, story, second, *_ = prepared(tmp_path)
    repo.update_scene_metadata(second.id, {'flashback': True}, repo.get_scene(second.id).revision)
    approve_links(repo, story.id)
    text = build_context(repo, second.id, 'brief', role()).user_text
    assert section(text) == PLAIN
    assert 'details' not in writing_context(repo, second.id)['locations'][1]


@pytest.mark.req('LOCATION-DETAILS')
def test_selection_does_not_spend_budget_on_shown_details(tmp_path):
    repo, story, second, journal, ids, _ = prepared(tmp_path, filler=25)
    full = build_context(repo, second.id, 'brief', settings())
    limit = len(full.system_text) + len(full.user_text) - 600
    context = build_context(repo, second.id, 'brief', settings(max_input_chars=limit))
    assert context.memory_metrics['projection_version'] == SELECTED_PROJECTION
    assert ids['Один монітор'] not in context.memory_metrics['selection']['selected_claim_ids']
    assert context.user_text.count('Один монітор') == 1 and section(context.user_text) == DETAIL
    assert context.memory_metrics['place_details'] == {'shown': 1, 'omitted': 0}


@pytest.mark.req('LOCATION-DETAILS')
def test_over_budget_detail_stays_in_memory_and_counts_as_more(tmp_path):
    long = 'Один монітор ' + 'x' * 2100
    repo, story, second, *_ = prepared(tmp_path, long_state=long)
    text = build_context(repo, second.id, 'brief', role()).user_text
    assert section(text) == PLAIN + '\n  · …ще 1 (сторінка «Локації»)'
    assert text.count(long) == 1 and long in memory_text(text)


@pytest.mark.req('LOCATION-DETAILS')
def test_auditor_still_sees_the_detail_in_previous_memory(tmp_path):   # Р3
    repo, story, second, journal, ids, kitchen = prepared(tmp_path)
    view = repo.context_view(story.id)
    text, _ = audit_context._previous_memory(view, view.get_story(story.id), view.get_scene(second.id), view.list_scenes(story.id))
    assert 'Один монітор' in text
    projection = memory_projection(view, view.get_story(story.id), view.get_scene(second.id), view.list_scenes(story.id), 'uk',
                                   past=journal)[-1]
    assert text == projection.text and projection.place_details is None


@pytest.mark.req('LOCATION-DETAILS')
def test_writing_context_lists_details_and_keeps_them_out_of_memory(tmp_path):
    repo, story, second, *_ = prepared(tmp_path)
    ctx = writing_context(repo, second.id)
    assert ctx['locations'][1]['details'] == ['Один монітор'] and 'Один монітор' not in ctx['memory']
    assert 'details' not in ctx['locations'][0]


@pytest.mark.req('LOCATION-DETAILS')
def test_english_story_uses_the_english_line(tmp_path):
    repo, story, second, *_ = prepared(tmp_path, language='en')
    assert '  · in memory: One monitor' in build_context(repo, second.id, 'brief', role()).user_text


# The built-in prompt answers in wire v5, so the instruction names entity_ids (cross-review P2: a v4 key in add[i] is refused).
RULE_UK = 'записуй станом (category character_states), у якого в entity_ids лише ID місць; зміну обстановки — change з action update цього стану, а не новий запис.'


def memory_ready(tmp_path, **kwargs):
    repo, story, second, *_ = prepared(tmp_path, **kwargs)
    return repo, story, with_stages(repo, story, second)


def location_head(text, head):
    return next(p for p in text.split('\n\n') if p.startswith(head)).split('\n')[0]


@pytest.mark.req('LOCATION-DETAILS')
def test_memory_stage_of_a_scene_with_places_asks_for_setting_states(tmp_path):   # S03
    repo, story, second = memory_ready(tmp_path)
    head = location_head(build_context(repo, second.id, 'memory', role()).user_text, 'ДОЗВОЛЕНІ LOCATION_IDS')
    assert head.endswith(RULE_UK)


@pytest.mark.req('LOCATION-DETAILS')
def test_flashback_bible_and_placeless_memory_requests_are_unchanged(tmp_path):   # Р4
    from storygen.generation.context_labels import label
    plain = label('allowed_location_ids_v5', 'uk')
    repo, story, second = memory_ready(tmp_path)
    repo.update_scene_metadata(second.id, {'flashback': True}, repo.get_scene(second.id).revision)
    approve_links(repo, story.id)
    assert location_head(build_context(repo, second.id, 'memory', role()).user_text, 'ДОЗВОЛЕНІ LOCATION_IDS') == plain
    repo, story, second = memory_ready(tmp_path / 'bible')
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story.id).model_copy(update={'series_id': story.id, 'series_bible': True}))
    assert location_head(build_context(repo, second.id, 'memory', role()).user_text, 'ДОЗВОЛЕНІ LOCATION_IDS') == plain
    repo, story, scene = memory_scene(tmp_path / 'none', 'Вдома')
    assert 'LOCATION_IDS' not in build_context(repo, scene.id, 'memory', role()).user_text


@pytest.mark.req('LOCATION-DETAILS')
def test_english_memory_stage_gets_the_english_sentence(tmp_path):
    repo, story, second = memory_ready(tmp_path, language='en')
    head = location_head(build_context(repo, second.id, 'memory', role()).user_text, 'ALLOWED LOCATION_IDS')
    assert head.endswith('a change of the setting is a change with action update of that state, not a new record.')
