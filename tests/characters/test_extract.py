"""CHARACTER-EXTRACT (R-51): the pure logic of character extraction from prose; no IO, no model."""
import json
from pathlib import Path

import pytest

from storygen.characters.extract import (
    EXTRACT_SCHEMA, ExtractState, CatalogueCard, CatalogueLocation, PlaceScene, PlacesResponse, SceneMeta, SceneProse,
    apply_group, catalogue_text, find_quote, finalize, normalize_with_map, parse_extract, parse_places, places_catalogue,
    plan_groups, short_ids, SKIP_INPUT_LIMIT)
from storygen.location_entries import LocationEntry
from storygen.location_setting import PlaceItem
from storygen.storage.locations import StoryLocation

DATA = Path(__file__).parent.parent / 'fixtures' / 'character_extract'
P1 = ('Іванка йшла лісом і насвистувала.\n\nАнничка сміялася: «Ходімо додому — вже пізно, мамо!» Стара мовчки\n'
      'дивилася на дорогу. **Тут була її хата.**')
P2 = 'Наступного ранку Іванка прокинулась першою. Мирон приніс воду з колодязя. Ганнуся подякувала.'
GROUP = [SceneProse('sc1', 'v1', P1), SceneProse('sc2', 'v2', P2)]
ANNA = CatalogueCard(ref='card-1', name='Анна', names=['Анна', 'Анничка'], existing=True)


def fixture(name):
    return parse_extract((DATA / f'extract_{name}.json').read_text(encoding='utf-8'))


def state(*cards):
    return ExtractState(catalogue=list(cards), scene_order=['sc1', 'sc2'])


def run(st, response):
    if isinstance(response, str):
        response = fixture(response)
    card_numbers, scene_numbers = short_ids(st, ['sc1', 'sc2'])
    return apply_group(st, response, GROUP, scene_numbers=scene_numbers, card_numbers=card_numbers)


def new_cards(st):
    return [card for card in st.catalogue if not card.existing]


@pytest.mark.req('CHARACTER-EXTRACT')
def test_normalized_quote_maps_to_original_span():
    text = 'Дар’я сказала:\n«Ходімо — це **добре** місце»,  і пішла.'
    hit = find_quote([SceneProse('s', 'v', text)], 'ходімо - це добре місце')
    assert hit.quote == 'Ходімо — це **добре** місце' and hit.quote in text
    assert (hit.scene_id, hit.version_id) == ('s', 'v')
    assert find_quote([SceneProse('s', 'v', text)], "ДАР'Я сказала: «Ходімо").quote == 'Дар’я сказала:\n«Ходімо'
    normalized, mapping = normalize_with_map(text)
    assert len(mapping) == len(normalized) and text[mapping[0]] == 'Д'
    assert normalized.startswith("дар'я сказала: \"ходімо - це добре")


@pytest.mark.req('CHARACTER-EXTRACT')
def test_quote_across_scenes_rejected():
    scenes = [SceneProse('a', 'va', 'Кінець першої сцени.'), SceneProse('b', 'vb', 'Початок другої сцени.')]
    assert find_quote(scenes, 'Кінець першої сцени. Початок другої') is None
    assert find_quote(scenes, 'Початок другої').scene_id == 'b'
    assert find_quote(scenes, '...') is None


@pytest.mark.req('CHARACTER-EXTRACT')
def test_groups_whole_scenes_to_budget():
    scenes = [('a', 400, 1), ('b', 400, 1), ('c', 400, 1), ('d', 100, 1)]
    assert plan_groups(scenes, 1000, lambda ids: True) == ([['a', 'b'], ['c', 'd']], [])


@pytest.mark.req('CHARACTER-EXTRACT')
def test_oversized_scene_own_group():
    scenes = [('a', 100, 1), ('b', 3000, 1), ('c', 100, 1)]
    assert plan_groups(scenes, 1000, lambda ids: True) == ([['a'], ['b'], ['c']], [])


