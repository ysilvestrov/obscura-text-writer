"""LOCATION-ENTRIES-S16: the scenes waiting for the comparison and the write of its answer into the location cards."""
import pytest

from storygen.location_entries import ENTRIES_PER_CARD, Contradiction, EntrySource, LocationConflict, LocationEntry, current_entries
from storygen.place_compare import CompareItem, pair_mark
from storygen.storage import locations as store
from storygen.storage.location_setting import SceneGone, setting_key
from storygen.storage.place_compare import apply_comparison, compare_skip, view_pairs, waiting_compare
from tests.generation.test_location_context import lid, with_brief, write
from storygen.generation.dependencies import save_manual_prose
from storygen.location_setting import SettingItem
from tests.storage.test_location_setting_store import apply, book, capture, turn_bible, turn_flashback


def file_text(id, text, aspect='furniture'):
    return LocationEntry(id=id, aspect=aspect, text=text, availability='timeless', origin='imported')


def prose_text(id, text, scene, aspect='furniture', quote='світлий паркет', **more):
    return LocationEntry(id=id, aspect=aspect, text=text, availability='from_scene', available_from_scene_id=scene.id,
                         origin='memory', sources=[EntrySource(scene_id=scene.id, quote=quote)], **more)


def floor_conflict(scene, id='cf', text='світлий паркет', entry_id='tile', quote='світлий паркет'):
    return LocationConflict(id=id, aspect='floor', entry_id=entry_id, text=text, quote=quote, scene_id=scene.id, origin='memory')


def fill(repo, story, entries, conflicts=(), records=(), card=('Дім', 'Вітальня'), **more):
    def action(db):
        held = store.load_locations(db, story.id)[lid(story, *card)]
        store._write(db, held.model_copy(update={'entries': list(entries), 'conflicts': list(conflicts),
                                                 'contradictions': list(records), **more}))
    write(repo, action)


def written(repo, scene):
    """The setting of the scene is written: its key is the present one."""
    write(repo, lambda db: repo._save_scene(db, repo.get_scene(scene.id).model_copy(
        update={'place_setting_key': setting_key(repo.get_scene(scene.id))})))


def home(tmp_path, *entries, conflicts=(), records=()):
    """«Ранок» (`scene`, the first one) in Дім / Вітальня with prose and its setting written; the card holds `entries(scene)`."""
    repo, story, scene, kitchen = book(tmp_path)
    fill(repo, story, [entry(scene) for entry in entries], [conflict(scene) for conflict in conflicts], records)
    written(repo, scene)
    return repo, story, scene


OLD = lambda scene: file_text('old', 'круглий стіл')
SHELF = lambda scene: file_text('shelf', 'полиця')
NEW = lambda scene: prose_text('new', 'вузький стіл', scene)
TILE = lambda scene: file_text('tile', 'плитка', 'floor')


def request(repo, story, scene):
    return [{'id': new.id, 'marks': [mark for _, _, mark in new.older]}
            for new in view_pairs(repo.context_view(story.id), scene.id).get(scene.id, [])]


def says(n, relation='contradicts', targets=(1,), reason='різна форма'):
    return CompareItem(n=n, relation=relation, targets=list(targets), reason=reason)


def card_of(repo, story, *path):
    with repo.db.connection() as db:
        return store.load_locations(db, story.id)[lid(story, *(path or ('Дім', 'Вітальня')))]


def records(card):
    return [(r.aspect, r.entry_ids, r.by, r.reason, r.decision) for r in card.contradictions]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_contradiction_is_recorded_open_and_the_prose_holds(tmp_path):
    repo, story, scene = home(tmp_path, OLD, SHELF, NEW)
    with_brief(repo, story, scene)
    revision = repo.get_story(story.id).revision
    result = apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1)])
    assert result == {'contradictions': 1, 'compared': 2, 'stale': False, 'dependent_scene_ids': [scene.id]}
    card = card_of(repo, story)
    assert records(card) == [('furniture', ['old', 'new'], 'model', 'різна форма', 'open')]
    assert card.entries[2].compared == [pair_mark('old', 'круглий стіл', 'вузький стіл'), pair_mark('shelf', 'полиця', 'вузький стіл')]
    assert [e.id for e in current_entries({card.id: card}, [card.id], {scene.id: 0}, 0)[card.id]] == ['shelf', 'new']
    assert repo.get_story(story.id).revision == revision + 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_every_target_gets_its_own_record(tmp_path):
    repo, story, scene = home(tmp_path, OLD, SHELF, NEW)
    assert apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1, targets=(2, 1))])['contradictions'] == 2
    assert [r[1] for r in records(card_of(repo, story))] == [['shelf', 'new'], ['old', 'new']]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('relation', ['same', 'adds', 'unsure'])
