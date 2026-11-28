"""MEMORY-ENTITIES-S08: targets of entity marking (heads of every lineage), the catalogue and the preparation of a model batch."""
import pytest

from storygen.memory.journal import load_memory
from storygen.storage import locations as store
from storygen.storage.memory_entities import (
    SKIP_GONE, SKIP_IDS_GONE, entity_catalogue, entity_targets, lineage_memory_heads, prepare_entity_marks,
)
from storygen.storage.repository import Repository
from tests.memory.merge_helpers import arc_book, fact, save_scene_journal
from tests.series.helpers import card, into_series, publish_cards
from storygen.storage import series as series_store

CARDS = [card('c-ola', 'Оля'), card('c-petro', 'Петро')]


def claims_of(repo, scene):
    """claim_id of every record of the scene's memory head, in journal order."""
    return [e.claim_id for e in load_memory(repo.read_text(repo.get_scene(scene.id).heads['memory'])).events]


def add_cards(repo, story_id, cards=CARDS):
    publish_cards(repo, repo.get_story(story_id), cards)


def add_location(repo, story_id, *path):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        return store.ensure_locations(db, story_id, [path])[0]


def look(repo, story_id):
    return repo.context_view(story_id), repo.get_story(story_id)


def interleaved(tmp_path, *, cards=True, place=True, events=None):
    repo, story, scenes = arc_book(tmp_path, 'A B A B', [['A', 'B']], events)
    if cards:
        add_cards(repo, story.id)
    loc = add_location(repo, story.id, 'Маяк', 'ліхтарна') if place else None
    return repo, story, scenes, loc


@pytest.mark.req('MEMORY-ENTITIES')
def test_targets_are_heads_of_every_lineage(tmp_path):
    repo, story, scenes, _ = interleaved(tmp_path)
    view, current = look(repo, story.id)
    targets = entity_targets(view, current)
    a2, b2 = repo.get_scene(scenes[2].id), repo.get_scene(scenes[3].id)
    assert set(targets.memory_ids) == {a2.heads['memory'], b2.heads['memory']}
    assert lineage_memory_heads(view, story.id) == [(a2.id, a2.heads['memory']), (b2.id, b2.heads['memory'])]
    assert len({r.claim_id for r in targets.records}) == len(targets.records) == 4
    assert [r.scene_number for r in targets.records] == [1, 2, 3, 4]
    assert [r.scene_id for r in targets.records] == [s.id for s in scenes]
    assert all(r.needs_participants and r.needs_locations for r in targets.records)
    first = targets.records[0]
    assert (first.category, first.text.startswith('Подія сцени 1'), first.quote) == ('facts', True, 'Анна йде містом')


@pytest.mark.req('MEMORY-ENTITIES')
def test_keys_cover_every_candidate_not_only_targets(tmp_path):  # Р33
    repo, story, scenes, loc = interleaved(tmp_path)
    done = claims_of(repo, scenes[0])[0]
    repo.update_memory_entities(story.id, done, ['c-ola'], [loc], repo.get_story(story.id).revision)
    view, current = look(repo, story.id)
    targets = entity_targets(view, current)
    assert done in targets.keys and done not in {r.claim_id for r in targets.records}
    assert targets.keys[done] == (1, done) and len(targets.keys) == 4 and len(targets.records) == 3


@pytest.mark.req('MEMORY-ENTITIES')
def test_record_without_a_source_scene_takes_the_head_scene(tmp_path):  # Р32: книга серії, запис зі знімка початку
    repo = Repository(tmp_path / 'series')
    item = series_store.create_series(repo, 'Серія')
    _, first, _ = arc_book(tmp_path, 'A', [['A']], repo=repo)
    into_series(repo, first, item.id, 1)
    _, story, scenes = arc_book(tmp_path, 'A A', [['A']], repo=repo, only={99})
    story = into_series(repo, story, item.id, 2)
    add_cards(repo, story.id)
    from storygen.memory.series_start import read_series_start
    previous = read_series_start(repo.read_text(story.series_start_version_id), story.series_start_version_id).journal
    series_claims = {e.claim_id for e in previous.events}
    assert series_claims
    for scene in scenes:
        scene = repo.get_scene(scene.id)
        save_scene_journal(repo, scene, previous, [fact(f'Подія {scene.title}', scene.heads['prose'])])
        previous = load_memory(repo.read_text(repo.get_scene(scene.id).heads['memory']))
    head_scene = repo.get_scene(scenes[1].id)
    view, current = look(repo, story.id)
    targets = entity_targets(view, current)
    record = next(r for r in targets.records if r.claim_id in series_claims)
    assert (record.scene_number, record.scene_id) == (0, head_scene.id)
    assert record.source_version_id == next(e.source_version_id for e in previous.events if e.claim_id == record.claim_id)
    assert targets.records[0].claim_id == record.claim_id  # записи без сцени стоять першими
    own = next(r for r in targets.records if r.claim_id not in series_claims and r.scene_number == 2)
    assert own.scene_id == scenes[1].id