@pytest.mark.req('CHARACTER-EXTRACT')
def test_unfit_group_splits_then_skips():
    scenes = [('a', 10, 1), ('b', 10, 1), ('c', 10, 1), ('d', 10, 1)]
    seen = []

    def fits(ids):
        seen.append(list(ids))
        return len(ids) <= 2 and 'd' not in ids
    groups, skipped = plan_groups(scenes, 1000, fits)
    assert groups == [['a', 'b'], ['c']] and skipped == [('d', SKIP_INPUT_LIMIT)]
    assert seen[0] == ['a', 'b', 'c', 'd']
    assert SKIP_INPUT_LIMIT == 'не вміщується в ліміт входу Архіваріуса'


@pytest.mark.req('CHARACTER-EXTRACT')
def test_card_without_verbatim_quote_dropped():
    assert new_cards(run(state(), 'foreign_quote')) == []
    response = parse_extract(json.dumps({'new_cards': [{'key': 'n1', 'name': 'Мирон', 'quotes': ['Мирон ніс воду']}]}))
    assert new_cards(run(state(), response)) == []


@pytest.mark.req('CHARACTER-EXTRACT')
def test_alias_absent_from_prose_dropped():
    result = run(state(), 'valid')
    assert [card.name for card in new_cards(result)] == ['Іванка', 'Анничка', 'Мирон']
    assert new_cards(result)[0].names == ['Іванка'] and new_cards(result)[0].added_names == []
    card_updates = parse_extract(json.dumps({'card_updates': [{'id': 'c1', 'other_names': ['Мирон', 'Леся']}]}))
    updated = run(state(ANNA), card_updates)
    assert [(item.name, item.suggested) for item in updated.catalogue[0].added_names] == [('Мирон', True)]


@pytest.mark.req('CHARACTER-EXTRACT')
def test_lowercase_alias_unsuggested():
    card = new_cards(run(state(), 'stara'))[0]
    assert [(item.name, item.suggested) for item in card.added_names] == [('стара', False)]
    assert card.quotes[0].quote == 'Стара мовчки\nдивилася на дорогу' and card.first_scene_id == 'sc1'
    assert card.quotes[0].version_id == 'v1'


@pytest.mark.req('CHARACTER-EXTRACT')
def test_duplicate_by_name_merges_as_names():
    result = run(state(ANNA), 'duplicate')
    assert new_cards(result) == [] and len(result.catalogue) == 1
    assert [(item.name, item.suggested) for item in result.catalogue[0].added_names] == [('Ганнуся', True)]
    assert result.catalogue[0].quotes == [] and result.casts == {'sc1': ['card-1']}
    twice = parse_extract(json.dumps({'new_cards': [
        {'key': 'n1', 'name': 'Мирон', 'quotes': ['Мирон приніс воду']},
        {'key': 'n2', 'name': 'мирон', 'other_names': ['Ганнуся'], 'quotes': ['Мирон приніс воду']}],
        'scenes': [{'scene': 's2', 'participants': ['n1', 'n2']}]}))
    merged = run(state(), twice)
    assert [card.name for card in merged.catalogue] == ['Мирон'] and merged.casts == {'sc2': ['new1']}
    assert [item.name for item in merged.catalogue[0].added_names] == ['Ганнуся']
    assert len(merged.catalogue[0].quotes) == 1


@pytest.mark.req('CHARACTER-EXTRACT')
def test_invented_scene_id_dropped():
    result = run(state(ANNA), 'invented_scene')
    assert result.casts == {'sc1': ['card-1']} and result.scores == {}
    assert result.catalogue[0].added_names == [] and result.groups_done == 1


@pytest.mark.req('CHARACTER-EXTRACT')
def test_empty_object_is_noop():
    st = state(ANNA)
    result = run(st, 'empty')
    assert result.catalogue == st.catalogue and result.casts == {} and result.scores == {}
    assert result.groups_done == 1 and st.groups_done == 0
    known_id_as_key = parse_extract(json.dumps({'new_cards': [
        {'key': 'c1', 'name': 'Мирон', 'quotes': ['Мирон приніс воду']}], 'scenes': [{'scene': 's2', 'participants': ['c1']}]}))
    assert run(st, known_id_as_key).catalogue == st.catalogue