def test_any_other_answer_only_marks_the_pair(tmp_path, relation):
    repo, story, scene = home(tmp_path, OLD, NEW)
    result = apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1, relation)])
    assert result == {'contradictions': 0, 'compared': 1, 'stale': False, 'dependent_scene_ids': []}
    card = card_of(repo, story)
    assert (records(card), card.entries[1].compared) == ([], [pair_mark('old', 'круглий стіл', 'вузький стіл')])


ALL_ANSWERED = {
    'some of the targets': ([OLD, SHELF, NEW], [], [says(1)]),
    'two new texts against one': ([OLD, NEW, lambda scene: prose_text('n2', 'довгий стіл', scene)], [], [says(1), says(2)]),
    'a floor of a file': ([TILE], [floor_conflict], [says(1)]),
    'a floor that agrees': ([TILE], [floor_conflict], [says(1, 'adds', ())]),
    'two floors of one scene': ([TILE], [floor_conflict, lambda scene: floor_conflict(scene, 'cf2', 'сірі стіни', quote='сірі стіни')],
                                [says(1), says(2)]),
    'a full card': ([TILE, *[lambda scene, n=n: file_text(f'x{n}', f'річ {n}') for n in range(ENTRIES_PER_CARD - 1)]],
                    [floor_conflict], [says(1)])}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('entries,conflicts,answer', ALL_ANSWERED.values(), ids=ALL_ANSWERED)
def test_an_answered_pair_never_waits_again(tmp_path, entries, conflicts, answer):
    repo, story, scene = home(tmp_path, *entries, conflicts=conflicts)
    assert len(request(repo, story, scene)) == len(answer)
    assert apply_comparison(repo, story.id, scene.id, request(repo, story, scene), answer)['stale'] is False
    assert request(repo, story, scene) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_same_text_on_two_merged_cards_is_answered_once_for_each(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    fill(repo, story, [prose_text('twin', 'вузький стіл', scene)], card=('Дім', 'Кухня'), merged_into=lid(story, 'Дім', 'Вітальня'))
    asked = request(repo, story, scene)
    assert sorted(new['id'] for new in asked) == ['new', 'twin']
    assert apply_comparison(repo, story.id, scene.id, asked, [says(1), says(2)])['contradictions'] == 2
    assert request(repo, story, scene) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_floor_of_the_prose_takes_the_place_of_a_file(tmp_path):
    repo, story, scene = home(tmp_path, TILE, conflicts=[floor_conflict])
    assert apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1)])['contradictions'] == 1
    card = card_of(repo, story)
    [new] = [e for e in card.entries if e.id != 'tile']
    assert (new.text, new.origin, new.available_from_scene_id, new.sources) == (
        'світлий паркет', 'memory', scene.id, [EntrySource(scene_id=scene.id, quote='світлий паркет')])
    assert (card.conflicts, records(card)) == ([], [('floor', ['tile', new.id], 'model', 'різна форма', 'open')])
    assert [[e.text for e in current_entries({card.id: card}, [card.id], {scene.id: 0}, at)[card.id]] for at in (-1, 0)] == [
        ['плитка'], ['світлий паркет']]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_full_card_keeps_the_conflict_and_the_text_of_the_file(tmp_path):
    things = [file_text(f'x{n}', f'річ {n}') for n in range(ENTRIES_PER_CARD - 1)]
    repo, story, scene = home(tmp_path, TILE, *[lambda scene, thing=thing: thing for thing in things], conflicts=[floor_conflict])
    result = apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1)])
    card = card_of(repo, story)
    assert (result['contradictions'], result['compared'], card.contradictions, len(card.entries)) == (0, 1, [], ENTRIES_PER_CARD)
    assert card.conflicts == [floor_conflict(scene).model_copy(update={'compared': [pair_mark('tile', 'плитка', 'світлий паркет')]})]