@pytest.mark.req('MEMORY-ENTITIES')
def test_chain_book_uses_the_last_memory_head_only(tmp_path):
    repo, story, scenes = arc_book(tmp_path, 'A A A', [['A']], only={1, 2})  # остання сцена без пам'яті
    add_cards(repo, story.id)
    view, current = look(repo, story.id)
    second = repo.get_scene(scenes[1].id)
    assert lineage_memory_heads(view, story.id) == [(second.id, second.heads['memory'])]
    targets = entity_targets(view, current)
    assert targets.memory_ids == [second.heads['memory']]
    assert [r.scene_number for r in targets.records] == [1, 2]


@pytest.mark.req('MEMORY-ENTITIES')
def test_author_mark_and_complete_records_are_not_targets(tmp_path):
    repo, story, scenes, loc = interleaved(tmp_path)
    c1, c2, c3 = (claims_of(repo, scenes[n])[-1] for n in (0, 1, 2))
    rev = lambda: repo.get_story(story.id).revision
    repo.update_memory_entities(story.id, c1, [], [], rev())  # автор: порожня правка — це теж запис автора
    repo.apply_entity_marks(story.id, {c2: (['c-petro'], [loc])}, rev())  # модель дала все
    repo.apply_entity_marks(story.id, {c3: (['c-ola'], [])}, rev())  # модель дала лише учасників
    view, current = look(repo, story.id)
    targets = entity_targets(view, current)
    by_id = {r.claim_id: r for r in targets.records}
    assert c1 not in by_id and c2 not in by_id
    assert (by_id[c3].needs_participants, by_id[c3].needs_locations) == (False, True)


@pytest.mark.req('MEMORY-ENTITIES')
def test_no_location_cards_means_participants_only(tmp_path):
    repo, story, scenes, _ = interleaved(tmp_path, place=False)
    records = entity_targets(*look(repo, story.id)).records
    assert records and all(r.needs_locations is False and r.needs_participants for r in records)


@pytest.mark.req('MEMORY-ENTITIES')
def test_no_character_cards_means_locations_only(tmp_path):
    repo, story, scenes, _ = interleaved(tmp_path, cards=False)
    records = entity_targets(*look(repo, story.id)).records
    assert records and all(r.needs_participants is False and r.needs_locations for r in records)


@pytest.mark.req('MEMORY-ENTITIES')
def test_book_without_any_cards_has_no_targets(tmp_path):
    repo, story, scenes, _ = interleaved(tmp_path, cards=False, place=False)
    assert entity_targets(*look(repo, story.id)).records == []


@pytest.mark.req('MEMORY-ENTITIES')
def test_state_needs_only_locations(tmp_path):
    from storygen.memory.journal import _add_event
    state = lambda n, p, prev: [_add_event('character_states', f'Халат {n}', p, 'Анна йде містом', 0, ['c-ola'])]
    repo, story, scenes, _ = interleaved(tmp_path, events=state)
    records = entity_targets(*look(repo, story.id)).records
    assert records and all(r.category == 'character_states' for r in records)
    assert all((r.needs_participants, r.needs_locations) == (False, True) for r in records)


@pytest.mark.req('MEMORY-ENTITIES')
def test_catalogue_lists_cards_with_other_names_and_canonical_locations(tmp_path):
    repo, story, scenes, loc = interleaved(tmp_path, cards=False)
    add_cards(repo, story.id, [card('c-ola', 'Оля', [{'id': 'e1', 'text': 'Інше ім’я: Ольга, Олька', 'availability': 'timeless',
                                                       'origin': 'author', 'sources': []}]), card('c-petro', 'Петро')])
    catalogue = entity_catalogue(*look(repo, story.id))
    assert [(i, name) for i, name, _ in catalogue.cards] == [('c-ola', 'Оля'), ('c-petro', 'Петро')]
    assert catalogue.cards[0][2] == ('Ольга', 'Олька') and catalogue.cards[1][2] == ()
    assert [path for _, path in catalogue.locations] == ['Маяк', 'Маяк / ліхтарна'] and catalogue.locations[1][0] == loc