@pytest.mark.req('CHARACTER-EXTRACT')
def test_valid_response_builds_cards_cast_and_scores():
    result = run(state(), 'valid')
    assert [card.ref for card in result.catalogue] == ['new1', 'new2', 'new3']
    assert result.casts == {'sc1': ['new1', 'new2'], 'sc2': ['new1', 'new3']}
    assert result.scores == {'new1': 0.7, 'new2': 0.2}
    assert result.catalogue[1].quotes[0].quote == 'Ходімо додому — вже пізно, мамо'
    assert catalogue_text(result, 'uk').splitlines()[0] == 'c1: Іванка'
    assert catalogue_text(state(ANNA), 'uk') == 'c1: Анна (інші імена: Анничка)'
    assert short_ids(result, ['sc2']) == ({'c1': 'new1', 'c2': 'new2', 'c3': 'new3'}, {'s2': 'sc2'})


@pytest.mark.req('CHARACTER-EXTRACT')
@pytest.mark.parametrize('payload', [
    '', 'not json', '[]', '{"new_cards": [{"key": "n1", "name": "x", "quotes": [5]}]}',
    '{"new_cards": [{"key": "n1", "name": "x", "other_names": ["a"] , "quotes": ["a"]}], "new_cards": []}',
    '{"protagonist_candidates": [{"id": "c1", "score": NaN}]}',
])
def test_parse_rejects_invalid(payload):
    with pytest.raises(ValueError):
        parse_extract(payload)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_parse_accepts_fence_and_ignores_extra():
    parsed = parse_extract('```json\n{"new_cards": [], "extra": 1}\n```')
    assert parsed.new_cards == [] and parsed.scenes == []


def cards4():
    return [CatalogueCard(ref=ref, name=ref.upper(), names=[ref.upper()], existing=ref == 'a') for ref in 'abcd']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_protagonist_threshold_and_author_marker():
    low = ExtractState(catalogue=cards4(), scores={'a': 0.6, 'b': 0.3, 'c': 0.2, 'd': 0.1})
    assert finalize(low, {}, False)['protagonist'] is None
    high = ExtractState(catalogue=cards4(), scores={'a': 0.5, 'b': 1.0, 'c': 0.5, 'd': 0.25})
    protagonist = finalize(high, {}, False)['protagonist']
    assert protagonist['ref'] == 'b'
    assert [item['ref'] for item in protagonist['scores']] == ['b', 'a', 'c']
    assert finalize(high, {}, True)['protagonist'] is None


@pytest.mark.req('CHARACTER-EXTRACT')
def test_cast_set_vs_add_and_ineligible():
    st = ExtractState(catalogue=[ANNA, CatalogueCard(ref='new1', name='Іванка', names=['Іванка'], existing=False)],
                      casts={'sc1': ['card-1', 'new1'], 'sc2': ['card-1'], 'sc3': ['new1'], 'sc4': ['card-1', 'new1'], 'sc5': []})
    metas = {'sc1': SceneMeta('sc1', True, []), 'sc2': SceneMeta('sc2', True, ['card-1']),
             'sc3': SceneMeta('sc3', False, []), 'sc4': SceneMeta('sc4', True, ['card-1']), 'sc5': SceneMeta('sc5', True, [])}
    result = finalize(st, metas, False)
    assert result['casts'] == [{'scene_id': 'sc1', 'mode': 'set', 'participants': ['card-1', 'new1']},
                               {'scene_id': 'sc4', 'mode': 'add', 'participants': ['new1']}]
    assert [card['key'] for card in result['cards']] == ['new1'] and 'fingerprint' not in result and 'source' not in result


@pytest.mark.req('CHARACTER-EXTRACT')
def test_finalize_cards_name_updates_and_skipped():
    result = run(run(state(ANNA), 'duplicate'), 'valid')
    final = finalize(result, {}, False)
    assert [card['name'] for card in final['cards']] == ['Іванка', 'Мирон']  # Анничка is a known name of card-1
    assert final['cards'][0]['first_scene_id'] == 'sc1' and final['cards'][0]['quotes'][0]['version_id'] == 'v1'
    assert final['name_updates'] == [{'card_id': 'card-1', 'names': [{'name': 'Ганнуся', 'suggested': True}]}]
    skipped = ExtractState(skipped=[('sc9', 'модель не дала відповіді')])
    assert finalize(skipped, {}, False)['skipped_scenes'] == [{'scene_id': 'sc9', 'reason': 'модель не дала відповіді'}]