@pytest.mark.req('LOCATION-ENTRIES')
def test_of_two_floors_of_one_scene_the_second_stays_a_conflict_with_the_first(tmp_path):
    second = lambda scene: floor_conflict(scene, 'cf2', 'сірі стіни', quote='сірі стіни')
    repo, story, scene = home(tmp_path, TILE, conflicts=[floor_conflict, second])
    assert apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1), says(2)])['contradictions'] == 1
    card = card_of(repo, story)
    [new] = [e for e in card.entries if e.id != 'tile']
    assert [(c.id, c.entry_id) for c in card.conflicts] == [('cf2', new.id)]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('entries', [
    [lambda scene: file_text('old', 'квадратний стіл'), NEW], [OLD, lambda scene: prose_text('new', 'довгий стіл', scene)], [OLD], [NEW]],
    ids=['older text', 'newer text', 'newer gone', 'older gone'])
def test_a_pair_changed_while_the_model_answered_is_passed_over(tmp_path, entries):
    repo, story, scene = home(tmp_path, OLD, NEW)
    asked = request(repo, story, scene)
    now = [entry(scene) for entry in entries]
    fill(repo, story, now)
    revision = repo.get_story(story.id).revision
    assert apply_comparison(repo, story.id, scene.id, asked, [says(1)]) == {
        'contradictions': 0, 'compared': 0, 'stale': True, 'dependent_scene_ids': []}
    assert (card_of(repo, story).entries, records(card_of(repo, story)), repo.get_story(story.id).revision) == (now, [], revision)


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_pairs_left_are_written_when_another_one_changed(tmp_path):
    repo, story, scene = home(tmp_path, OLD, SHELF, NEW)
    asked = request(repo, story, scene)
    fill(repo, story, [file_text('old', 'квадратний стіл'), SHELF(scene), NEW(scene)])
    assert apply_comparison(repo, story.id, scene.id, asked, [says(1, targets=(1, 2))])['compared'] == 1
    assert [r[1] for r in records(card_of(repo, story))] == [['shelf', 'new']]
    assert [new['marks'] for new in request(repo, story, scene)] == [[pair_mark('old', 'квадратний стіл', 'вузький стіл')]]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_decision_made_while_the_model_answered_stays(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    asked = request(repo, story, scene)
    both = Contradiction(id='k', aspect='furniture', entry_ids=['old', 'new'], by='author', decision='both')
    fill(repo, story, [OLD(scene), NEW(scene)], records=[both])
    assert apply_comparison(repo, story.id, scene.id, asked, [says(1)])['stale'] is True
    assert card_of(repo, story).contradictions == [both]


@pytest.mark.req('LOCATION-ENTRIES')
def test_marks_of_texts_that_are_gone_are_dropped(tmp_path):
    repo, story, scene = home(tmp_path, OLD, lambda scene: prose_text('new', 'вузький стіл', scene, compared=['зникла']))
    apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1, 'same')])
    assert card_of(repo, story).entries[1].compared == [pair_mark('old', 'круглий стіл', 'вузький стіл')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_long_reason_is_cut(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1, reason='а' * 500)])
    assert card_of(repo, story).contradictions[0].reason == 'а' * 300


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_in_the_trash_refuses_the_answer(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    asked = request(repo, story, scene)
    repo.set_scene_trashed(story.id, scene.id, repo.get_scene(scene.id).revision, restore=False)
    with pytest.raises(SceneGone):
        apply_comparison(repo, story.id, scene.id, asked, [says(1)])


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_scenes_that_wait_and_why_others_do_not(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)

    def state():
        view = repo.context_view(story.id)
        return compare_skip(view, view.get_story(story.id), view.get_scene(scene.id)), waiting_compare(view, view.get_story(story.id))
    pair = ('old', 'круглий стіл', pair_mark('old', 'круглий стіл', 'вузький стіл'))
    assert state() == (None, {scene.id: [('new', 'furniture', 'вузький стіл', 'світлий паркет', [pair])]})
    apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1, 'adds', ())])
    assert state() == ('nothing', {})