def marked(tmp_path):
    """A book with a model mark with participants only (claim x), an author mark (claim a) and an unmarked record (claim y)."""
    repo, story, scenes, loc = interleaved(tmp_path, events=lambda n, p, prev: [fact(f'Подія {n}{k}', p) for k in 'abc'])
    x, a, y = claims_of(repo, scenes[2])[0], claims_of(repo, scenes[2])[1], claims_of(repo, scenes[2])[2]
    rev = lambda: repo.get_story(story.id).revision
    repo.apply_entity_marks(story.id, {x: (['c-ola'], [])}, rev())
    repo.update_memory_entities(story.id, a, ['c-petro'], [], rev())
    return repo, story, loc, x, a, y


@pytest.mark.req('MEMORY-ENTITIES')
def test_empty_answer_keeps_existing_model_fields(tmp_path):
    repo, story, loc, x, a, y = marked(tmp_path)
    view, current = look(repo, story.id)
    prepared = prepare_entity_marks(view, current, {x: ([], [])}, asked=[x])
    assert prepared.marks == {} and prepared.nothing_found == [] and prepared.skipped == []  # не стирається й не дублюється
    prepared = prepare_entity_marks(view, current, {x: ([], [loc])}, asked=[x])
    assert prepared.marks == {x: (['c-ola'], [loc])}
    prepared = prepare_entity_marks(view, current, {x: (['c-petro'], [])}, asked=[x])
    assert prepared.marks == {x: (['c-petro'], [])}  # непорожня відповідь замінює поле
    repo.apply_entity_marks(story.id, prepared.marks, current.revision)
    # застосування нічого не стирає: порожня відповідь через сховище лишає позначку
    again = prepare_entity_marks(*look(repo, story.id), {x: ([], [])}, asked=[x])
    assert again.marks == {} and again.nothing_found == []


@pytest.mark.req('MEMORY-ENTITIES')
def test_nothing_found_for_a_record_without_a_mark(tmp_path):
    repo, story, loc, x, a, y = marked(tmp_path)
    view, current = look(repo, story.id)
    assert prepare_entity_marks(view, current, {}, asked=[y]).nothing_found == [y]
    assert prepare_entity_marks(view, current, {y: ([], [])}, asked=[y]).nothing_found == [y]
    assert prepare_entity_marks(view, current, {y: (['c-ola'], [])}, asked=[y]).marks == {y: (['c-ola'], [])}


@pytest.mark.req('MEMORY-ENTITIES')
def test_gone_record_and_deleted_ids_are_skipped_with_reasons(tmp_path):
    repo, story, loc, x, a, y = marked(tmp_path)
    view, current = look(repo, story.id)
    prepared = prepare_entity_marks(view, current, {'gone': (['c-ola'], []), y: (['deleted-card'], ['deleted-loc'])},
                                    asked=['gone', y])
    assert prepared.skipped == [('gone', SKIP_GONE), (y, SKIP_IDS_GONE)] and prepared.marks == {}
    kept = prepare_entity_marks(view, current, {y: (['deleted-card', 'c-ola'], [])}, asked=[y])
    assert kept.marks == {y: (['c-ola'], [])} and kept.skipped == []


@pytest.mark.req('MEMORY-ENTITIES')
def test_author_mark_is_left_untouched(tmp_path):
    repo, story, loc, x, a, y = marked(tmp_path)
    prepared = prepare_entity_marks(*look(repo, story.id), {a: (['c-ola'], [loc])}, asked=[a])
    assert a not in prepared.marks and prepared.nothing_found == [] and prepared.skipped == []


@pytest.mark.req('MEMORY-ENTITIES')
def test_only_asked_records_are_prepared_and_state_participants_are_dropped(tmp_path):
    from storygen.memory.journal import _add_event
    state = lambda n, p, prev: [_add_event('character_states', f'Халат {n}', p, 'Анна йде містом', 0, ['c-ola'])]
    repo, story, scenes, loc = interleaved(tmp_path, events=state)
    s1, s2 = claims_of(repo, scenes[2])[:2]
    view, current = look(repo, story.id)
    only_participants = prepare_entity_marks(view, current, {s1: (['c-ola'], [])}, asked=[s1])
    assert only_participants.marks == {} and only_participants.nothing_found == [s1] and only_participants.skipped == []
    mixed = prepare_entity_marks(view, current, {s1: (['c-ola'], [loc]), s2: ([], [loc])}, asked=[s1])
    assert mixed.marks == {s1: ([], [loc])}  # s2 не просили: у пакет не йде