@pytest.mark.req('CHARACTER-EXTRACT')
def test_over_limit_values_are_trimmed_not_rejected():
    payload = {'new_cards': [
        {'key': 'n1', 'name': 'x', 'other_names': [f'и{i}' for i in range(12)] + ['я' * 81],
         'quotes': ['a' * 301, 'b', 'c', 'd']},
        {'key': 'n2', 'name': 'я' * 81, 'quotes': ['a']}, {'key': 'n3', 'name': 'y', 'quotes': []}],
        'card_updates': [{'id': 'c1', 'other_names': ['я' * 81, 'ок']}],
        'protagonist_candidates': [{'id': 'a', 'score': 1.5}, {'id': 'b', 'score': 0.4}, {'id': 'c', 'score': 0.3},
                                   {'id': 'd', 'score': 0.2}, {'id': 'e', 'score': 0.1}]}
    parsed = parse_extract(json.dumps(payload))
    assert [card.key for card in parsed.new_cards] == ['n1', 'n3']
    assert parsed.new_cards[0].other_names == [f'и{i}' for i in range(10)] and parsed.new_cards[0].quotes == ['b', 'c']
    assert parsed.new_cards[1].quotes == [] and parsed.card_updates[0].other_names == ['ок']
    assert [item.id for item in parsed.protagonist_candidates] == ['b', 'c', 'd']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_protagonist_sum_rounding_over_groups():
    st = state(ANNA)
    for score in (0.7, 0.2, 0.1):
        st = run(st, parse_extract(json.dumps({'protagonist_candidates': [{'id': 'c1', 'score': score}]})))
    assert st.scores['card-1'] < 1.0
    protagonist = finalize(st, {}, False)['protagonist']
    assert protagonist == {'ref': 'card-1', 'scores': [{'ref': 'card-1', 'score': 1.0}]}


@pytest.mark.req('CHARACTER-EXTRACT')
def test_padded_quote_is_stripped_not_rejected():
    # The trim measures the stripped quote: a quote of 300 characters with padding passes the trim, so the schema must
    # strip it too instead of failing the whole answer on its raw length.
    padded = '  ' + 'a' * 300 + '\n'
    parsed = parse_extract(json.dumps({'new_cards': [{'key': 'n1', 'name': 'Іванка', 'quotes': [padded, ' b ']}]}))
    assert parsed.new_cards[0].quotes == ['a' * 300, 'b']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_catalogue_labels_follow_the_story_language():
    assert catalogue_text(state(ANNA), 'uk') == 'c1: Анна (інші імена: Анничка)'
    assert catalogue_text(state(ANNA), 'en') == 'c1: Анна (other names: Анничка)'
    assert (catalogue_text(state(), 'uk'), catalogue_text(state(), 'en')) == ('(порожньо)', '(empty)')


# ---------------------------------------------------------------- LOCATION-ENTRIES §5: the pass over places

ENTRY = {'scene': 's1', 'place': 'l1', 'aspect': 'floor', 'text': 'світла плитка', 'quote': 'світла плитка'}


@pytest.mark.req('LOCATION-ENTRIES')
def test_parse_places_accepts_minimal():
    assert parse_places('{}') == PlacesResponse(scenes=[], entries=[])
    parsed = parse_places(json.dumps({'entries': [ENTRY] * 120}, ensure_ascii=False))
    assert parsed.entries == [PlaceItem(**ENTRY, source='prose', same_as=None)] * 120


