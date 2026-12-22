"""LOCATION-ENTRIES (stage `place_setting`): the stage key on the scene, the skip reasons, the material the model sees
and the one-transaction write of the stage's answer into location cards (design §4.1–§4.3)."""
import json

import pytest

from storygen.domain import Scene, SceneCreate
from storygen.location_entries import EntrySource, LocationConflict, LocationEntry
from storygen.location_setting import SettingItem
from storygen.storage import locations as store
from storygen.storage.location_setting import (SceneGone, apply_scene_setting, clear_scene_setting, setting_key, setting_material,
                                              setting_skip)
from tests.generation.test_location_context import drop_places, lid, setup, with_brief, write

PROSE = 'У вітальні сірі стіни й світлий паркет. На вікні стоїть лампа.'


def book(tmp_path):
    """«Ранок» in Дім / Вітальня with prose, «Ліс» in Дім / Кухня, «Сад» in Ліс."""
    repo, story, living, kitchen = setup(tmp_path, beats='Хто бере участь: Юлія\nЛокація: Дім / Вітальня\nЮлія чекає.',
                                         other='Локація: Дім / Кухня')
    repo.create_scene(story.id, SceneCreate(title='Сад', beats='Локація: Ліс', character_ids=['j']))
    prose = repo.save_version(story.id, living.id, 'manual', PROSE, [])
    repo.set_head(living.id, 'prose', prose.id, repo.get_scene(living.id).revision)
    return repo, repo.get_story(story.id), repo.get_scene(living.id), repo.get_scene(kitchen.id)


def put(repo, story, card_id, *entries):
    def action(db):
        card = store.load_locations(db, story.id)[card_id]
        store._write(db, card.model_copy(update={'entries': list(entries)}))
    write(repo, action)


def author(id, aspect, text, anchor=None, origin='author'):
    return LocationEntry(id=id, aspect=aspect, text=text, availability='from_scene' if anchor else 'timeless',
                         available_from_scene_id=anchor, origin=origin)


def rows(repo, story, card_id):
    with repo.db.connection() as db:
        card = store.load_locations(db, story.id)[card_id]
    return [(e.aspect, e.text, e.origin, e.availability, e.available_from_scene_id, [(s.scene_id, s.quote) for s in e.sources])
            for e in card.entries]


def floor(text='світлий паркет', place='l2'):
    return SettingItem(place=place, aspect='floor', text=text, quote='світлий паркет')


def lamp(same_as=None):
    return SettingItem(place='l2', aspect='lighting', text='настільна лампа', quote='На вікні стоїть лампа', same_as=same_as)


def capture(repo, story, scene):
    """What the stage captures when its context is built: the material maps and the key."""
    scene = repo.get_scene(scene.id)
    material = setting_material(repo.context_view(story.id), scene)
    return material.places, material.refs, setting_key(scene)


def apply(repo, story, scene, items, captured):
    places, refs, key = captured
    return apply_scene_setting(repo, story.id, scene.id, items, key, places, refs)


def result(added=0, repeats=0, conflicts=0, dropped=0, over_cap=0, dependent=(), changed=False, stale=False):
    return {'added': added, 'repeats': repeats, 'conflicts': conflicts, 'dropped': dropped, 'over_cap': over_cap,
            'dependent_scene_ids': list(dependent), 'changed': changed, 'stale': stale}


