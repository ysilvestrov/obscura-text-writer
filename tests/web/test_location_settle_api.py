"""LOCATION-ENTRIES, MEMORY-LOCATIONS: the author's decision on a merge disagreement («both are right») and the merge of the
places inside two merged ones."""
import json

import pytest

from storygen.domain import SceneCreate
from storygen.location_entries import EntryGiven, EntrySource, LocationConflict, LocationEntry
from storygen.storage import locations as store
from tests.web.test_location_entries_api import (book, brief_section, card_of, entries, entry, lid, revision, seed,
                                                 stored_cards, timeless)


def since(n, scene, text, aspect='floor', origin='author'):
    return LocationEntry(id=f'e{n:03d}', aspect=aspect, text=text, availability='from_scene',
                         available_from_scene_id=scene.id, origin=origin)


def merged_kitchens(tmp_path, own, other):
    """«Кухня» (scene s1) with the entries `own`, and «Кухонька» (scene s2) with `other` merged into it; `own` and `other`
    are given the two scenes."""
    client, repo, story, s1, s2 = book(tmp_path, first='Кухня', second='Кухонька')
    target, source = lid(story, 'Кухня'), lid(story, 'Кухонька')
    seed(repo, story, target, own(s1, s2))
    seed(repo, story, source, other(s1, s2))
    data = client.post(f'/api/stories/{story.id}/locations/{source}/merge',
                       json={'into': target, 'expected_revision': story.revision}).json()
    return client, repo, story, s1, s2, target, source, data


def settle(client, repo, story, card, text, aspect='floor'):
    return client.post(f'/api/stories/{story.id}/locations/{card}/disagreements/{aspect}/settle',
                       json={'text': text, 'expected_revision': revision(repo, story)})


def split(client, repo, story, card):
    return client.post(f'/api/stories/{story.id}/locations/{card}/split', json={'expected_revision': revision(repo, story)}).json()


def view(client, story):
    return client.get(f'/api/stories/{story.id}/locations').json()


def stored(repo, story, card):
    with repo.db.connection() as db:
        return store.load_locations(db, story.id)[card]


def texts(repo, story, card, aspect='floor'):
    return [(e.id, e.text, e.available_from_scene_id, e.origin) for e in stored(repo, story, card).entries if e.aspect == aspect]


