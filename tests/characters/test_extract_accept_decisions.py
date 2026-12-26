"""LOCATION-ENTRIES §5: what the pass over places does not offer, the decisions on conflicts taken while accepting a proposal
and the texts the author refused."""
import json

import pytest

from storygen.location_setting import SettingItem, apply_setting
from storygen.storage import locations as store
from tests.characters.test_extract_accept import item, snapshot
from tests.characters.test_extract_accept_entries import accept, card, found, kitchen_book, published, tile_and_linoleum

BOTH = {'action': 'both', 'text': 'плитка; лінолеум'}


def floors(repo, story, kitchen):
    return [(e.text, e.available_from_scene_id, e.origin) for e in card(repo, story, kitchen).entries]


def conflict_states(repo, story, kitchen):
    return [(c.text, c.status) for c in card(repo, story, kitchen).conflicts]


def two_conflicts(tmp_path):
    """A tile floor in s1 and two other floors in the prose of s2: `pc1` («лінолеум») and `pc2` («килим»)."""
    texts = ['На кухні плитка на підлозі.', 'Там лінолеум на підлозі, а далі килим на підлозі.', 'Тиша.']
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, texts)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'floor', 'плитка', 'плитка на підлозі'),
        found('pr2', s2, kitchen, 'floor', 'лінолеум', 'лінолеум на підлозі'),
        found('pr3', s2, kitchen, 'floor', 'килим', 'килим на підлозі')])
    return repo, story, (s1, s2, s3), kitchen, run


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_text_that_says_nothing_or_repeats_a_part_is_not_offered(tmp_path):
    texts = ['На кухні вікна, дубовий стіл з латунними ніжками, на підлозі світла плитка.', 'Стіл, плитка, стіни.', 'Тиша.']
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, texts)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'windows', 'Вікна', 'вікна'),
        found('pr2', s1, kitchen, 'furniture', 'дубовий стіл з латунними ніжками', 'дубовий стіл з латунними ніжками'),
        found('pr3', s1, kitchen, 'floor', 'світла плитка', 'світла плитка'),
        found('pr4', s2, kitchen, 'furniture', 'стіл', 'Стіл'),
        found('pr5', s2, kitchen, 'floor', 'плитка', 'плитка'),
        found('pr6', s2, kitchen, 'walls', 'стіни', 'стіни')])
    proposal = run.checkpoint['proposal']
    assert [(row['aspect'], row['text']) for row in proposal['entries']] == [
        ('furniture', 'дубовий стіл з латунними ніжками'), ('floor', 'світла плитка')]
    assert (proposal['conflicts'], proposal['entries_repeats'], proposal['entries_dropped']) == ([], 0, 0)
    assert proposal['not_offered'] == [
        {'path': 'Кухня', 'aspect': 'windows', 'text': 'Вікна', 'reason': 'empty', 'existing': None},
        {'path': 'Кухня', 'aspect': 'furniture', 'text': 'стіл', 'reason': 'part', 'existing': 'дубовий стіл з латунними ніжками'},
        {'path': 'Кухня', 'aspect': 'floor', 'text': 'плитка', 'reason': 'part', 'existing': 'світла плитка'},
        {'path': 'Кухня', 'aspect': 'walls', 'text': 'стіни', 'reason': 'empty', 'existing': None}]
    assert proposal['entries'][0]['sources'] == [{'scene_id': s1.id, 'quote': 'дубовий стіл з латунними ніжками', 'kind': 'prose'}]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_plan_item_named_by_a_part_that_is_not_offered_repeats_the_entry_with_its_words(tmp_path):
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, ['На кухні стіл з латунними ніжками.', 'Стіл скрипів.', 'Тиша.'])
    repo.update_scene_plan(s2.id, 'Кухня: дубовий стіл біля вікна.', repo.get_scene(s2.id).revision)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'furniture', 'стіл з латунними ніжками', 'стіл з латунними ніжками'),
        found('pr2', s2, kitchen, 'furniture', 'стіл', 'Стіл скрипів', same_as='pr3'),
        found('pr3', s2, kitchen, 'furniture', 'дубовий стіл', 'дубовий стіл біля вікна', source='plan')])
    proposal = run.checkpoint['proposal']
    assert [(row['text'], row['sources']) for row in proposal['entries']] == [('стіл з латунними ніжками', [
        {'scene_id': s1.id, 'quote': 'стіл з латунними ніжками', 'kind': 'prose'},
        {'scene_id': s2.id, 'quote': 'дубовий стіл біля вікна', 'kind': 'plan'}])]
    assert [row['text'] for row in proposal['not_offered']] == ['стіл']


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('resolution, floor, decision', [
    ({'action': 'replace'}, [('плитка', 0, 'model'), ('лінолеум', 2, 'model')], 'chosen'),
    ({'action': 'from_scene'}, [('плитка', 0, 'model'), ('лінолеум', 2, 'model')], 'since'),
    (BOTH, [('плитка', 0, 'model'), ('лінолеум', 2, 'model'), ('плитка; лінолеум', 0, 'author')], 'merged'),
    ({'action': 'keep'}, [('плитка', 0, 'model'), ('лінолеум', 2, 'model')], 'chosen')])
