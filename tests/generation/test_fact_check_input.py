"""FACT-CHECK-S04: the facts of a scene and of the book before it (neutral texts)."""
import json

import pytest

from storygen.domain import BookStructure, Arc, Part, SceneCreate, StoryCreate
from storygen.generation.fact_check_input import coverage_warning, records_sha, scene_input, story_inputs
from storygen.memory import journal as journal_module
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.memory.series_start import inherit_journal, read_series_start, series_start_payload
from storygen.storage.fact_check import version_key
from storygen.storage.memory_facts import set_fact_removed
from storygen.storage.repository import Repository
from tests.link_helpers import approve_links
from tests.storage.test_memory_facts_store import AGE, MILL, TOM, book, event, layer, remove, set_memory, set_prose

TEXT_1 = 'Том — брат Анни. Млин стоїть у Фордгемі.'


def get(repo, scene):
    view = repo.context_view(scene.story_id)
    return scene_input(view, view.peek_scene(scene.id))


def shown(records):
    return [(r.text, r.quote, r.source, r.state) for r in records]


def update_story(repo, story_id, **update):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story_id).model_copy(update=update))


def state(scene, prose_id, text, quote, **update):
    """An event of a character state, which a later scene may update."""
    made = _add_event('character_states', text, prose_id, quote, 0, scene_id=scene.id)
    return made.model_copy(update={'character_ids': ['a'], **update})


def stated(tmp_path, quote2='Анна йде до млина.'):
    """Scene 2 changes the state scene 1 gave: «Анна вдома» -> «Анна йде»."""
    repo, story, s1, s2 = book(tmp_path)
    p1, p2 = s1.heads['prose'], s2.heads['prose']
    old = state(s1, p1, 'Анна вдома', 'Том — брат Анни.')
    new = old.model_copy(update={'event_id': 'e2', 'operation': 'update', 'text': 'Анна йде', 'source_version_id': p2, 'quote': quote2})
    set_memory(repo, s1, MemoryJournal(schema_version=3, source_prose_ids=[p1], events=[old]), [p1])
    set_memory(repo, s2, MemoryJournal(schema_version=3, source_prose_ids=[p1, p2], events=[old, new]), [p1, p2])
    approve_links(repo, story)
    return repo, story, repo.get_scene(s1.id), repo.get_scene(s2.id), old, new


@pytest.mark.req('FACT-CHECK')
def test_own_is_added_or_changed_and_prior_is_its_old_text(tmp_path):
    repo, story, s1, s2, old, new = stated(tmp_path)
    assert shown(get(repo, s1).own) == [('Анна вдома', 'Том — брат Анни.', s1.id, 'quoted')]
    found = get(repo, s2)
    assert shown(found.own) == [('Анна йде', 'Анна йде до млина.', s2.id, 'quoted')]
    assert shown(found.past) == [('Анна вдома', 'Том — брат Анни.', s1.id, 'quoted')]
    assert found.prior == {version_key(new.claim_id, 'Анна йде'): version_key(old.claim_id, 'Анна вдома')}
    assert found.reasons == () and found.past[0].key == version_key(old.claim_id, old.text)


@pytest.mark.req('FACT-CHECK')
def test_past_has_states_timeline_series_start_and_earlier_layers(tmp_path):
    repo, story, s1, s2, old, _ = stated(tmp_path)
    layer(repo, s1)
    assert [r.text for r in get(repo, s2).past] == ['Анна вдома', 'Том — брат Анни', 'Млин у Фордгемі']
    p1, p2 = s1.heads['prose'], s2.heads['prose']
    day = _add_event('timeline', 'День перший', p1, 'Млин стоїть у Фордгемі.', 0, scene_id=s1.id)
    set_memory(repo, s1, MemoryJournal(schema_version=3, source_prose_ids=[p1], events=[old, day]), [p1])
    set_memory(repo, s2, MemoryJournal(schema_version=3, source_prose_ids=[p1, p2], events=[old, day]), [p1, p2])
    approve_links(repo, story)
    assert {r.text for r in get(repo, s2).past} == {'Анна вдома', 'День перший', 'Том — брат Анни', 'Млин у Фордгемі'}