def tile_and_linoleum(tmp_path):
    return merged_kitchens(tmp_path, lambda s1, s2: [timeless(1, 'floor', 'плитка')], lambda s1, s2: [timeless(2, 'floor', 'лінолеум')])


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_right_becomes_the_text_of_the_target_and_of_the_scene_request(tmp_path):
    client, repo, story, s1, s2, target, source, data = tile_and_linoleum(tmp_path)
    assert brief_section(repo, s1) == ['— Кухня', '  · покриття: плитка']
    r = settle(client, repo, story, target, 'плитка; лінолеум')
    after = r.json()
    assert (r.status_code, after['story_revision'], after['dependent_scene_ids']) == (200, data['story_revision'] + 1, [s1.id])
    assert (card_of(after, target)['disagreements'], card_of(after, target)['settled']) == ([], ['floor'])
    assert texts(repo, story, target) == [('e001', 'плитка; лінолеум', None, 'author')]
    assert texts(repo, story, source) == [('e002', 'лінолеум', None, 'author')]
    assert brief_section(repo, s1) == ['— Кухня', '  · покриття: плитка; лінолеум']


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_target_without_the_aspect_gets_an_entry_made_for_the_common_text(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path, first='Кухня', second='Кухонька')
    repo.create_scene(story.id, SceneCreate(title='Ніч', beats='Локація: Комірка', character_ids=[]))
    story = repo.get_story(story.id)
    target, one, two = lid(story, 'Кухня'), lid(story, 'Кухонька'), lid(story, 'Комірка')
    said = EntrySource(scene_id=s2.id, quote='Дошки рипіли.')
    file = EntryGiven(kind='file', name='місця.md')
    seed(repo, story, one, [since(1, s2, 'дошки').model_copy(update={'sources': [said]})])
    seed(repo, story, two, [timeless(2, 'floor', 'плитка').model_copy(update={'given': file})])
    client.post(f'/api/stories/{story.id}/locations/{one}/merge', json={'into': target, 'expected_revision': revision(repo, story)})
    client.post(f'/api/stories/{story.id}/locations/{two}/merge', json={'into': target, 'expected_revision': revision(repo, story)})
    assert settle(client, repo, story, target, 'дошки').status_code == 200
    [made] = stored(repo, story, target).entries
    assert (made.text, made.available_from_scene_id, made.origin, made.sources, made.given) == ('дошки', s2.id, 'author', [said], None)
    assert settle(client, repo, story, target, 'плитка').status_code == 404   # decided already
    split(client, repo, story, one)
    assert [e.id for e in stored(repo, story, target).entries] == [made.id]   # «Комірка» still has a floor
    split(client, repo, story, two)
    assert (stored(repo, story, target).entries, stored(repo, story, target).settled) == ([], {})


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_common_text_starts_where_the_earliest_of_its_texts_does_and_keeps_all_their_sources(tmp_path):
    first = EntrySource(scene_id='sc_gone', quote='плитка')
    client, repo, story, s1, s2, target, source, data = merged_kitchens(
        tmp_path, lambda s1, s2: [since(1, s2, 'плитка').model_copy(update={'sources': [EntrySource(scene_id=s2.id, quote='Плитка холодила.'), first]})],
        lambda s1, s2: [since(2, s1, 'килим').model_copy(update={'sources': [EntrySource(scene_id=s1.id, quote='Килим лежав.'),
                                                                            EntrySource(scene_id=s2.id, quote='Килим зник.')]})])
    [found] = card_of(data, target)['disagreements']
    assert [(o['text'], o['start_scene_id']) for o in found['options']] == [('плитка', s2.id), ('килим', s1.id)]
    assert found['both_start_scene_id'] == s1.id
    settle(client, repo, story, target, 'плитка; килим')
    [common] = stored(repo, story, target).entries
    assert (common.id, common.available_from_scene_id) == ('e001', s1.id)
    assert [(s.scene_id, s.quote) for s in common.sources] == [(s2.id, 'Плитка холодила.'), ('sc_gone', 'плитка'), (s1.id, 'Килим лежав.')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_covering_before_a_renovation_keeps_the_start_of_the_common_text(tmp_path):
    client, repo, story, s1, s2, target, source, data = merged_kitchens(
        tmp_path, lambda s1, s2: [timeless(1, 'floor', 'дерево'), since(3, s2, 'плитка')], lambda s1, s2: [timeless(2, 'floor', 'камінь')])
    assert [o['start_scene_id'] for o in card_of(data, target)['disagreements'][0]['options']] == [s2.id, s2.id, s2.id]
    assert settle(client, repo, story, target, 'камінь').status_code == 200
    assert texts(repo, story, target) == [('e001', 'дерево', None, 'author'), ('e003', 'камінь', s2.id, 'author')]
    assert brief_section(repo, s1) == ['— Кухня', '  · покриття: дерево']


@pytest.mark.req('LOCATION-ENTRIES')
def test_choosing_the_own_text_of_the_target_changes_no_entry(tmp_path):
    client, repo, story, s1, s2, target, source, data = tile_and_linoleum(tmp_path)
    after = settle(client, repo, story, target, 'Плитка.').json()
    assert (card_of(after, target)['disagreements'], after['dependent_scene_ids']) == ([], [])
    assert texts(repo, story, target) == [('e001', 'плитка', None, 'author')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_new_text_on_a_merged_card_opens_the_settled_disagreement_again(tmp_path):
    client, repo, story, s1, s2, target, source, data = tile_and_linoleum(tmp_path)
    settle(client, repo, story, target, 'плитка; лінолеум')
    seed(repo, story, source, [timeless(2, 'floor', 'паркет')])
    [found] = card_of(view(client, story), target)['disagreements']
    assert [o['text'] for o in found['options']] == ['плитка; лінолеум', 'паркет']
    settle(client, repo, story, target, 'паркет')
    assert texts(repo, story, target) == [('e001', 'паркет', None, 'author')]
    split(client, repo, story, source)   # the first decision's entry comes back, not the second's
    assert texts(repo, story, target) == [('e001', 'плитка', None, 'author')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_deleting_the_common_text_opens_the_disagreement_again(tmp_path):
    client, repo, story, s1, s2, target, source, data = merged_kitchens(
        tmp_path, lambda s1, s2: [timeless(1, 'floor', 'дерево'), since(3, s2, 'плитка')], lambda s1, s2: [timeless(2, 'floor', 'камінь')])
    settle(client, repo, story, target, 'камінь')
    after = client.request('DELETE', entry(story, target, 'e003'), json={'expected_revision': revision(repo, story)}).json()
    assert [o['text'] for o in card_of(after, target)['disagreements'][0]['options']] == ['дерево', 'камінь']


@pytest.mark.req('LOCATION-ENTRIES')
def test_split_keeps_a_common_text_the_author_changed_since(tmp_path):
    client, repo, story, s1, s2, target, source, data = tile_and_linoleum(tmp_path)
    settle(client, repo, story, target, 'плитка; лінолеум')
    client.put(entry(story, target, 'e001'), json={'aspect': 'floor', 'text': 'плитка під лінолеумом', 'availability': 'timeless',
                                                   'expected_revision': revision(repo, story)})
    split(client, repo, story, source)
    assert texts(repo, story, target) == [('e001', 'плитка під лінолеумом', None, 'author')]
    assert stored(repo, story, target).settled == {}


@pytest.mark.req('LOCATION-ENTRIES')
def test_split_keeps_the_common_text_when_another_entry_took_the_place_of_the_old_one(tmp_path):
    client, repo, story, s1, s2, target, source, data = merged_kitchens(
        tmp_path, lambda s1, s2: [since(1, s2, 'плитка')], lambda s1, s2: [timeless(2, 'floor', 'лінолеум')])
    settle(client, repo, story, target, 'плитка; лінолеум')
    client.post(entries(story, target), json={'aspect': 'floor', 'text': 'паркет', 'availability': 'from_scene',
                                              'available_from_scene_id': s2.id, 'expected_revision': revision(repo, story)})
    split(client, repo, story, source)
    assert [(text, scene) for _, text, scene, _ in texts(repo, story, target)] == [('плитка; лінолеум', None), ('паркет', s2.id)]


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_open_conflict_of_the_target_that_says_the_common_text_is_closed_by_it(tmp_path):
    client, repo, story, s1, s2, target, source, data = tile_and_linoleum(tmp_path)
    same, else_ = [LocationConflict(id=f'c{n}', entry_id='e001', aspect='floor', text=text, quote='', origin='imported',
                                    given=EntryGiven(kind='file', name='місця.md')) for n, text in enumerate(['лінолеум', 'паркет'])]
    seed(repo, story, target, [timeless(1, 'floor', 'плитка')], [same, else_])
    settle(client, repo, story, target, 'лінолеум')
    assert [c.id for c in stored(repo, story, target).conflicts] == ['c1']


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('text, status, detail', [
    ('', 400, 'Відомість не може бути порожньою'), ('я' * 301, 400, None), ('плитка\nкилим', 400, None)])
def test_a_common_text_follows_the_rules_of_an_entry(tmp_path, text, status, detail):
    client, repo, story, s1, s2, target, source, data = tile_and_linoleum(tmp_path)
    before = stored_cards(repo, story)
    r = settle(client, repo, story, target, text)
    assert (r.status_code, stored_cards(repo, story), revision(repo, story)) == (status, before, data['story_revision'])


@pytest.mark.req('LOCATION-ENTRIES')
def test_settling_what_does_not_disagree_is_refused(tmp_path):
    client, repo, story, s1, s2, target, source, data = tile_and_linoleum(tmp_path)
    before = stored_cards(repo, story)
    asked = [(source, 'floor'), (target, 'walls'), (target, 'furniture'), ('loc_0000000000000000', 'floor')]
    assert [settle(client, repo, story, card, 'плитка', aspect).status_code for card, aspect in asked] == [404] * 4
    assert stored_cards(repo, story) == before


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_card_without_a_decision_stores_no_field_for_it(tmp_path):
    client, repo, story, s1, s2, target, source, data = tile_and_linoleum(tmp_path)
    assert 'settled' not in json.loads(stored_cards(repo, story)[target])
    settle(client, repo, story, target, 'плитка; лінолеум')
    assert list(json.loads(stored_cards(repo, story)[target])['settled']) == ['floor']


# ---- places inside two merged places ----
def houses(tmp_path, *paths):
    client, repo, story, s1, s2 = book(tmp_path, first='Дім', second='Будинок')
    for path in paths:
        repo.create_scene(story.id, SceneCreate(title=path, beats=f'Локація: {path}', character_ids=[]))
    return client, repo, repo.get_story(story.id)


def merge(client, repo, story, source, into, **more):
    return client.post(f'/api/stories/{story.id}/locations/{source}/merge',
                       json={'into': into, 'expected_revision': revision(repo, story), **more}).json()


def merged_paths(data):
    return {c['path']: c['target_path'] for c in data['locations'] if c['merged_into']}


@pytest.mark.req('MEMORY-LOCATIONS')
def test_a_nested_merge_takes_the_places_with_one_name_along_at_every_depth(tmp_path):
    client, repo, story = houses(tmp_path, 'Дім / Кухня / Комора', 'Будинок / Кухня / Комора', 'Будинок / Кухня / Піч', 'Будинок / Сад')
    data = merge(client, repo, story, lid(story, 'Будинок'), lid(story, 'Дім'), nested=True)
    assert merged_paths(data) == {'Будинок': 'Дім', 'Будинок / Кухня': 'Дім / Кухня', 'Будинок / Кухня / Комора': 'Дім / Кухня / Комора'}
    data = split(client, repo, story, lid(story, 'Будинок'))   # a split undoes only its own card
    assert merged_paths(data) == {'Будинок / Кухня': 'Дім / Кухня', 'Будинок / Кухня / Комора': 'Дім / Кухня / Комора'}


@pytest.mark.req('MEMORY-LOCATIONS')
def test_a_merge_without_nested_leaves_the_places_inside(tmp_path):
    client, repo, story = houses(tmp_path, 'Дім / Кухня', 'Будинок / Кухня')
    assert merged_paths(merge(client, repo, story, lid(story, 'Будинок'), lid(story, 'Дім'))) == {'Будинок': 'Дім'}


@pytest.mark.req('MEMORY-LOCATIONS')
def test_a_nested_merge_skips_a_pair_the_author_called_different_places(tmp_path):
    client, repo, story = houses(tmp_path, 'Дім / Кухня', 'Будинок / Кухня', 'Дім / Сад', 'Будинок / Сад')
    pair = sorted([lid(story, 'Дім', 'Кухня'), lid(story, 'Будинок', 'Кухня')])
    data = client.post(f'/api/stories/{story.id}/locations/dismiss', json={'a': pair[1], 'b': pair[0], 'expected_revision': story.revision}).json()
    assert data['dismissed'] == [pair]
    data = merge(client, repo, story, lid(story, 'Будинок'), lid(story, 'Дім'), nested=True)
    assert merged_paths(data) == {'Будинок': 'Дім', 'Будинок / Сад': 'Дім / Сад'}


@pytest.mark.req('MEMORY-LOCATIONS')
def test_a_nested_merge_skips_a_name_two_places_of_one_side_have(tmp_path):
    client, repo, story = houses(tmp_path, 'Дім / Кухня', 'Будинок / Кухня', 'Дача / Кухня')
    merge(client, repo, story, lid(story, 'Дача'), lid(story, 'Будинок'))   # now «Будинок» holds two kitchens
    data = merge(client, repo, story, lid(story, 'Будинок'), lid(story, 'Дім'), nested=True)
    assert merged_paths(data) == {'Дача': 'Дім', 'Будинок': 'Дім'}


@pytest.mark.req('MEMORY-LOCATIONS')
def test_a_nested_merge_into_a_merged_card_pairs_the_places_of_its_target(tmp_path):
    client, repo, story = houses(tmp_path, 'Дім / Кухня', 'Будинок / Кухня', 'Дача')
    merge(client, repo, story, lid(story, 'Дача'), lid(story, 'Дім'))
    data = merge(client, repo, story, lid(story, 'Будинок'), lid(story, 'Дача'), nested=True)
    assert merged_paths(data) == {'Дача': 'Дім', 'Будинок': 'Дім', 'Будинок / Кухня': 'Дім / Кухня'}


@pytest.mark.req('MEMORY-LOCATIONS')
def test_a_refused_nested_merge_changes_nothing(tmp_path):
    client, repo, story = houses(tmp_path, 'Дім / Кухня', 'Будинок / Кухня')
    house, home = lid(story, 'Будинок'), lid(story, 'Дім')
    merge(client, repo, story, home, house)
    before = stored_cards(repo, story)
    r = client.post(f'/api/stories/{story.id}/locations/{house}/merge',
                    json={'into': home, 'nested': True, 'expected_revision': revision(repo, story)})
    assert (r.status_code, stored_cards(repo, story)) == (400, before)


@pytest.mark.req('MEMORY-LOCATIONS')
def test_a_suggested_pair_names_the_places_its_merge_takes_along(tmp_path):
    client, repo, story = houses(tmp_path, 'Квартира Джорджа / Кухня', 'Квартира Джоржа / Кухня', 'Квартира Джоржа / Сад')
    [pair] = [s for s in view(client, story)['suggestions'] if '/' not in s['a_path']]
    assert (pair['a_path'], pair['b_path'], pair['nested']) == ('Квартира Джорджа', 'Квартира Джоржа', ['Кухня'])


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_texts_of_a_disagreement_stand_in_the_order_the_cards_appeared():
    cards = {id: store.StoryLocation(id=id, story_id='s', path=id, key=id, merged_into=into, created_at='2026-12-26T00:00:00+00:00',
                                     entries=[timeless(n, 'floor', text)])
             for n, (id, into, text) in enumerate([('z', 'm', 'дошки'), ('m', None, 'плитка'), ('a', 'm', 'килим')])}
    (found,) = store._disagreement_view(cards, 'm', {})
    assert [option['text'] for option in found['options']] == ['плитка', 'дошки', 'килим']