def test_a_decision_is_taken_with_the_acceptance(tmp_path, resolution, floor, decision):
    repo, story, scenes, kitchen, run = tile_and_linoleum(tmp_path)
    revision = repo.get_story(story.id).revision
    result = accept(repo, story, run, entries=['pe1'], conflicts=['pc1'], resolutions={'pc1': resolution})
    assert (result['applied'], result['skipped']) == ([item('entry', id='pe1'), item('conflict', id='pc1')], [])
    assert result['changed_location_ids'] == [kitchen]
    assert floors(repo, story, kitchen) == [(text, scenes[at].id, origin) for text, at, origin in floor]
    assert conflict_states(repo, story, kitchen) == []
    assert [record.decision for record in card(repo, story, kitchen).contradictions] == [decision]
    assert repo.get_story(story.id).revision == revision + 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_refused_decision_leaves_its_conflict_open_and_the_rest_is_written(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = two_conflicts(tmp_path)
    result = accept(repo, story, run, entries=['pe1'], conflicts=['pc1', 'pc2'],
                    resolutions={'pc2': {'action': 'from_scene'}, 'pc1': {'action': 'from_scene'}})
    assert result['applied'] == [item('entry', id='pe1'), item('conflict', id='pc1')]
    assert result['skipped'] == [{'item': item('conflict', id='pc2', open=True),
                                  'reason': 'Сцена розбіжності не пізніша за наявну відомість'}]
    assert floors(repo, story, kitchen) == [('плитка', s1.id, 'model'), ('лінолеум', s2.id, 'model')]
    assert conflict_states(repo, story, kitchen) == [('килим', 'open')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_conflict_an_earlier_decision_settled_counts_as_applied(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = two_conflicts(tmp_path)
    result = accept(repo, story, run, entries=['pe1'], conflicts=['pc1', 'pc2'], resolutions={
        'pc1': {'action': 'both', 'text': 'плитка; лінолеум; килим'}, 'pc2': {'action': 'replace'}})
    assert result['applied'] == [item('entry', id='pe1'), item('conflict', id='pc1'), item('conflict', id='pc2')]
    assert result['skipped'] == []
    assert floors(repo, story, kitchen) == [('плитка', s1.id, 'model'), ('лінолеум', s2.id, 'model'),
                                            ('плитка; лінолеум; килим', s1.id, 'author')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_conflict_without_a_decision_stays_open_next_to_a_decided_one(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = two_conflicts(tmp_path)
    accept(repo, story, run, entries=['pe1'], conflicts=['pc1', 'pc2'], resolutions={'pc1': {'action': 'keep'}})
    assert conflict_states(repo, story, kitchen) == [('килим', 'open')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_dry_run_with_decisions_and_refusals_writes_nothing(tmp_path):
    repo, story, _, kitchen, run = tile_and_linoleum(tmp_path)
    before = snapshot(repo, story), card(repo, story, kitchen)
    preview = accept(repo, story, run, entries=['pe1'], conflicts=['pc1'], resolutions={'pc1': BOTH}, dry_run=True)
    assert preview['applied'] == [item('entry', id='pe1'), item('conflict', id='pc1')]
    accept(repo, story, run, declined=['pe1'], dry_run=True)
    assert (snapshot(repo, story), card(repo, story, kitchen)) == before


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('choice', [
    {'resolutions': {'pc1': {'action': 'keep'}}},   # the conflict is not chosen
    {'conflicts': ['pc1'], 'resolutions': {'pc1': {'action': 'forget'}}},
    {'conflicts': ['pc1'], 'resolutions': {'pc9': {'action': 'keep'}}},
    {'conflicts': ['pc1'], 'resolutions': {'pc1': {'action': 'both', 'text': 'я' * 301}}},
    {'conflicts': ['pc1'], 'resolutions': {'pc1': {'action': 'both'}}},
    {'declined': ['pe1']},   # also in `entries`
    {'declined': ['pe9']}])
def test_a_choice_the_proposal_does_not_have_is_refused(tmp_path, choice):
    repo, story, _, kitchen, run = tile_and_linoleum(tmp_path)
    before = snapshot(repo, story)
    with pytest.raises(ValueError):
        accept(repo, story, run, entries=['pe1'], **choice)
    assert snapshot(repo, story) == before


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_proposal_from_before_the_decisions_is_accepted_without_them(tmp_path):
    repo, story, _, kitchen, run = tile_and_linoleum(tmp_path)
    del run.checkpoint['proposal']['conflicts'][0]['actions'], run.checkpoint['proposal']['not_offered']
    with repo.write_transaction() as db:
        repo.save_run_in_transaction(db, run)
    accept(repo, story, run, entries=['pe1'], conflicts=['pc1'])
    assert conflict_states(repo, story, kitchen) == [('лінолеум', 'open')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_refused_text_is_offered_by_no_later_search_and_written_by_no_stage(tmp_path):
    repo, story, scenes, kitchen, run = tile_and_linoleum(tmp_path)
    result = accept(repo, story, run, declined=['pe1'])
    assert (result['applied'], result['changed_location_ids'], result['dependent_scene_ids']) == ([], [kitchen], [])
    assert card(repo, story, kitchen).declined == [('floor', 'плитка')]
    again = published(repo, story, scenes, [found('pr1', scenes[0], kitchen, 'floor', 'Плитка.', 'плитка на підлозі')])
    assert (again.checkpoint['proposal']['entries'], again.checkpoint['proposal']['entries_repeats']) == ([], 1)
    stage = apply_setting([card(repo, story, kitchen)], scenes[0].id, {s.id: n for n, s in enumerate(scenes)},
                          'На кухні плитка на підлозі.', {'l1': kitchen}, {},
                          [SettingItem(place='l1', aspect='floor', text='плитка', quote='плитка на підлозі')], str)
    assert (stage.cards[0].entries, stage.added, stage.repeats) == ([], 0, 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_refusal_holds_for_the_cards_merged_together(tmp_path):
    repo, story, scenes, kitchen, run = tile_and_linoleum(tmp_path)
    accept(repo, story, run, declined=['pe1'])
    with repo.write_transaction() as db:
        (room,) = store.ensure_locations(db, story.id, [('Кімната',)])
        store.merge_location(db, story.id, kitchen, room)
    again = published(repo, story, scenes, [found('pr1', scenes[0], room, 'floor', 'плитка', 'плитка на підлозі')])
    assert again.checkpoint['proposal']['entries'] == []
    with repo.write_transaction() as db:   # the author writes it: the refusal is taken back
        store.add_entry(db, story.id, room, 'floor', 'Плитка', 'timeless', None)
    assert card(repo, story, kitchen).declined == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_plan_row_that_was_not_selected_cannot_be_refused(tmp_path):
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, ['Оля пішла.', 'Тиша.', 'Тиша.'])
    repo.update_scene_plan(s1.id, 'Кухня: дубовий стіл.', repo.get_scene(s1.id).revision)
    run = published(repo, story, [s1, s2, s3], [found('pr1', s1, kitchen, 'furniture', 'дубовий стіл', 'дубовий стіл', source='plan')])
    with pytest.raises(ValueError, match='Відхилити можна лише невибрану відомість'):
        accept(repo, story, run, declined=['pe1'])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_card_without_refusals_stores_no_field_for_them(tmp_path):
    repo, story, _, kitchen, run = tile_and_linoleum(tmp_path)
    accept(repo, story, run, entries=['pe1'])
    with repo.db.connection() as db:
        [payload] = db.execute('SELECT payload FROM story_locations WHERE story_id=?', (story.id,)).fetchone()
    assert 'declined' not in json.loads(payload)