@pytest.mark.req('LOCATION-ENTRIES')
def test_parse_places_keeps_an_unknown_source_for_the_rule():
    parsed = parse_places(json.dumps({'entries': [{**ENTRY, 'source': 'memory'}]}, ensure_ascii=False))
    assert parsed.entries == [PlaceItem(**ENTRY, source='memory')]  # `propose_setting` drops the item, not the answer


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('payload', [
    'Ось обстановка: плитка.',
    '{"entries": [], "new_cards": []}',
    json.dumps({'entries': [{**ENTRY, 'extra': 1}]}),
    json.dumps({'entries': [{key: value for key, value in ENTRY.items() if key != 'quote'}]}),
    json.dumps({'entries': [ENTRY] * 121}),
    '{"entries": [], "entries": []}',
])
def test_parse_places_rejects_extra_and_bad_json(payload):
    with pytest.raises(ValueError, match=f'^{EXTRACT_SCHEMA}$'):
        parse_places(payload)


@pytest.mark.req('LOCATION-ENTRIES')
def test_parse_places_trims_scene_places_like_all():
    parsed = parse_places('{"scenes": [{"scene": "s1", "locations": ["l1", "", "Сад", "Ліс", "Поле"]}]}')
    assert parsed.scenes == [PlaceScene(scene='s1', locations=['l1', 'Сад', 'Ліс'])]


PLACES_GROUP = [SceneProse('sc1', 'v1', 'На кухні «Світла» плитка.', 'p1', 'Кухня: стіл.'),
                SceneProse('sc2', None, '', 'p2', 'Сад: лампа над входом.')]
PROPOSED = {'key': 'pr1', 'scene': 'sc1', 'place': 'loc_k', 'aspect': 'furniture', 'text': 'стіл', 'quote': 'стіл',
            'source': 'plan', 'same_as': None}


def places_state():
    return ExtractState(locations=[CatalogueLocation(ref='loc_k', path='Дім / Кухня', existing=True),
                                   CatalogueLocation(ref='newloc1', path='Сад')],
                        catalogue=[ANNA], scene_order=['sc1', 'sc2'], entries=[PROPOSED])


def apply_places(st, *entries, scenes=()):
    response = PlacesResponse.model_validate({'scenes': list(scenes), 'entries': list(entries)})
    # s3 is a scene of the book outside this group
    return apply_group(st, response, PLACES_GROUP, scene_numbers={'s1': 'sc1', 's2': 'sc2', 's3': 'sc3'},
                       card_numbers={}, entry_numbers={'e1': 'le_tile', 'e2': 'pr1'})


def item(**change):
    return {**ENTRY, 'same_as': None, 'source': 'prose', **change}