def unwritten(repo, story, scene):
    write(repo, lambda db: repo._save_scene(db, repo.get_scene(scene.id).model_copy(update={'place_setting_key': 'старий'})))


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('change,reason', [(turn_flashback, 'flashback'), (turn_bible, 'bible'), (unwritten, 'setting')])
def test_a_scene_that_takes_no_comparison(tmp_path, change, reason):
    repo, story, scene = home(tmp_path, OLD, NEW)
    asked = request(repo, story, scene)
    change(repo, story, scene)
    view = repo.context_view(story.id)
    assert (compare_skip(view, view.get_story(story.id), view.get_scene(scene.id)),
            waiting_compare(view, view.get_story(story.id))) == (reason, {})
    assert apply_comparison(repo, story.id, scene.id, asked, [says(1)])['stale'] is True


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_conflict_whose_quote_left_the_scene_does_not_wait(tmp_path):
    repo, story, scene = home(tmp_path, TILE, conflicts=[lambda scene: floor_conflict(scene, quote='чорний мармур')])
    view = repo.context_view(story.id)
    assert waiting_compare(view, view.get_story(story.id)) == {}


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_rerun_of_the_setting_with_the_same_answer_keeps_the_record_and_the_marks(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1)])
    before = card_of(repo, story)
    captured = capture(repo, story, scene)
    apply(repo, story, scene, [SettingItem(place='l2', aspect='furniture', text='вузький стіл', quote='світлий паркет')], captured)
    assert (card_of(repo, story), request(repo, story, scene)) == (before, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_text_first_said_by_a_scene_that_takes_no_stage_waits_in_the_next_one(tmp_path):
    repo, story, scene, kitchen = book(tmp_path)
    both = prose_text('new', 'вузький стіл', scene)
    both = both.model_copy(update={'sources': [*both.sources, EntrySource(scene_id=kitchen.id, quote='білі стіни')]})
    save_manual_prose(repo, kitchen.id, 'На кухні білі стіни.', repo.get_scene(kitchen.id).revision)
    fill(repo, story, [OLD(scene), both])
    written(repo, scene)
    written(repo, kitchen)
    assert list(waiting(repo, story)) == [scene.id]
    turn_flashback(repo, story, scene)
    assert list(waiting(repo, story)) == [kitchen.id]
    assert apply_comparison(repo, story.id, kitchen.id, request(repo, story, kitchen), [says(1)])['contradictions'] == 1


def waiting(repo, story, scene_ids=None):
    view = repo.context_view(story.id)
    return waiting_compare(view, view.get_story(story.id), scene_ids)


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_waiting_scenes_of_a_list(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    assert (list(waiting(repo, story, [scene.id])), waiting(repo, story, ['absent'])) == ([scene.id], {})


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_plan_source_of_a_conflict_is_not_carried_into_the_entry(tmp_path):
    more = EntrySource(scene_id='absent', quote='світлий паркет', kind='plan')
    repo, story, scene = home(tmp_path, TILE, conflicts=[lambda scene: floor_conflict(scene).model_copy(update={
        'sources': [more.model_copy(update={'scene_id': scene.id}), EntrySource(scene_id=scene.id, quote='світлий паркет')]})])
    assert apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1)])['contradictions'] == 1
    assert card_of(repo, story).entries[1].sources == [EntrySource(scene_id=scene.id, quote='світлий паркет')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_mark_of_a_text_on_a_merged_card_is_kept(tmp_path):
    repo, story, scene = home(tmp_path, NEW)
    fill(repo, story, [OLD(scene)], card=('Дім', 'Кухня'), merged_into=lid(story, 'Дім', 'Вітальня'))
    apply_comparison(repo, story.id, scene.id, request(repo, story, scene), [says(1, 'adds', ())])
    assert card_of(repo, story).entries[0].compared == [pair_mark('old', 'круглий стіл', 'вузький стіл')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_of_another_book_refuses_the_answer(tmp_path):
    from storygen.domain import StoryCreate
    repo, story, scene = home(tmp_path, OLD, NEW)
    other = repo.create_story(StoryCreate(title='Інша'))
    with pytest.raises(KeyError, match='Сцена належить іншому твору'):
        apply_comparison(repo, other.id, scene.id, request(repo, story, scene), [says(1)])