@pytest.mark.req('FACT-CHECK')
def test_series_start_records_are_of_the_previous_book(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    fact = _add_event('facts', 'Анна з Фордгема', 'x', 'Анна народилась у Фордгемі.', 0)
    text, journal = inherit_journal(MemoryJournal(schema_version=3, source_prose_ids=['x'], events=[fact]), {'x': 'Анна народилась у Фордгемі.'})
    start = repo.save_version(story, None, 'series_start', series_start_payload(text, journal, {}), [])
    update_story(repo, story, series_start_version_id=start.id)
    inherited = read_series_start(repo.read_text(start.id), start.id).journal.events
    p1 = s1.heads['prose']
    set_memory(repo, s1, MemoryJournal(schema_version=3, source_prose_ids=[start.id, p1], events=inherited), [start.id, p1])
    found = get(repo, s1)
    assert shown(found.past) == [('Анна з Фордгема', 'Анна народилась у Фордгемі.', 'series_start', 'series')]
    assert found.series_start and found.own == ()


@pytest.mark.req('FACT-CHECK')
def test_layer_of_the_scene_is_own_and_removed_records_are_out(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    facts, _ = layer(repo, s1)
    assert [r.text for r in get(repo, s1).own] == ['Том — брат Анни', 'Млин у Фордгемі']
    remove(repo, s1, facts.events[0].claim_id)
    assert [r.text for r in get(repo, s1).own] == ['Млин у Фордгемі'] == [r.text for r in get(repo, s2).past]


@pytest.mark.req('FACT-CHECK')
def test_hidden_forwarding_does_not_remove_a_book_fact(tmp_path):
    repo, story, s1, s2 = book(tmp_path, own=(TOM,))
    claim = event(s1, s1.heads['prose'], *TOM).claim_id
    before = records_sha(get(repo, s2))
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        payload = json.loads(db.execute('SELECT payload FROM scenes WHERE id=?', (s1.id,)).fetchone()[0])
        payload['memory_forwarding'] = {claim: False}
        db.execute('UPDATE scenes SET payload=? WHERE id=?', (json.dumps(payload, ensure_ascii=False), s1.id))
    assert records_sha(get(repo, s2)) == before and [r.text for r in get(repo, s2).past] == ['Том — брат Анни']


@pytest.mark.parametrize('case', ['none', 'stale', 'past'])
@pytest.mark.req('FACT-CHECK')
def test_no_valid_memory_gives_reason_and_no_own(tmp_path, case):
    repo, story, s1, s2 = book(tmp_path, own=(TOM,))
    layer(repo, s2, rows=[('Анна йде', 'Анна йде до млина.')])
    assert get(repo, s2).own
    if case == 'stale':
        set_prose(repo, s2, 'Анна йде до млина. Далі.')
    else:
        scene = s1 if case == 'past' else s2
        with repo.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            payload = json.loads(db.execute('SELECT payload FROM scenes WHERE id=?', (scene.id,)).fetchone()[0])
            payload['heads'].pop('memory')
            db.execute('UPDATE scenes SET payload=? WHERE id=?', (json.dumps(payload, ensure_ascii=False), scene.id))
    found = get(repo, s2)
    assert (found.own, found.past, found.reasons) == ((), (), ('no_memory',))


@pytest.mark.req('FACT-CHECK')
def test_lost_quote_of_own_is_not_checked_and_gives_reason(tmp_path):
    repo, story, s1, s2 = book(tmp_path, own=(TOM, MILL))
    set_prose(repo, s1, 'Том — брат Анни.')
    assert get(repo, s1).reasons == ('no_memory',)
    approve_links(repo, story)  # the author confirmed the memory after the edit
    found = get(repo, s1)
    assert [r.text for r in found.own] == ['Том — брат Анни'] and found.reasons == ('quote_lost',)


@pytest.mark.req('FACT-CHECK')
def test_lost_quote_of_book_fact_is_kept_without_quote(tmp_path, monkeypatch):
    repo, story, s1, s2 = book(tmp_path, own=(TOM, MILL))
    set_prose(repo, s1, 'Том — брат Анни.')
    approve_links(repo, story)
    monkeypatch.setattr('storygen.storage.link_records.equivalent_pairs', lambda *_: {(s1.heads['prose'], repo.get_scene(s1.id).heads['prose'])})
    assert shown(get(repo, s2).past) == [('Том — брат Анни', 'Том — брат Анни.', s1.id, 'quoted'), ('Млин у Фордгемі', '', s1.id, 'quote_lost')]


@pytest.mark.req('FACT-CHECK')
def test_author_record_own_is_skipped_book_is_author(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    p1, p2 = s1.heads['prose'], s2.heads['prose']
    note = event(s1, p1, *TOM).model_copy(update={'quote': None, 'source_kind': 'author'})
    set_memory(repo, s1, MemoryJournal(schema_version=3, source_prose_ids=[p1], events=[note]), [p1])
    set_memory(repo, s2, MemoryJournal(schema_version=3, source_prose_ids=[p1, p2], events=[note]), [p1, p2])
    approve_links(repo, story)
    assert (get(repo, s1).own, get(repo, s1).reasons) == ((), ())
    assert shown(get(repo, s2).past) == [('Том — брат Анни', '', s1.id, 'author')]


@pytest.mark.req('FACT-CHECK')
def test_inherited_record_of_another_scene_is_not_own(tmp_path):
    repo, story, s1, s2 = book(tmp_path, own=(), later=(TOM,))  # the journal of scene 2 alone has a record of scene 1
    assert get(repo, s2).own == ()


@pytest.mark.req('FACT-CHECK')
def test_flashback_and_bible_have_no_input(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        payload = json.loads(db.execute('SELECT payload FROM scenes WHERE id=?', (s1.id,)).fetchone()[0])
        payload['flashback'] = True
        db.execute('UPDATE scenes SET payload=? WHERE id=?', (json.dumps(payload, ensure_ascii=False), s1.id))
    bare = repo.create_scene(story, SceneCreate(title='3'))
    assert get(repo, s1) is None and get(repo, bare) is None
    assert list(story_inputs(repo.context_view(story))) == [s2.id]
    update_story(repo, story, series_bible=True)
    assert story_inputs(repo.context_view(story)) == {}


@pytest.mark.req('FACT-CHECK')
def test_arc_lineage_only(tmp_path):
    repo, story, s1, s2 = book(tmp_path, own=(TOM,))
    p2 = s2.heads['prose']
    set_memory(repo, s2, MemoryJournal(schema_version=3, source_prose_ids=[p2]), [p2])
    structure = BookStructure(parts=[Part(id='p', arcs=[Arc(id='a'), Arc(id='b')])])
    s3 = repo.create_scene(story, SceneCreate(title='3'))  # arc «a» is still open when «b» starts
    update_story(repo, story, book_structure=structure, scene_arcs={s1.id: 'a', s2.id: 'b', s3.id: 'a'})
    approve_links(repo, story)
    layer(repo, s1, rows=[MILL])
    assert get(repo, s2).past == () and get(repo, s2).reasons == ()


@pytest.mark.req('FACT-CHECK')
def test_stale_layer_counts_in_warning(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1)
    found = get(repo, s2)
    assert (found.scenes_without_facts, found.stale_facts, found.series_start) == (1, 0, False)
    set_prose(repo, s1, TEXT_1)
    found = get(repo, s2)
    assert (found.scenes_without_facts, found.stale_facts) == (1, 1)
    view = repo.context_view(story)
    assert coverage_warning(view, story_inputs(view)) == {'scenes': 2, 'scenes_without_facts': 1, 'stale_facts': 1, 'series_start': False}


@pytest.mark.req('FACT-CHECK')
def test_inputs_of_a_long_book_parse_each_journal_once(tmp_path, monkeypatch):
    count = 30
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга'))
    events, refs = [], []
    for n in range(count):
        scene = repo.create_scene(story.id, SceneCreate(title=str(n)))
        prose = set_prose(repo, scene, f'Сцена номер {n}.')
        refs.append(prose.id)
        events.append(event(scene, prose.id, f'Факт {n}', f'Сцена номер {n}.'))
        set_memory(repo, scene, MemoryJournal(schema_version=3, source_prose_ids=list(refs), events=list(events)), list(refs))
        layer(repo, scene, rows=[(f'Сталий факт {n}', f'номер {n}')])
    approve_links(repo, story.id)
    view = repo.context_view(story.id)
    parses, real = [], journal_module.decode_memory
    monkeypatch.setattr(journal_module, 'decode_memory', lambda raw: parses.append(1) or real(raw))
    found = story_inputs(view)
    assert len(found) == count and len(found[scene.id].past) == 2 * (count - 1) and len(found[scene.id].own) == 2
    assert len(parses) <= count


@pytest.mark.req('FACT-CHECK')
def test_records_sha_changes_with_a_removed_record_and_a_lost_quote(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    facts, _ = layer(repo, s1, rows=(TOM, MILL, AGE))
    seen = {records_sha(get(repo, s2))}
    set_fact_removed(repo, story, s1.id, facts.events[0].claim_id, True, repo.get_story(story).revision)
    seen.add(records_sha(get(repo, s2)))
    assert len(seen) == 2
    repo, story, s1, _ = book(tmp_path / 'lost', own=(TOM, MILL))
    before = records_sha(get(repo, s1))
    set_prose(repo, s1, 'Том — брат Анни.')
    approve_links(repo, story)
    assert get(repo, s1).reasons == ('quote_lost',) and records_sha(get(repo, s1)) != before


@pytest.mark.req('FACT-CHECK')
def test_records_of_layers_are_built_once_per_view(tmp_path, monkeypatch):
    from storygen.generation import fact_check_input as module
    from tests.generation.test_fact_check_plan import book as plan_book
    repo, story, scenes = plan_book(tmp_path, 12)
    made, real = [], module.version_key
    monkeypatch.setattr(module, 'version_key', lambda *a: made.append(a) or real(*a))
    story_inputs(repo.context_view(story))
    assert len(made) <= 2 * len(scenes)  # not one per (scene, earlier fact)


@pytest.mark.req('FACT-CHECK')
def test_lost_memory_changes_the_records_digest(tmp_path):
    from tests.generation.test_fact_check_plan import book as plan_book, change_memory
    repo, story, scenes = plan_book(tmp_path, 3, facts=False)

    def digest():
        view = repo.context_view(story)
        return records_sha(scene_input(view, view.peek_scene(scenes[2])))
    before = digest()
    change_memory(repo, story, scenes)
    assert digest() != before


@pytest.mark.req('FACT-CHECK')
def test_memory_the_auditor_found_wrong_is_not_valid(tmp_path):
    from storygen.storage.link_records import LinkVerdict, new_verdict_id, write_verdict
    from storygen.storage.links import scene_links
    repo, story, s1, s2 = book(tmp_path, own=(TOM,))
    assert get(repo, s1).own
    link = scene_links(repo.context_view(story), s1.id)['memory']
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        write_verdict(db, LinkVerdict(id=new_verdict_id(), story_id=story, scene_id=s1.id, link='memory', inputs=link.inputs,
                                      fingerprint=link.fingerprint, source='auditor', outcome='discrepancy', created_at='2099-01-01T00:00:00'))
    assert get(repo, s1).reasons == ('no_memory',)