@pytest.mark.req('LOCATION-ENTRIES')
def test_apply_group_places_maps_short_ids():
    st = places_state()
    result = apply_places(st, item(), item(scene='s2', place='l2', aspect='lighting', text='лампа', quote='лампа над входом',
                                           source='plan', same_as='e2'),
                          item(place='l9'), item(scene='s9'), item(scene='s3'), item(same_as='e7'),
                          item(place='l3'),  # l3 is «Ліс», new in this very answer: the model did not see it
                          scenes=[{'scene': 's1', 'locations': ['l1', 'Ліс']}])
    assert result.entries == [
        PROPOSED,
        {'key': 'pr2', 'scene': 'sc1', 'place': 'loc_k', 'aspect': 'floor', 'text': 'світла плитка',
         'quote': 'світла плитка', 'source': 'prose', 'same_as': None},
        {'key': 'pr3', 'scene': 'sc2', 'place': 'newloc1', 'aspect': 'lighting', 'text': 'лампа',
         'quote': 'лампа над входом', 'source': 'plan', 'same_as': 'pr1'}]
    assert result.dropped == 5
    assert [(location.ref, location.path) for location in result.locations] == [
        ('loc_k', 'Дім / Кухня'), ('newloc1', 'Сад'), ('newloc2', 'Ліс')]
    assert {scene_id: [item.ref for item in places] for scene_id, places in result.scene_locations.items()} == {
        'sc1': ['loc_k', 'newloc2']}
    assert (result.catalogue, result.casts, result.scores, result.groups_done) == ([ANNA], {}, {}, 1)
    assert (st.entries, st.dropped, st.groups_done) == ([PROPOSED], 0, 0)  # the input state is not changed


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('bad', [
    {'aspect': 'general'}, {'aspect': 'кольори'}, {'text': ''}, {'text': '   '}, {'text': 'а' * 301},
    {'text': 'світла\nплитка'}, {'text': 'світла\rплитка'}, {'source': 'memory'}, {'quote': ''}, {'quote': ' … '},
    {'quote': 'темна плитка'},  # not in the prose
    {'quote': 'Кухня: стіл'},  # in the plan, not in the prose it names
    {'quote': 'світла плитка', 'source': 'plan'},  # in the prose, not in the plan it names
])
def test_apply_group_places_drops_what_the_rule_drops_without_cards(bad):
    result = apply_places(places_state(), item(**bad))
    assert (result.entries, result.dropped) == ([PROPOSED], 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_apply_group_places_keeps_the_limits():
    result = apply_places(places_state(), item(text='а' * 300, quote=' «світла» ПЛИТКА. '))
    assert result.entries[1:] == [{'key': 'pr2', 'scene': 'sc1', 'place': 'loc_k', 'aspect': 'floor', 'text': 'а' * 300,
                                   'quote': ' «світла» ПЛИТКА. ', 'source': 'prose', 'same_as': None}]
    assert result.dropped == 0


@pytest.mark.req('LOCATION-ENTRIES')
def test_dropped_item_is_not_shown_to_the_next_group():
    result = apply_places(places_state(), item(quote='темна плитка'),
                          item(aspect='walls', text='сірі', quote='Кухня: стіл', source='plan'))
    assert places_catalogue(result, {}, {}, 'uk') == (
        'l1: Дім / Кухня\n  e1: furniture: стіл (з плану)\n  e2: walls: сірі (з плану)\nl2: Сад',
        {'e1': 'pr1', 'e2': 'pr2'})
    assert places_catalogue(result, {}, {}, 'en')[0] == (
        'l1: Дім / Кухня\n  e1: furniture: стіл (from plan)\n  e2: walls: сірі (from plan)\nl2: Сад')


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_state_writes_no_empty_entries():
    assert ExtractState().model_dump(mode='json') == {
        'catalogue': [], 'locations': [], 'scene_locations': {}, 'casts': {}, 'scores': {}, 'skipped': [],
        'groups_done': 0, 'calls': 0, 'scene_order': [], 'glued': []}


def card(id, path, *entries, merged_into=None):
    return StoryLocation(id=id, story_id='st', path=path, key=path.lower(), merged_into=merged_into,
                         created_at='2026-12-19T00:00:00Z', entries=list(entries))


def entry(id, aspect, text, anchor=None):
    return LocationEntry(id=id, aspect=aspect, text=text, availability='from_scene' if anchor else 'timeless',
                         available_from_scene_id=anchor, origin='author')


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_catalogue_shows_group_entries_and_proposed():
    cards = {'loc_k': card('loc_k', 'Дім / Кухня', entry('le_1', 'floor', 'плитка', 'sc2'),
                           entry('le_2', 'walls', 'сірі', 'sc_gone')),
             'loc_old': card('loc_old', 'Кухня', entry('le_3', 'general', 'Стара\nкухня'), merged_into='loc_k')}
    st = ExtractState(locations=[CatalogueLocation(ref='loc_k', path='Дім / Кухня', existing=True),
                                 CatalogueLocation(ref='newloc1', path='Сад')],
                      entries=[{'key': 'pr1', 'scene': 'sc1', 'place': 'newloc1', 'aspect': 'layout', 'text': 'стежка',
                                'quote': 'стежка', 'source': 'prose', 'same_as': None}])
    text, numbers = places_catalogue(st, cards, {'sc1': 0, 'sc2': 1}, 'uk')
    # every entry of the merge group, also one anchored after the group's scenes; not one anchored in the trash
    assert text == ('l1: Дім / Кухня\n  e1: floor: плитка\n  e2: general: Стара кухня\nl2: Сад\n'
                    '  e3: layout: стежка')
    assert numbers == {'e1': 'le_1', 'e2': 'le_3', 'e3': 'pr1'}
    assert places_catalogue(ExtractState(), cards, {}, 'en') == ('(empty)', {})