def test_payload_without_key_is_unchanged(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    with repo.db.connection() as db:
        payload = db.execute('SELECT payload FROM scenes WHERE id=?', (scene.id,)).fetchone()[0]
    assert 'place_setting_key' not in json.loads(payload)
    assert Scene.model_validate_json(payload).model_dump_json() == payload
    keyed = Scene.model_validate({**json.loads(payload), 'place_setting_key': 'k'})
    assert json.loads(keyed.model_dump_json()) == {**json.loads(payload), 'place_setting_key': 'k'}


def test_key_changes_with_prose_head_or_places_only():
    base = Scene(id='s1', story_id='t', position=0, title='A', heads={'prose': 'p1', 'brief': 'b1'}, location_ids=['b', 'a'])
    expected = '1db65c4c6f0f8e9c01964b863f72d3867e30b9ebe33475feb8f1f53cb8edb0e9'   # sha256('p1\na,b')
    assert setting_key(base) == expected
    other = base.model_copy(update={'title': 'B', 'heads': {'prose': 'p1', 'brief': 'b2'}, 'location_ids': ['a', 'b'],
                                    'revision': 7})
    assert setting_key(other) == expected
    assert setting_key(base.model_copy(update={'heads': {'prose': 'p2', 'brief': 'b1'}})) != expected
    assert setting_key(base.model_copy(update={'location_ids': ['a']})) != expected
    assert setting_key(base.model_copy(update={'heads': {'brief': 'b1'}})) is None
    assert setting_key(base.model_copy(update={'location_ids': []})) is None


@pytest.mark.parametrize('scene_update, story_update, expected', [
    (lambda s: {'location_ids': []}, {}, 'no_places'),
    (lambda s: {'heads': {k: v for k, v in s.heads.items() if k != 'prose'}}, {}, 'no_prose'),
    (lambda s: {'flashback': True}, {}, 'flashback'),
    (lambda s: {'beats': 'Початок: 3 травня, 08:00 (спогад)\n' + s.beats}, {}, 'flashback'),
    (lambda s: {}, {'series_bible': True}, 'bible'),
    (lambda s: {'place_setting_key': setting_key(s)}, {}, 'unchanged'),
    (lambda s: {'place_setting_key': 'старий ключ'}, {}, None),
    (lambda s: {}, {}, None),
])
def test_skip_reasons(tmp_path, scene_update, story_update, expected):
    repo, story, scene, _ = book(tmp_path)
    view = repo.context_view(story.id)
    scene = scene.model_copy(update=scene_update(scene))
    assert setting_skip(view, story.model_copy(update=story_update), scene) == expected


def test_no_prose_is_reported_before_flashback(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    view = repo.context_view(story.id)
    scene = scene.model_copy(update={'heads': {}, 'flashback': True})
    assert setting_skip(view, story, scene) == 'no_prose'


def test_material_lists_subtree_with_current_entries(tmp_path):
    repo, story, scene, kitchen = book(tmp_path)
    put(repo, story, lid(story, 'Дім'), author('le_home', 'walls', 'сірі'))
    put(repo, story, lid(story, 'Дім', 'Кухня'), author('le_tile', 'floor', 'плитка'), author('le_table', 'furniture', 'стіл'),
        author('le_lino', 'floor', 'лінолеум', anchor=kitchen.id))
    put(repo, story, lid(story, 'Дім', 'Вітальня'), author('le_lamp', 'lighting', 'лампа', anchor=kitchen.id))
    put(repo, story, lid(story, 'Ліс'), author('le_moss', 'floor', 'мох'))
    material = setting_material(repo.context_view(story.id), scene)
    assert material.places_text == ('l1: Дім\n'
                                     '  e1 [walls] сірі\n'
                                     'l2: Дім / Вітальня\n'
                                     'l3: Дім / Кухня\n'
                                     '  e2 [floor] плитка\n'
                                     '  e3 [furniture] стіл')
    assert material.scene_places == ['Дім / Вітальня']
    assert material.places == {'l1': lid(story, 'Дім'), 'l2': lid(story, 'Дім', 'Вітальня'), 'l3': lid(story, 'Дім', 'Кухня')}
    assert material.refs == {'e1': 'le_home', 'e2': 'le_tile', 'e3': 'le_table'}
    assert material.prose == PROSE


def test_material_of_a_scene_without_entries_lists_only_places(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    material = setting_material(repo.context_view(story.id), scene)
    assert material.places_text == 'l1: Дім\nl2: Дім / Вітальня\nl3: Дім / Кухня'
    assert material.refs == {}


def test_apply_writes_cards_key_and_revision(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(added=1, changed=True)
    assert repo.get_story(story.id).revision == story.revision + 1
    after = repo.get_scene(scene.id)
    assert after.place_setting_key == setting_key(scene)
    assert (after.revision, after.heads, after.head_revisions) == (scene.revision, scene.heads, scene.head_revisions)
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [
        ('floor', 'світлий паркет', 'memory', 'from_scene', scene.id, [(scene.id, 'світлий паркет')])]


def test_apply_without_card_changes_keeps_revision(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    put(repo, story, lid(story, 'Дім', 'Вітальня'), author('le_parquet', 'floor', 'світлий паркет', origin='imported'))
    revision = repo.get_story(story.id).revision
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(repeats=1)
    assert repo.get_story(story.id).revision == revision
    assert repo.get_scene(scene.id).place_setting_key == setting_key(scene)
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [('floor', 'світлий паркет', 'imported', 'timeless', None, [])]


def test_apply_with_only_dropped_items_writes_the_key(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    assert apply(repo, story, scene, [floor(place='l9'), floor(text='')], capture(repo, story, scene)) == result(dropped=2)
    assert repo.get_story(story.id).revision == story.revision
    assert repo.get_scene(scene.id).place_setting_key == setting_key(scene)


def test_apply_returns_dependent_scenes(tmp_path):
    repo, story, scene, kitchen = book(tmp_path)
    scene = with_brief(repo, story, scene)
    with_brief(repo, story, kitchen)
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(added=1, dependent=[scene.id], changed=True)


def test_rerun_retracts_this_scene_first(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    apply(repo, story, scene, [floor()], capture(repo, story, scene))
    material = setting_material(repo.context_view(story.id), repo.get_scene(scene.id))
    assert material.places_text == 'l1: Дім\nl2: Дім / Вітальня\nl3: Дім / Кухня'
    assert apply(repo, story, scene, [lamp()], capture(repo, story, scene)) == result(added=1, changed=True)
    assert repo.get_scene(scene.id).place_setting_key == setting_key(scene)
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [
        ('lighting', 'настільна лампа', 'memory', 'from_scene', scene.id, [(scene.id, 'На вікні стоїть лампа')])]


def test_identical_rerun_keeps_the_entry_its_conflicts_and_the_revision(tmp_path):
    repo, story, scene, kitchen = book(tmp_path)
    apply(repo, story, scene, [floor()], capture(repo, story, scene))
    living = lid(story, 'Дім', 'Вітальня')
    def raise_conflicts(db):
        card = store.load_locations(db, story.id)[living]
        tile = card.entries[0].id
        store._write(db, card.model_copy(update={'conflicts': [
            LocationConflict(id='lc_kept', aspect='floor', entry_id=tile, text='лінолеум', quote='q', scene_id=kitchen.id,
                             origin='memory', status='kept'),
            LocationConflict(id='lc_open', aspect='floor', entry_id=tile, text='плитка', quote='q', scene_id=kitchen.id,
                             origin='memory')]}))
    write(repo, raise_conflicts)
    with repo.db.connection() as db:
        before = store.load_locations(db, story.id)[living]
    prose = repo.save_version(story.id, scene.id, 'manual', PROSE, [])   # a new prose head with the same text: a new key
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    scene = repo.get_scene(scene.id)
    revision = repo.get_story(story.id).revision
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(repeats=1)
    assert repo.get_story(story.id).revision == revision
    assert repo.get_scene(scene.id).place_setting_key == setting_key(scene)
    with repo.db.connection() as db:
        assert store.load_locations(db, story.id)[living] == before


def new_prose_head(repo, scene):
    """A new prose head with the same text: a new key, the same answer."""
    prose = repo.save_version(scene.story_id, scene.id, 'manual', PROSE, [])
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    return repo.get_scene(scene.id)


def test_identical_rerun_with_own_conflict_keeps_revision(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    put(repo, story, living, author('le_lino', 'floor', 'лінолеум'))
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(conflicts=1, changed=True)
    with repo.db.connection() as db:
        before = store.load_locations(db, story.id)[living]
    scene = new_prose_head(repo, scene)
    revision = repo.get_story(story.id).revision
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(conflicts=1)
    assert repo.get_story(story.id).revision == revision
    with repo.db.connection() as db:
        assert store.load_locations(db, story.id)[living] == before


def test_scene_without_places_clears_its_traces(tmp_path):
    """The scene's source goes: an entry it alone confirmed goes, one the kitchen confirms too is re-anchored there."""
    repo, story, scene, kitchen = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    shared = LocationEntry(id='le_lamp', aspect='lighting', text='лампа', availability='from_scene',
                           available_from_scene_id=scene.id, origin='memory',
                           sources=[{'scene_id': scene.id, 'quote': 'лампа'}, {'scene_id': kitchen.id, 'quote': 'лампа'}])
    put(repo, story, living, shared)
    apply(repo, story, scene, [floor()], capture(repo, story, scene))
    drop_places(repo, scene)
    revision = repo.get_story(story.id).revision
    assert clear_scene_setting(repo, story.id, scene.id) == {'changed': True, 'dependent_scene_ids': []}
    assert repo.get_story(story.id).revision == revision + 1
    assert repo.get_scene(scene.id).place_setting_key is None
    assert rows(repo, story, living) == [('lighting', 'лампа', 'memory', 'from_scene', kitchen.id, [(kitchen.id, 'лампа')])]


def test_clearing_a_scene_without_traces_changes_nothing(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    put(repo, story, lid(story, 'Дім', 'Вітальня'), author('le_lino', 'floor', 'лінолеум'))
    revision = repo.get_story(story.id).revision
    before = repo.get_scene(scene.id)
    assert clear_scene_setting(repo, story.id, scene.id) == {'changed': False, 'dependent_scene_ids': []}
    assert repo.get_story(story.id).revision == revision
    assert repo.get_scene(scene.id) == before
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [('floor', 'лінолеум', 'author', 'timeless', None, [])]


def full_living(scene):
    """199 author entries and the scene's own lamp, sourced by the scene alone: a card at the cap."""
    lamp_entry = LocationEntry(id='le_lamp', aspect='lighting', text='настільна лампа', availability='from_scene',
                               available_from_scene_id=scene.id, origin='memory',
                               sources=[{'scene_id': scene.id, 'quote': 'На вікні стоїть лампа'}])
    return [author(f'le_{n}', 'furniture', f'річ {n}') for n in range(199)] + [lamp_entry]


def test_full_card_with_a_revived_entry_reads_back(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    put(repo, story, living, *full_living(scene))
    revision = repo.get_story(story.id).revision
    assert apply(repo, story, scene, [floor(), lamp()], capture(repo, story, scene)) == result(repeats=1, over_cap=1)
    assert repo.get_story(story.id).revision == revision
    with repo.db.connection() as db:
        assert store.load_locations(db, story.id)[living].entries == full_living(scene)


def test_store_refuses_a_card_over_the_cap(tmp_path, monkeypatch):
    """A defence behind the rule: an outcome with a card over ENTRIES_PER_CARD is never written."""
    from storygen.location_setting import SettingOutcome
    repo, story, scene, _ = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    captured = capture(repo, story, scene)
    with repo.db.connection() as db:
        card = store.load_locations(db, story.id)[living]
    overfull = card.model_copy(update={'entries': [author(f'le_{n}', 'furniture', f'річ {n}') for n in range(201)]})
    monkeypatch.setattr('storygen.storage.location_setting.rerun_setting',
                        lambda *args, **kwargs: SettingOutcome([overfull], 201, 0, 0, 0, 0, [], [], []))
    revision = repo.get_story(story.id).revision
    with pytest.raises(ValueError, match=f'^Картка {living} перевищила б межу 200 відомостей$'):
        apply(repo, story, scene, [floor()], captured)
    assert repo.get_story(story.id).revision == revision
    assert repo.get_scene(scene.id).place_setting_key is None
    assert rows(repo, story, living) == []


def test_single_aspect_item_naming_an_entry_gone_since_the_context_goes_on(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    put(repo, story, lid(story, 'Дім', 'Вітальня'), author('le_rug', 'floor', 'сірий килим'))
    captured = capture(repo, story, scene)
    assert captured[1] == {'e1': 'le_rug'}
    put(repo, story, lid(story, 'Дім', 'Вітальня'))
    named = SettingItem(place='l2', aspect='floor', text='світлий паркет', quote='світлий паркет', same_as='e1')
    assert apply(repo, story, scene, [named], captured) == result(added=1, changed=True)
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [
        ('floor', 'світлий паркет', 'memory', 'from_scene', scene.id, [(scene.id, 'світлий паркет')])]


def test_apply_to_a_trashed_scene_is_refused(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    captured = capture(repo, story, scene)
    repo.set_scene_trashed(story.id, scene.id, scene.revision, restore=False)
    revision = repo.get_story(story.id).revision
    with pytest.raises(SceneGone):
        apply(repo, story, scene, [floor()], captured)
    assert repo.get_story(story.id).revision == revision
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []


def test_entry_added_after_the_context_does_not_repoint_a_ref(tmp_path):
    """The `e<N>` the model saw keeps naming the entry it named then: a new author entry that sorts before it does not
    shift the numbering of the apply."""
    repo, story, scene, _ = book(tmp_path)
    put(repo, story, lid(story, 'Дім', 'Вітальня'), author('le_lamp', 'lighting', 'лампа'))
    captured = capture(repo, story, scene)
    assert captured[1] == {'e1': 'le_lamp'}
    put(repo, story, lid(story, 'Дім'), author('le_home', 'walls', 'сірі'))
    assert apply(repo, story, scene, [lamp(same_as='e1')], captured) == result(repeats=1)
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [('lighting', 'лампа', 'author', 'timeless', None, [])]


def test_item_naming_an_entry_gone_since_the_context_is_dropped(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    put(repo, story, lid(story, 'Дім', 'Вітальня'), author('le_lamp', 'lighting', 'лампа'))
    captured = capture(repo, story, scene)
    put(repo, story, lid(story, 'Дім', 'Вітальня'))
    assert apply(repo, story, scene, [lamp(same_as='e1'), lamp(same_as='e7')], captured) == result(added=1, dropped=1,
                                                                                                 changed=True)
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [
        ('lighting', 'настільна лампа', 'memory', 'from_scene', scene.id, [(scene.id, 'На вікні стоїть лампа')])]


def test_place_gone_since_the_context_drops_its_items(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    places, refs, key = capture(repo, story, scene)
    assert apply(repo, story, scene, [floor()], ({**places, 'l2': 'loc_gone'}, refs, key)) == result(dropped=1)
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []


def test_prose_changed_since_the_context_is_stale_and_writes_nothing(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    captured = capture(repo, story, scene)
    prose = repo.save_version(story.id, scene.id, 'manual', PROSE + ' Нове речення.', [])
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    revision = repo.get_story(story.id).revision
    before = repo.get_scene(scene.id)
    assert apply(repo, story, scene, [floor()], captured) == result(stale=True)
    assert repo.get_story(story.id).revision == revision
    assert repo.get_scene(scene.id) == before
    assert before.place_setting_key is None
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []



def lino_later(kitchen, origin='memory'):
    """«лінолеум» of the living room from the kitchen scene (after «Ранок»)."""
    sources = [EntrySource(scene_id=kitchen.id, quote='лінолеум')] if origin == 'memory' else []
    return LocationEntry(id='le_lino', aspect='floor', text='лінолеум', availability='from_scene',
                         available_from_scene_id=kitchen.id, origin=origin, sources=sources)


def conflicts_of(repo, story, card_id):
    with repo.db.connection() as db:
        card = store.load_locations(db, story.id)[card_id]
    return [(c.aspect, c.entry_id, c.text, c.scene_id, c.status) for c in card.conflicts]


def test_earlier_text_before_a_later_memory_entry_is_a_conflict_and_a_kept_one_is_not_raised_again(tmp_path):
    repo, story, scene, kitchen = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    put(repo, story, living, lino_later(kitchen))
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(conflicts=1, changed=True)
    assert rows(repo, story, living) == [('floor', 'лінолеум', 'memory', 'from_scene', kitchen.id, [(kitchen.id, 'лінолеум')])]
    assert conflicts_of(repo, story, living) == [('floor', 'le_lino', 'світлий паркет', scene.id, 'open')]
    def keep(db):
        card = store.load_locations(db, story.id)[living]
        store._write(db, card.model_copy(update={'conflicts': [c.model_copy(update={'status': 'kept'}) for c in card.conflicts]}))
    write(repo, keep)
    scene = new_prose_head(repo, scene)
    revision = repo.get_story(story.id).revision
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(repeats=1)
    assert (repo.get_story(story.id).revision, conflicts_of(repo, story, living)) == (
        revision, [('floor', 'le_lino', 'світлий паркет', scene.id, 'kept')])


def test_earlier_text_before_a_later_author_entry_is_added(tmp_path):
    repo, story, scene, kitchen = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    put(repo, story, living, lino_later(kitchen, origin='author'))
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(added=1, changed=True)
    assert (rows(repo, story, living), conflicts_of(repo, story, living)) == (
        [('floor', 'лінолеум', 'author', 'from_scene', kitchen.id, []),
         ('floor', 'світлий паркет', 'memory', 'from_scene', scene.id, [(scene.id, 'світлий паркет')])], [])


def test_rerun_that_purges_an_entry_resets_the_key_of_scenes_whose_open_conflicts_went(tmp_path):
    """«Ранок» once gave memory «лінолеум» of the living room; «Ліс» raised an open «плитка» against it. «Ранок» now
    says «світлий паркет»: the linoleum and the conflict go, so «Ліс» loses its key and its stage runs again; «Сад»
    keeps its key."""
    repo, story, scene, kitchen = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    garden = next(s for s in repo.list_scenes(story.id) if s.title == 'Сад')
    prose = repo.save_version(story.id, kitchen.id, 'manual', 'На кухні плитка.', [])
    repo.set_head(kitchen.id, 'prose', prose.id, repo.get_scene(kitchen.id).revision)
    kitchen = repo.get_scene(kitchen.id)
    def seed(db):
        card = store.load_locations(db, story.id)[living]
        lino = LocationEntry(id='le_lino', aspect='floor', text='лінолеум', availability='from_scene',
                             available_from_scene_id=scene.id, origin='memory',
                             sources=[EntrySource(scene_id=scene.id, quote='лінолеум')])
        store._write(db, card.model_copy(update={'entries': [lino], 'conflicts': [
            LocationConflict(id='lc_tile', aspect='floor', entry_id='le_lino', text='плитка', quote='плитка',
                             scene_id=kitchen.id, origin='memory')]}))
        repo._save_scene(db, kitchen.model_copy(update={'place_setting_key': setting_key(kitchen)}))
        repo._save_scene(db, garden.model_copy(update={'place_setting_key': 'ключ саду'}))
    write(repo, seed)
    assert setting_skip(repo.context_view(story.id), story, repo.get_scene(kitchen.id)) == 'unchanged'
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(added=1, changed=True)
    assert (rows(repo, story, living), conflicts_of(repo, story, living)) == (
        [('floor', 'світлий паркет', 'memory', 'from_scene', scene.id, [(scene.id, 'світлий паркет')])], [])
    assert ([repo.get_scene(id).place_setting_key for id in (kitchen.id, garden.id)],
            repo.get_scene(scene.id).place_setting_key) == ([None, 'ключ саду'], setting_key(scene))
    assert setting_skip(repo.context_view(story.id), story, repo.get_scene(kitchen.id)) is None


def test_clearing_a_scene_that_purges_an_entry_resets_the_key_of_scenes_whose_open_conflicts_went(tmp_path):
    """«Ранок» alone gave memory «лінолеум»; «Ліс» raised an open «плитка» against it. «Ранок» loses its places: the
    linoleum and the conflict go, «Ліс» loses its key, «Сад» keeps its own."""
    repo, story, scene, kitchen = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    garden = next(s for s in repo.list_scenes(story.id) if s.title == 'Сад')
    def seed(db):
        card = store.load_locations(db, story.id)[living]
        lino = LocationEntry(id='le_lino', aspect='floor', text='лінолеум', availability='from_scene',
                             available_from_scene_id=scene.id, origin='memory',
                             sources=[EntrySource(scene_id=scene.id, quote='лінолеум')])
        store._write(db, card.model_copy(update={'entries': [lino], 'conflicts': [
            LocationConflict(id='lc_tile', aspect='floor', entry_id='le_lino', text='плитка', quote='плитка',
                             scene_id=kitchen.id, origin='memory')]}))
        repo._save_scene(db, repo.get_scene(scene.id).model_copy(update={'place_setting_key': 'ключ ранку'}))
        repo._save_scene(db, kitchen.model_copy(update={'place_setting_key': 'ключ лісу'}))
        repo._save_scene(db, garden.model_copy(update={'place_setting_key': 'ключ саду'}))
    write(repo, seed)
    drop_places(repo, scene)
    assert clear_scene_setting(repo, story.id, scene.id) == {'changed': True, 'dependent_scene_ids': []}
    assert (rows(repo, story, living), conflicts_of(repo, story, living)) == ([], [])
    assert [repo.get_scene(id).place_setting_key for id in (scene.id, kitchen.id, garden.id)] == [None, None, 'ключ саду']


def turn_flashback(repo, story, scene):
    """The scene became a flashback (its key does not move)."""
    write(repo, lambda db: repo._save_scene(db, repo.get_scene(scene.id).model_copy(update={'flashback': True})))


def turn_bible(repo, story, scene):
    """The story became a series bible (no key moves)."""
    write(repo, lambda db: repo._save_story(db, repo.get_story(story.id).model_copy(update={'series_bible': True})))


@pytest.mark.parametrize('change', [turn_flashback, turn_bible], ids=['flashback', 'bible'])
def test_scene_that_stopped_taking_the_stage_after_the_context_is_stale(tmp_path, change):
    repo, story, scene, _ = book(tmp_path)
    captured = capture(repo, story, scene)
    change(repo, story, scene)
    revision = repo.get_story(story.id).revision
    assert apply(repo, story, scene, [floor()], captured) == result(stale=True)
    assert (rows(repo, story, lid(story, 'Дім', 'Вітальня')), repo.get_scene(scene.id).place_setting_key,
            repo.get_story(story.id).revision) == ([], None, revision)


def watched_book(tmp_path):
    """The book with the author's «лінолеум» in the living room, «Вечір» there too with a key, and keys on «Ліс» (kitchen)
    and «Сад»; «Ранок» says «світлий паркет», an open conflict of «Ранок»."""
    repo, story, scene, kitchen = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    evening = repo.create_scene(story.id, SceneCreate(title='Вечір', beats='Локація: Дім / Вітальня', character_ids=['j']))
    garden = next(s for s in repo.list_scenes(story.id) if s.title == 'Сад')
    put(repo, story, living, author('le_lino', 'floor', 'лінолеум'))
    def keys(db):
        for other, key in ((evening, 'ключ вечора'), (repo.get_scene(kitchen.id), 'ключ лісу'), (garden, 'ключ саду')):
            repo._save_scene(db, repo.get_scene(other.id).model_copy(update={'place_setting_key': key}))
    write(repo, keys)
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(conflicts=1, changed=True)
    return repo, repo.get_story(story.id), scene, (evening, kitchen, garden), living


def forget_scenes(repo, story, card_id):
    """The conflicts of the card as an older book has them: which scenes repeated one is not known."""
    def action(db):
        card = store.load_locations(db, story.id)[card_id]
        store._write(db, card.model_copy(update={'conflicts': [c.model_copy(update={'also': None}) for c in card.conflicts]}))
    write(repo, action)


def know_scenes(repo, story, card_id):
    """The conflicts stay as the stage wrote them."""


CONFLICT_AGE = pytest.mark.parametrize('age, evening_key', [(forget_scenes, None), (know_scenes, 'ключ вечора')],
                                       ids=['older book', 'known scenes'])


def watched_keys(repo, scenes):
    return [repo.get_scene(s.id).place_setting_key for s in scenes]


@CONFLICT_AGE
def test_rerun_that_withdraws_own_conflict_resets_the_keys_of_scenes_that_may_have_repeated_it(tmp_path, age, evening_key):
    """In an older book «Вечір» may have repeated «Ранок»'s conflict: when «Ранок» stops saying it, «Вечір» runs again;
    «Ліс» and «Сад» are in other places and keep their keys. A conflict that knows its scenes resets no key."""
    repo, story, scene, others, living = watched_book(tmp_path)
    age(repo, story, living)
    scene = new_prose_head(repo, scene)
    assert apply(repo, story, scene, [lamp()], capture(repo, story, scene)) == result(added=1, changed=True)
    assert (conflicts_of(repo, story, living), watched_keys(repo, others)) == (
        [], [evening_key, 'ключ лісу', 'ключ саду'])


def test_identical_rerun_with_own_conflict_resets_no_key(tmp_path):
    repo, story, scene, others, living = watched_book(tmp_path)
    scene = new_prose_head(repo, scene)
    revision = repo.get_story(story.id).revision
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(conflicts=1)
    assert (repo.get_story(story.id).revision, watched_keys(repo, others)) == (
        revision, ['ключ вечора', 'ключ лісу', 'ключ саду'])


@CONFLICT_AGE
def test_clearing_a_scene_with_own_conflict_resets_the_keys_of_scenes_that_may_have_repeated_it(tmp_path, age, evening_key):
    repo, story, scene, others, living = watched_book(tmp_path)
    age(repo, story, living)
    drop_places(repo, scene)
    assert clear_scene_setting(repo, story.id, scene.id) == {'changed': True, 'dependent_scene_ids': []}
    assert (conflicts_of(repo, story, living), watched_keys(repo, others)) == (
        [], [evening_key, 'ключ лісу', 'ключ саду'])


# ---------------------------------------------------------------- the scene leaves its places (stale setting, §2)

def plan(repo, scene, places):
    """The author saves a plan of the scene with these places (None: no «Локація:» line)."""
    line = '' if places is None else f'Локація: {places}\n'
    repo.update_scene_plan(scene.id, f'Хто бере участь: Юлія\n{line}Юлія чекає.', repo.get_scene(scene.id).revision)


def read_book(tmp_path):
    """The book after the stage of «Ранок»: its parquet and lamp on the living room, and the key on the scene."""
    repo, story, scene, kitchen = book(tmp_path)
    assert apply(repo, story, scene, [floor(), lamp()], capture(repo, story, scene)) == result(added=2, changed=True)
    return repo, story, repo.get_scene(scene.id), kitchen, lid(story, 'Дім', 'Вітальня')


@pytest.mark.parametrize('places', ['Ліс', None], ids=['another place', 'no place'])
def test_a_plan_with_other_places_takes_the_setting_of_the_scene_off(tmp_path, places):
    repo, story, scene, _, living = read_book(tmp_path)
    revision = repo.get_story(story.id).revision
    plan(repo, scene, places)
    assert (rows(repo, story, living), repo.get_scene(scene.id).place_setting_key, repo.get_story(story.id).revision) == (
        [], None, revision + 1)


@pytest.mark.parametrize('places', ['Дім / Кухня', 'Дім / Вітальня'], ids=['same house', 'same place'])
def test_a_plan_within_the_same_top_place_keeps_the_setting(tmp_path, places):
    repo, story, scene, _, living = read_book(tmp_path)
    before = rows(repo, story, living)
    plan(repo, scene, places)
    assert (len(before), rows(repo, story, living), repo.get_scene(scene.id).place_setting_key) == (
        2, before, scene.place_setting_key)


def test_the_returned_plan_carries_the_reset_key(tmp_path):
    repo, story, scene, _, _ = read_book(tmp_path)
    saved = repo.update_scene_plan(scene.id, 'Хто бере участь: Юлія\nЛокація: Ліс\nЮлія чекає.', scene.revision)
    assert (scene.place_setting_key is None, saved.place_setting_key, repo.get_scene(scene.id).place_setting_key) == (
        False, None, None)


def test_a_scene_that_left_and_came_back_waits_for_its_stage(tmp_path):
    repo, story, scene, _, living = read_book(tmp_path)
    plan(repo, scene, 'Ліс')
    plan(repo, scene, 'Дім / Вітальня')
    back = repo.get_scene(scene.id)
    assert (back.location_ids, setting_key(back)) == (scene.location_ids, scene.place_setting_key)
    assert (rows(repo, story, living), setting_skip(repo.context_view(story.id), story, back)) == ([], None)


def test_a_scene_with_nothing_on_the_cards_keeps_its_key_when_it_leaves(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    apply(repo, story, scene, [], capture(repo, story, scene))
    plan(repo, scene, 'Ліс')
    assert repo.get_scene(scene.id).place_setting_key == setting_key(scene)


def test_removing_a_place_a_model_gave_takes_the_setting_of_the_scene_off(tmp_path):
    repo, story, scene, _, living = read_book(tmp_path)
    write(repo, lambda db: repo._save_scene(db, scene.model_copy(update={'location_source': 'model'})))
    write(repo, lambda db: store.remove_scene_place(repo, db, story.id, living, scene.id))
    assert (rows(repo, story, living), repo.get_scene(scene.id).location_ids, repo.get_scene(scene.id).place_setting_key) == (
        [], [], None)


def test_a_cast_sync_that_moves_the_scene_takes_its_setting_off(tmp_path):
    from storygen.storage.scene_metadata import sync_story_cast
    repo, story, scene, _, living = read_book(tmp_path)
    write(repo, lambda db: repo._save_scene(db, scene.model_copy(update={
        'character_ids': [], 'beats': 'Хто бере участь: Юлія\nЛокація: Ліс'})))
    write(repo, lambda db: sync_story_cast(repo, db, story.id))
    moved = repo.get_scene(scene.id)
    assert (moved.character_ids, moved.location_ids, moved.place_setting_key, rows(repo, story, living)) == (
        ['j'], [lid(story, 'Ліс')], None, [])


def test_a_glue_that_moves_two_scenes_resets_both(tmp_path):
    """«Ранок» gave the floor and «Вечір» disagreed; the glue gives both one new place. The entry goes with «Ранок», the
    conflict with it, and neither scene is written back with its old key."""
    repo, story, scene, kitchen = book(tmp_path)
    plan(repo, scene, 'Дім, Вітальня')
    evening = repo.create_scene(story.id, SceneCreate(title='Вечір', beats='Локація: Дім, Вітальня', character_ids=['j']))
    living = lid(story, 'Дім', 'Вітальня')
    def seed(db):
        card = store.load_locations(db, story.id)[living]
        store._write(db, card.model_copy(update={'entries': [LocationEntry(
            id='le_1', aspect='floor', text='лінолеум', availability='from_scene', available_from_scene_id=scene.id,
            origin='memory', sources=[EntrySource(scene_id=scene.id, quote='лінолеум')])], 'conflicts': [LocationConflict(
                id='lc_1', aspect='floor', entry_id='le_1', text='плитка', quote='плитка', scene_id=evening.id,
                origin='memory', also=[])]}))
        for id in (scene.id, evening.id, kitchen.id):
            repo._save_scene(db, repo.get_scene(id).model_copy(update={'place_setting_key': 'ключ'}))
    write(repo, seed)
    write(repo, lambda db: store.glue_location(repo, db, story.id, 'Дім, Вітальня'))
    assert (rows(repo, story, living), conflicts_of(repo, story, living)) == ([], [])
    assert watched_keys(repo, [scene, evening, kitchen]) == [None, None, 'ключ']


# ---------------------------------------------------------------- a conflict whose quote is gone (stale setting, §3)

def head(repo, scene, text):
    prose = repo.save_version(scene.story_id, scene.id, 'manual', text, [])
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    return repo.get_scene(scene.id)


def disputed(tmp_path, *conflicts):
    """The author's «лінолеум» in the living room and these conflicts on it."""
    repo, story, scene, kitchen = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    put(repo, story, living, author('le_lino', 'floor', 'лінолеум'))
    def seed(db):
        card = store.load_locations(db, story.id)[living]
        store._write(db, card.model_copy(update={'conflicts': [LocationConflict(
            id=id, aspect='floor', entry_id='le_lino', text=text, quote=text, scene_id=(scene, kitchen)[first].id,
            origin='memory', also=[EntrySource(scene_id=(scene, kitchen)[n].id, quote=text) for n in also])
            for id, text, first, also in conflicts]}))
    write(repo, seed)
    return repo, story, scene, kitchen, living


def stored(repo, story, card_id):
    with repo.db.connection() as db:
        return [(c.id, c.scene_id, [s.scene_id for s in c.also]) for c in store.load_locations(db, story.id)[card_id].conflicts]


def shown(repo, story, card_id):
    card = next(c for c in store.locations_view(repo, story.id)['locations'] if c['id'] == card_id)
    return [(c['id'], c['scene_id'], c['quote']) for c in card['conflicts']]


def test_the_view_hides_a_conflict_whose_quote_is_gone_and_writes_nothing(tmp_path):
    repo, story, scene, _, living = disputed(tmp_path, ('lc_1', 'світлий паркет', 0, []))
    assert shown(repo, story, living) == [('lc_1', scene.id, 'світлий паркет')]
    head(repo, scene, 'У вітальні сірі стіни.')
    revision = repo.get_story(story.id).revision
    assert shown(repo, story, living) == []
    assert (stored(repo, story, living), repo.get_story(story.id).revision) == ([('lc_1', scene.id, [])], revision)


def test_the_view_shows_a_conflict_the_plan_still_says(tmp_path):
    repo, story, scene, _, living = disputed(tmp_path, ('lc_1', 'Юлія чекає', 0, []))
    plan(repo, scene, 'Дім / Вітальня')
    assert shown(repo, story, living) == [('lc_1', scene.id, 'Юлія чекає')]


def test_the_view_shows_a_conflict_of_a_trashed_scene(tmp_path):
    repo, story, scene, _, living = disputed(tmp_path, ('lc_1', 'бетон', 0, []))
    repo.set_scene_trashed(story.id, scene.id, repo.get_scene(scene.id).revision, False)
    assert shown(repo, story, living) == [('lc_1', scene.id, 'бетон')]


def test_the_view_shows_the_conflict_by_the_first_scene_that_still_says_it(tmp_path):
    repo, story, scene, kitchen, living = disputed(tmp_path, ('lc_1', 'світлий паркет', 0, [1]))
    head(repo, kitchen, 'Світлий  паркет.')
    head(repo, scene, 'У вітальні сірі стіни.')
    assert shown(repo, story, living) == [('lc_1', kitchen.id, 'світлий паркет')]


def test_a_hidden_conflict_does_not_silence_a_new_one(tmp_path):
    """«Ліс» no longer says «світлий паркет», «Ранок» now does: its conflict is new and the hidden one is gone."""
    repo, story, scene, kitchen, living = disputed(tmp_path, ('lc_1', 'світлий паркет', 1, []))
    head(repo, kitchen, 'На кухні тихо.')
    assert apply(repo, story, scene, [floor()], capture(repo, story, scene)) == result(conflicts=1, changed=True)
    [(id, first, also)] = stored(repo, story, living)
    assert (id == 'lc_1', first, also) == (False, scene.id, [])


# ---------------------------------------------------------------- what waits, and scenes of nested places (stale setting, §7, §8)

def view_card(repo, story, card_id):
    return next(c for c in store.locations_view(repo, story.id)['locations'] if c['id'] == card_id)


def test_the_view_names_the_waiting_scene_of_what_its_stage_gave(tmp_path):
    repo, story, scene, _, living = read_book(tmp_path)
    write(repo, lambda db: store.add_entry(db, story.id, living, 'walls', 'сірі', 'timeless', None))
    write(repo, lambda db: store.edit_entry(db, story.id, living, next(
        e['id'] for e in view_card(repo, story, living)['entries'] if e['aspect'] == 'lighting'), 'lighting', 'люстра', 'timeless', None))
    waits = lambda: [(e['aspect'], e['waiting_scene_ids']) for e in view_card(repo, story, living)['entries']]
    assert waits() == [('floor', []), ('walls', []), ('lighting', [])]
    new_prose_head(repo, scene)
    assert waits() == [('floor', [scene.id]), ('walls', []), ('lighting', [])]


def test_an_entry_accepted_from_the_search_names_no_waiting_scene(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    living = lid(story, 'Дім', 'Вітальня')
    put(repo, story, living, LocationEntry(id='le_1', aspect='floor', text='паркет', availability='from_scene',
                                           available_from_scene_id=scene.id, origin='model',
                                           sources=[EntrySource(scene_id=scene.id, quote='паркет', by='model')]))
    assert store.locations_view(repo, story.id)['waiting_scene_ids'] == [scene.id]
    assert [e['waiting_scene_ids'] for e in view_card(repo, story, living)['entries']] == [[]]


def test_a_conflict_names_the_scene_it_is_shown_by_while_it_waits(tmp_path):
    repo, story, scene, _, living = disputed(tmp_path, ('lc_1', 'світлий паркет', 0, []))
    waits = lambda: [c['waiting_scene_ids'] for c in view_card(repo, story, living)['conflicts']]
    assert waits() == [[scene.id]]
    write(repo, lambda db: repo._save_scene(db, repo.get_scene(scene.id).model_copy(update={'place_setting_key': setting_key(scene)})))
    assert waits() == [[]]


def test_a_card_lists_the_scenes_of_the_places_under_it(tmp_path):
    """«Дім» holds the scene «Дім» itself; «Ранок» and «Ліс» are in its rooms; a room merged into another gives its scene
    to the target."""
    repo, story, scene, kitchen = book(tmp_path)
    house = repo.create_scene(story.id, SceneCreate(title='Дім', beats='Локація: Дім', character_ids=['j']))
    nested = lambda *parts: [(s['id'], s['title'], s['path']) for s in view_card(repo, story, lid(story, *parts))['nested_scenes']]
    assert (nested('Дім'), nested('Дім', 'Вітальня'), nested('Ліс')) == (
        [(scene.id, scene.title, 'Дім / Вітальня'), (kitchen.id, kitchen.title, 'Дім / Кухня')], [], [])
    write(repo, lambda db: store.merge_location(db, story.id, lid(story, 'Дім', 'Кухня'), lid(story, 'Дім', 'Вітальня')))
    assert (nested('Дім'), nested('Дім', 'Кухня'), house.title) == (
        [(scene.id, scene.title, 'Дім / Вітальня'), (kitchen.id, kitchen.title, 'Дім / Вітальня')], [], 'Дім')
