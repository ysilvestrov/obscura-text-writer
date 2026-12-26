"""LOCATION-ENTRIES §5 (PR 3): the entries and conflicts of a proposal of the pass over places and their acceptance."""
import pytest

from storygen.characters.extract_accept import (
    SKIP_CONFLICT_WITHOUT_ENTRY, SKIP_ENTRY_CHANGED, SKIP_SCENE_TRASHED, AcceptRequest, accept_proposal)
from storygen.domain import RevisionConflict, new_id
from storygen.generation import extract_run
from storygen.location_entries import EntrySource, LocationConflict, LocationEntry
from storygen.run_models import Run, RunRequest
from storygen.storage import locations as store
from tests.characters.test_extract_accept import item, snapshot, table_counts
from tests.characters.test_extract_plan import local_role
from tests.generation.test_memory_build import written_book
from tests.storage.test_story_locations import set_model_places

TEXTS = ['На кухні плитка на підлозі. Оля пішла.', 'Тиша в домі.', 'На кухні лінолеум на підлозі.']


def kitchen_book(tmp_path, texts=TEXTS):
    repo, story, scenes = written_book(tmp_path, texts, memory_role=local_role())
    with repo.write_transaction() as db:
        (kitchen,) = store.ensure_locations(db, story.id, [('Кухня',)])
    return repo, story, scenes, kitchen


def found(key, scene, place, aspect, text, quote, source='prose', same_as=None):
    """An entry of `ExtractState.entries` as `apply_group` leaves it."""
    return {'key': key, 'scene': scene.id, 'place': place, 'aspect': aspect, 'text': text, 'quote': quote,
            'source': source, 'same_as': same_as}


def published(repo, story, scenes, entries, dropped=0, **state):
    """A finished run of `scope='places'` whose reading left `entries`; its proposal published by `extract_run.publish`."""
    view = repo.context_view(story.id)
    plan = {'groups': [[s.id for s in scenes]], 'skipped': [], 'calls_bound': 4}
    checkpoint = extract_run.reading_checkpoint(repo, story.id, view, plan, 1000, 'places')
    checkpoint['state'].update(entries=entries, dropped=dropped, **state)
    checkpoint['pending'] = []
    run = Run(id=new_id(), story_id=story.id, request_id='extract', state='completed', tasks=[], checkpoint=checkpoint,
              request=RunRequest(story_id=story.id, mode='character_extract', group_words=1000, extract_scope='places'))
    run.checkpoint = extract_run.publish(repo, run, False)
    repo.enqueue_run(run)
    return run


def accept(repo, story, run, **choice):
    request = AcceptRequest(run_id=run.id, fingerprint=run.checkpoint['proposal']['fingerprint'], **choice)
    return accept_proposal(repo, story.id, request)


def card(repo, story, card_id):
    with repo.db.connection() as db:
        return store.load_locations(db, story.id)[card_id]


def evidence(scene, quote, kind='prose'):
    return {'scene_id': scene.id, 'quote': quote, 'kind': kind}


def tile_and_linoleum(tmp_path):
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'floor', 'плитка', 'плитка на підлозі'),
        found('pr2', s3, kitchen, 'floor', 'лінолеум', 'лінолеум на підлозі')])
    return repo, story, (s1, s2, s3), kitchen, run


@pytest.mark.req('LOCATION-ENTRIES')
def test_publish_places_proposal_entries_and_conflict(tmp_path):
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path)
    before = card(repo, story, kitchen)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'floor', 'плитка', 'плитка на підлозі'),
        found('pr2', s3, kitchen, 'floor', 'лінолеум', 'лінолеум на підлозі')])
    proposal = run.checkpoint['proposal']
    assert proposal['entries'] == [{
        'id': 'pe1', 'scene_id': s1.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'floor', 'text': 'плитка',
        'quote': 'плитка на підлозі', 'source': 'prose', 'sources': [evidence(s1, 'плитка на підлозі')], 'selected': True}]
    assert proposal['conflicts'] == [{
        'id': 'pc1', 'scene_id': s3.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'floor', 'text': 'лінолеум',
        'quote': 'лінолеум на підлозі', 'source': 'prose', 'against': {'proposal_entry': 'pe1'}, 'selected': True,
        'actions': ['keep', 'replace', 'both', 'from_scene'], 'existing_start_scene_id': s1.id}]
    assert (proposal['cards'], proposal['name_updates'], proposal['protagonist'], proposal['casts']) == ([], [], None, [])
    assert (proposal['entries_repeats'], proposal['entries_dropped']) == (0, 0)
    assert card(repo, story, kitchen) == before  # publishing writes no card


@pytest.mark.req('LOCATION-ENTRIES')
def test_publish_conflict_with_a_book_entry_names_its_text(tmp_path):
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path)
    with repo.write_transaction() as db:
        tile = store.add_entry(db, story.id, kitchen, 'floor', 'плитка', 'timeless', None)
    run = published(repo, story, [s1, s2, s3], [found('pr1', s3, kitchen, 'floor', 'лінолеум', 'лінолеум на підлозі')])
    proposal = run.checkpoint['proposal']
    assert proposal['entries'] == []
    assert proposal['conflicts'][0]['against'] == {'entry_id': tile, 'text': 'плитка'}


@pytest.mark.req('LOCATION-ENTRIES')
def test_publish_counts_repeats_and_dropped_and_keeps_the_evidence(tmp_path):
    texts = ['На кухні плитка на підлозі.', 'Тиша в домі.', 'Знову плитка на підлозі кухні.']
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, texts)
    repo.set_scene_trashed(story.id, s2.id, repo.get_scene(s2.id).revision, False)
    run = published(repo, story, [s1, s3], [
        found('pr1', s1, kitchen, 'floor', 'плитка', 'плитка на підлозі'),
        found('pr2', s3, kitchen, 'floor', 'плитка', 'плитка на підлозі кухні'),  # a repeat: s3 is evidence of pe1
        found('pr3', s1, 'newloc1', 'walls', 'білі', 'На кухні'),  # a place that is not a card of the book
        found('pr4', s2, kitchen, 'walls', 'білі', 'Тиша'),  # a scene in the trash
        found('pr5', s3, kitchen, 'walls', 'зелені', 'зелені стіни')], dropped=2)  # the quote is not in the prose
    proposal = run.checkpoint['proposal']
    assert proposal['entries'] == [{
        'id': 'pe1', 'scene_id': s1.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'floor', 'text': 'плитка',
        'quote': 'плитка на підлозі', 'source': 'prose', 'selected': True,
        'sources': [evidence(s1, 'плитка на підлозі'), evidence(s3, 'плитка на підлозі кухні')]}]
    assert proposal['conflicts'] == []
    assert (proposal['entries_repeats'], proposal['entries_dropped']) == (1, 5)


@pytest.mark.req('LOCATION-ENTRIES')
def test_publish_plan_entry_unselected(tmp_path):
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, ['Оля пішла.', '', 'Тиша.'])
    repo.update_scene_plan(s2.id, 'Кухня: дубовий стіл біля вікна.', repo.get_scene(s2.id).revision)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s2, kitchen, 'furniture', 'дубовий стіл', 'дубовий стіл біля вікна', source='plan')])
    proposal = run.checkpoint['proposal']
    assert proposal['entries'] == [{
        'id': 'pe1', 'scene_id': s2.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'furniture',
        'text': 'дубовий стіл', 'quote': 'дубовий стіл біля вікна', 'source': 'plan',
        'sources': [evidence(s2, 'дубовий стіл біля вікна', 'plan')], 'selected': False}]
    plan = repo.get_version(repo.get_scene(s2.id).heads['plan'])
    assert proposal['source']['scenes'][s2.id] == {'version_id': None, 'sha256': None, 'plan_version_id': plan.id,
                                                   'plan_sha256': plan.sha256}


@pytest.mark.req('LOCATION-ENTRIES')
def test_publish_prose_confirmation_selects_a_plan_entry(tmp_path):
    texts = ['Під ногами плитка на підлозі.', 'Тиша.', 'На кухні та сама плитка.']
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, texts)
    repo.update_scene_plan(s1.id, 'Кухня: плитка, дубовий стіл.', repo.get_scene(s1.id).revision)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'furniture', 'дубовий стіл', 'дубовий стіл', source='plan'),
        found('pr2', s1, kitchen, 'floor', 'плитка', 'Кухня: плитка', source='plan'),
        # The same scene's prose, given after its plan in the answer, is proposed first: the plan item repeats it.
        found('pr3', s1, kitchen, 'floor', 'плитка', 'плитка на підлозі'),
        found('pr4', s3, kitchen, 'furniture', 'дубовий стіл', 'та сама плитка', same_as='pr1')])
    entries = {row['aspect']: row for row in run.checkpoint['proposal']['entries']}
    assert entries['floor']['sources'] == [evidence(s1, 'плитка на підлозі'), evidence(s1, 'Кухня: плитка', 'plan')]
    assert (entries['floor']['id'], entries['floor']['source'], entries['floor']['selected']) == ('pe1', 'prose', True)
    # The prose of every scene comes before any plan: the later scene's prose gives the entry, and the plan item it
    # named in `same_as` is its other source.
    assert entries['furniture']['sources'] == [evidence(s3, 'та сама плитка'), evidence(s1, 'дубовий стіл', 'plan')]
    assert (entries['furniture']['id'], entries['furniture']['scene_id'], entries['furniture']['source'],
            entries['furniture']['selected']) == ('pe2', s3.id, 'prose', True)
    assert run.checkpoint['proposal']['entries_repeats'] == 2


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_entry_writes_model_entry(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = tile_and_linoleum(tmp_path)
    scene = set_model_places(repo, s2.id, [kitchen])
    brief = repo.save_version(story.id, s2.id, 'brief', 'Завдання сцени.', [])
    repo.set_head(s2.id, 'brief', brief.id, scene.revision)
    revision = repo.get_story(story.id).revision
    result = accept(repo, story, run, entries=['pe1'])
    (entry,) = card(repo, story, kitchen).entries
    assert entry == LocationEntry(id=entry.id, aspect='floor', text='плитка', availability='from_scene',
                                  available_from_scene_id=s1.id, origin='model',
                                  sources=[EntrySource(scene_id=s1.id, quote='плитка на підлозі', by='model')])
    assert card(repo, story, kitchen).conflicts == []
    assert result['applied'] == [item('entry', id='pe1')] and result['skipped'] == []
    assert result['changed_location_ids'] == [kitchen]
    assert result['dependent_scene_ids'] == [s2.id]  # s2 holds the kitchen and has a brief
    assert repo.get_story(story.id).revision == revision + 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_conflict_without_its_entry_is_skipped(tmp_path):
    repo, story, _, kitchen, run = tile_and_linoleum(tmp_path)
    before, revision = card(repo, story, kitchen), repo.get_story(story.id).revision
    result = accept(repo, story, run, conflicts=['pc1'])
    assert result['skipped'] == [{'item': item('conflict', id='pc1'), 'reason': SKIP_CONFLICT_WITHOUT_ENTRY}]
    assert result['applied'] == [] and result['changed_location_ids'] == [] and result['dependent_scene_ids'] == []
    assert card(repo, story, kitchen) == before and repo.get_story(story.id).revision == revision


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_conflict_with_its_entry(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = tile_and_linoleum(tmp_path)
    revision = repo.get_story(story.id).revision
    result = accept(repo, story, run, entries=['pe1'], conflicts=['pc1'])
    saved = card(repo, story, kitchen)
    (entry,) = saved.entries
    (conflict,) = saved.conflicts
    assert conflict == LocationConflict(id=conflict.id, aspect='floor', entry_id=entry.id, text='лінолеум',
                                        quote='лінолеум на підлозі', scene_id=s3.id, origin='model', status='open', also=[])
    assert result['applied'] == [item('entry', id='pe1'), item('conflict', id='pc1')] and result['skipped'] == []
    assert repo.get_story(story.id).revision == revision + 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_conflict_on_a_book_entry_checks_its_text(tmp_path):
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path)
    with repo.write_transaction() as db:
        tile = store.add_entry(db, story.id, kitchen, 'floor', 'плитка', 'timeless', None)
    run = published(repo, story, [s1, s2, s3], [found('pr1', s3, kitchen, 'floor', 'лінолеум', 'лінолеум на підлозі')])
    preview = accept(repo, story, run, conflicts=['pc1'], dry_run=True)
    assert preview['applied'] == [item('conflict', id='pc1')] and preview['changed_location_ids'] == [kitchen]
    assert card(repo, story, kitchen).conflicts == []  # a dry run writes nothing
    with repo.write_transaction() as db:
        store.edit_entry(db, story.id, kitchen, tile, 'floor', 'камінь', 'timeless', None)
    revision = repo.get_story(story.id).revision
    result = accept(repo, story, run, conflicts=['pc1'])
    assert result['skipped'] == [{'item': item('conflict', id='pc1'), 'reason': SKIP_ENTRY_CHANGED}]
    assert card(repo, story, kitchen).conflicts == [] and repo.get_story(story.id).revision == revision


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_skips_changed_entry(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = tile_and_linoleum(tmp_path)
    with repo.write_transaction() as db:  # between the search and the accept the author adds the same entry
        store.add_entry(db, story.id, kitchen, 'floor', 'плитка', 'from_scene', s1.id)
    before, revision = card(repo, story, kitchen), repo.get_story(story.id).revision
    result = accept(repo, story, run, entries=['pe1'], conflicts=['pc1'])
    assert result['skipped'] == [{'item': item('entry', id='pe1'), 'reason': SKIP_ENTRY_CHANGED},
                                 {'item': item('conflict', id='pc1'), 'reason': SKIP_CONFLICT_WITHOUT_ENTRY}]
    assert result['applied'] == [] and result['changed_location_ids'] == []
    assert card(repo, story, kitchen) == before and repo.get_story(story.id).revision == revision


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_skips_an_entry_whose_quote_left_the_prose(tmp_path):
    from storygen.generation.dependencies import save_manual_prose
    repo, story, (s1, s2, s3), kitchen, run = tile_and_linoleum(tmp_path)
    save_manual_prose(repo, s1.id, 'На кухні тихо.', repo.get_scene(s1.id).revision)
    result = accept(repo, story, run, entries=['pe1'])
    assert result['skipped'] == [{'item': item('entry', id='pe1'), 'reason': SKIP_ENTRY_CHANGED}]
    assert card(repo, story, kitchen).entries == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_skips_an_entry_of_a_trashed_scene(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = tile_and_linoleum(tmp_path)
    repo.set_scene_trashed(story.id, s1.id, repo.get_scene(s1.id).revision, False)
    result = accept(repo, story, run, entries=['pe1'], conflicts=['pc1'])
    assert result['skipped'] == [{'item': item('entry', id='pe1'), 'reason': SKIP_SCENE_TRASHED},
                                 {'item': item('conflict', id='pc1'), 'reason': SKIP_CONFLICT_WITHOUT_ENTRY}]
    assert card(repo, story, kitchen).entries == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_over_cap_refuses_whole_request(tmp_path):
    from storygen.characters.extract import CatalogueLocation, SceneLocation
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path)
    run = published(repo, story, [s1, s2, s3], [found('pr1', s1, kitchen, 'furniture', 'стіл', 'На кухні')],
                    locations=[CatalogueLocation(ref=kitchen, path='Кухня', existing=True).model_dump(),
                               CatalogueLocation(ref='newloc1', path='Кухня / Комора').model_dump()],
                    scene_locations={s1.id: [SceneLocation(ref='newloc1').model_dump()]})
    assert [place['path'] for place in run.checkpoint['proposal']['locations'][0]['places']] == ['Кухня / Комора']
    full = card(repo, story, kitchen).model_copy(update={'entries': [
        LocationEntry(id=f'le_{n}', aspect='furniture', text=f'річ {n}', availability='timeless', origin='author')
        for n in range(200)]})
    with repo.write_transaction() as db:
        store._write(db, full)
    before, counts, places = snapshot(repo, story), table_counts(repo), repo.get_scene(s1.id).location_ids
    with pytest.raises(ValueError) as refused:
        accept(repo, story, run, entries=['pe1'], locations=[{'scene_id': s1.id, 'places': ['Кухня / Комора']}])
    assert str(refused.value) == 'Картка «Кухня»: понад 200 відомостей; пропозицію не прийнято'
    assert not isinstance(refused.value, RevisionConflict)  # 400, not 409
    assert card(repo, story, kitchen) == full and repo.get_scene(s1.id).location_ids == places
    assert snapshot(repo, story) == before and table_counts(repo) == counts


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('choice, message', [
    ({'entries': ['pe9']}, 'Невідома або повторена відомість пропозиції'),
    ({'entries': ['pe1', 'pe1']}, 'Невідома або повторена відомість пропозиції'),
    ({'conflicts': ['pc2']}, 'Невідома або повторена розбіжність пропозиції'),
    ({'conflicts': ['pe1']}, 'Невідома або повторена розбіжність пропозиції')],
    ids=['unknown', 'twice', 'unknown_conflict', 'entry_as_conflict'])
def test_accept_unknown_entry_or_conflict_is_refused(tmp_path, choice, message):
    repo, story, _, kitchen, run = tile_and_linoleum(tmp_path)
    with pytest.raises(ValueError) as refused:
        accept(repo, story, run, **choice)
    assert str(refused.value) == message and not isinstance(refused.value, RevisionConflict)
    assert card(repo, story, kitchen).entries == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_all_scope_unchanged(tmp_path):
    """A proposal of `scope='all'` offers no entries: choosing one is refused; its accept result has the new keys empty."""
    from tests.characters.test_extract_accept import finished_run
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path)
    run = finished_run(repo, story, [s1, s2, s3])
    assert 'entries' not in run.checkpoint['proposal'] and 'conflicts' not in run.checkpoint['proposal']
    with pytest.raises(ValueError) as refused:
        accept(repo, story, run, entries=['pe1'])
    assert not isinstance(refused.value, RevisionConflict)
    result = accept(repo, story, run)
    assert (result['changed_location_ids'], result['dependent_scene_ids'], result['applied']) == ([], [], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_publish_same_as_of_a_dropped_proposal_is_no_same_as(tmp_path):
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, 'newloc1', 'furniture', 'стіл', 'На кухні'),  # dropped: not a card of the book
        found('pr2', s3, kitchen, 'furniture', 'стілець', 'На кухні', same_as='pr1')])
    proposal = run.checkpoint['proposal']
    assert [(row['id'], row['scene_id'], row['text']) for row in proposal['entries']] == [('pe1', s3.id, 'стілець')]
    assert (proposal['entries_repeats'], proposal['entries_dropped']) == (0, 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_entry_keeps_the_other_evidence_of_its_row(tmp_path):
    texts = ['На кухні плитка на підлозі.', 'Тиша в домі.', 'Знову плитка на підлозі кухні.']
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, texts)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'floor', 'плитка', 'плитка на підлозі'),
        found('pr2', s3, kitchen, 'floor', 'плитка', 'плитка на підлозі кухні')])
    accept(repo, story, run, entries=['pe1'])
    (entry,) = card(repo, story, kitchen).entries
    assert (entry.available_from_scene_id, entry.sources) == (s1.id, [
        EntrySource(scene_id=s1.id, quote='плитка на підлозі', by='model'),
        EntrySource(scene_id=s3.id, quote='плитка на підлозі кухні', by='model')])


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_plan_entry_confirmed_by_later_prose(tmp_path):
    texts = ['Оля пішла.', 'Тиша в домі.', 'Біля вікна стояв стіл з дуба.']
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, texts)
    repo.update_scene_plan(s1.id, 'Кухня: дубовий стіл.', repo.get_scene(s1.id).revision)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'furniture', 'дубовий стіл', 'дубовий стіл', source='plan'),
        found('pr2', s3, kitchen, 'furniture', 'стіл з дуба', 'стояв стіл з дуба', same_as='pr1')])
    # The prose item comes first and gives the entry; the plan item it named in `same_as` (another text) repeats it.
    assert run.checkpoint['proposal']['entries'] == [{
        'id': 'pe1', 'scene_id': s3.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'furniture',
        'text': 'стіл з дуба', 'quote': 'стояв стіл з дуба', 'source': 'prose', 'selected': True,
        'sources': [evidence(s3, 'стояв стіл з дуба'), evidence(s1, 'дубовий стіл', 'plan')]}]
    accept(repo, story, run, entries=['pe1'])
    (entry,) = card(repo, story, kitchen).entries
    assert (entry.text, entry.available_from_scene_id, entry.sources) == ('стіл з дуба', s1.id, [
        EntrySource(scene_id=s3.id, quote='стояв стіл з дуба', by='model'),
        EntrySource(scene_id=s1.id, quote='дубовий стіл', by='model', kind='plan')])


@pytest.mark.req('LOCATION-ENTRIES')
def test_entry_on_a_merged_card_goes_to_its_target(tmp_path):
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path)
    with repo.write_transaction() as db:
        hall, nook = store.ensure_locations(db, story.id, [('Сіни',), ('Куток',)])
        store.merge_location(db, story.id, nook, kitchen)
    run = published(repo, story, [s1, s2, s3], [found('pr1', s1, nook, 'floor', 'плитка', 'плитка на підлозі')])
    (row,) = run.checkpoint['proposal']['entries']
    assert (row['card_id'], row['path']) == (kitchen, 'Кухня')
    accept(repo, story, run, entries=['pe1'])
    assert [entry.text for entry in card(repo, story, kitchen).entries] == ['плитка']
    assert card(repo, story, nook).entries == [] and card(repo, story, hall).entries == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_without_entries_reads_no_scene_or_card(tmp_path, monkeypatch):
    """Nothing chosen (an accept of `scope='all'`): the material of entries is never read, so a reader that would
    fail does not stop the accept."""
    from tests.characters.test_extract_accept import finished_run

    def unreadable(*_args):
        raise OSError('прочитано матеріал відомостей')
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path)
    run = finished_run(repo, story, [s1, s2, s3])
    monkeypatch.setattr(store, 'entries_material_in_transaction', unreadable)
    result = accept(repo, story, run)
    assert (result['applied'], result['changed_location_ids'], result['dependent_scene_ids']) == ([], [], [])


def plan_tile_prose_linoleum(tmp_path):
    """The reviewer's probe: s1 says «плитка» only in its plan, s3 says «лінолеум» in its prose; the model gives the
    plan item first."""
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, ['Оля пішла.', 'Тиша в домі.', TEXTS[2]])
    repo.update_scene_plan(s1.id, 'Кухня: плитка на підлозі.', repo.get_scene(s1.id).revision)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'floor', 'плитка', 'плитка на підлозі', source='plan'),
        found('pr2', s3, kitchen, 'floor', 'лінолеум', 'лінолеум на підлозі')])
    return repo, story, (s1, s2, s3), kitchen, run


@pytest.mark.req('LOCATION-ENTRIES')
def test_publish_prose_of_a_later_scene_is_the_entry_and_an_earlier_plan_its_conflict(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = plan_tile_prose_linoleum(tmp_path)
    proposal = run.checkpoint['proposal']
    assert proposal['entries'] == [{
        'id': 'pe1', 'scene_id': s3.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'floor', 'text': 'лінолеум',
        'quote': 'лінолеум на підлозі', 'source': 'prose', 'sources': [evidence(s3, 'лінолеум на підлозі')],
        'selected': True}]
    assert proposal['conflicts'] == [{
        'id': 'pc1', 'scene_id': s1.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'floor', 'text': 'плитка',
        'quote': 'плитка на підлозі', 'source': 'plan', 'against': {'proposal_entry': 'pe1'}, 'selected': False,
        'actions': ['keep', 'replace', 'both', 'from_scene'], 'existing_start_scene_id': s3.id}]


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_default_selection_writes_the_prose_fact(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = plan_tile_prose_linoleum(tmp_path)
    result = accept(repo, story, run, entries=['pe1'])  # the selected rows of the proposal
    saved = card(repo, story, kitchen)
    (entry,) = saved.entries
    assert entry == LocationEntry(id=entry.id, aspect='floor', text='лінолеум', availability='from_scene',
                                  available_from_scene_id=s3.id, origin='model',
                                  sources=[EntrySource(scene_id=s3.id, quote='лінолеум на підлозі', by='model')])
    assert saved.conflicts == []
    assert (result['applied'], result['skipped']) == ([item('entry', id='pe1')], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_conflict_of_an_earlier_scene_with_its_later_entry(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = plan_tile_prose_linoleum(tmp_path)
    result = accept(repo, story, run, entries=['pe1'], conflicts=['pc1'])
    saved = card(repo, story, kitchen)
    (entry,) = saved.entries
    (conflict,) = saved.conflicts
    assert conflict == LocationConflict(id=conflict.id, aspect='floor', entry_id=entry.id, text='плитка',
                                        quote='плитка на підлозі', scene_id=s1.id, origin='model', status='open', also=[])
    assert (result['applied'], result['skipped']) == ([item('entry', id='pe1'), item('conflict', id='pc1')], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_conflict_whose_scene_moved_before_its_entry(tmp_path):
    """Task 4 M3: after a reorder the conflict's scene comes first; the chosen entry is still taken before it."""
    from storygen.authoring.service import reorder_scenes
    repo, story, (s1, s2, s3), kitchen, run = tile_and_linoleum(tmp_path)
    reorder_scenes(repo, story.id, [s3.id, s2.id, s1.id], repo.get_story(story.id).revision)
    result = accept(repo, story, run, entries=['pe1'], conflicts=['pc1'])
    saved = card(repo, story, kitchen)
    (entry,) = saved.entries
    (conflict,) = saved.conflicts
    assert (entry.text, entry.available_from_scene_id) == ('плитка', s1.id)
    assert conflict == LocationConflict(id=conflict.id, aspect='floor', entry_id=entry.id, text='лінолеум',
                                        quote='лінолеум на підлозі', scene_id=s3.id, origin='model', status='open', also=[])
    assert (result['applied'], result['skipped']) == ([item('entry', id='pe1'), item('conflict', id='pc1')], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_proposal_names_its_scope(tmp_path):
    from storygen.characters.extract_accept import current_proposal
    repo, story, _, _, run = tile_and_linoleum(tmp_path)
    assert run.checkpoint['proposal']['scope'] == 'places'
    current = current_proposal(repo, story.id)
    assert (current['run_id'], current['state'], current['scope']) == (run.id, 'completed', 'places')
    assert current['proposal'] == run.checkpoint['proposal']


@pytest.mark.req('LOCATION-ENTRIES')
def test_proposal_published_before_scope_reads_as_all(tmp_path):
    from storygen.characters.extract_accept import current_proposal
    from tests.characters.test_extract_accept import finished_run
    repo, story, scenes, _ = kitchen_book(tmp_path)
    run = finished_run(repo, story, scenes)
    assert 'scope' not in run.checkpoint['proposal']
    current = current_proposal(repo, story.id)
    assert (current['run_id'], current['scope']) == (run.id, 'all')
    assert current['proposal'] == run.checkpoint['proposal']  # the stored body is not changed


TABLE_TEXTS = ['Оля пішла.', 'Біля вікна стояв стіл з дуба.', 'Дубовий стіл скрипів.']


def table_book(tmp_path):
    """s1 plans «дубовий стіл»; s2 and s3 describe it in their prose in other words."""
    repo, story, scenes, kitchen = kitchen_book(tmp_path, TABLE_TEXTS)
    repo.update_scene_plan(scenes[0].id, 'Кухня: дубовий стіл.', repo.get_scene(scenes[0].id).revision)
    return repo, story, scenes, kitchen


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('answer_order', [(1, 2), (2, 1)], ids=['scene_order', 'later_scene_first'])
def test_publish_two_prose_confirmations_of_one_plan_item_are_one_row(tmp_path, answer_order):
    """Whatever order the answer lists them in, the prose items are processed in scene order: the first gives the
    entry, the second and the plan item they both name repeat it."""
    repo, story, (s1, s2, s3), kitchen = table_book(tmp_path)
    prose = [found('pr2', s2, kitchen, 'furniture', 'стіл з дуба', 'стояв стіл з дуба', same_as='pr1'),
             found('pr3', s3, kitchen, 'furniture', 'скрипучий стіл', 'стіл скрипів', same_as='pr1')]
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'furniture', 'дубовий стіл', 'дубовий стіл', source='plan'),
        *(prose[index - 1] for index in answer_order)])
    proposal = run.checkpoint['proposal']
    assert proposal['entries'] == [{
        'id': 'pe1', 'scene_id': s2.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'furniture',
        'text': 'стіл з дуба', 'quote': 'стояв стіл з дуба', 'source': 'prose', 'selected': True,
        'sources': [evidence(s2, 'стояв стіл з дуба'), evidence(s3, 'стіл скрипів'),
                    evidence(s1, 'дубовий стіл', 'plan')]}]
    assert (proposal['conflicts'], proposal['entries_repeats']) == ([], 2)


@pytest.mark.req('LOCATION-ENTRIES')
def test_publish_a_dropped_first_namer_names_nothing(tmp_path):
    """The earliest prose item naming the plan item is dropped (its quote is not in the prose): the next namer gives
    the entry and the plan item repeats it."""
    repo, story, (s1, s2, s3), kitchen = table_book(tmp_path)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'furniture', 'дубовий стіл', 'дубовий стіл', source='plan'),
        found('pr2', s2, kitchen, 'furniture', 'стіл з дуба', 'стіл з горіха', same_as='pr1'),
        found('pr3', s3, kitchen, 'furniture', 'скрипучий стіл', 'стіл скрипів', same_as='pr1')])
    proposal = run.checkpoint['proposal']
    assert proposal['entries'] == [{
        'id': 'pe1', 'scene_id': s3.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'furniture',
        'text': 'скрипучий стіл', 'quote': 'стіл скрипів', 'source': 'prose', 'selected': True,
        'sources': [evidence(s3, 'стіл скрипів'), evidence(s1, 'дубовий стіл', 'plan')]}]
    assert (proposal['conflicts'], proposal['entries_repeats'], proposal['entries_dropped']) == ([], 1, 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_accept_two_prose_confirmations_anchors_on_the_earliest_source(tmp_path):
    repo, story, (s1, s2, s3), kitchen = table_book(tmp_path)
    run = published(repo, story, [s1, s2, s3], [
        found('pr1', s1, kitchen, 'furniture', 'дубовий стіл', 'дубовий стіл', source='plan'),
        found('pr3', s3, kitchen, 'furniture', 'скрипучий стіл', 'стіл скрипів', same_as='pr1'),
        found('pr2', s2, kitchen, 'furniture', 'стіл з дуба', 'стояв стіл з дуба', same_as='pr1')])
    accept(repo, story, run, entries=['pe1'])
    (entry,) = card(repo, story, kitchen).entries
    assert (entry.text, entry.available_from_scene_id, entry.sources) == ('стіл з дуба', s1.id, [
        EntrySource(scene_id=s2.id, quote='стояв стіл з дуба', by='model'),
        EntrySource(scene_id=s3.id, quote='стіл скрипів', by='model'),
        EntrySource(scene_id=s1.id, quote='дубовий стіл', by='model', kind='plan')])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_conflict_no_scene_says_any_more_does_not_silence_the_found_one(tmp_path):
    """The second scene once said «плитка» against the author's «лінолеум» and does not now; the first one says it: the
    search proposes the conflict, and accepting it leaves only the new one."""
    repo, story, (s1, s2, s3), kitchen = kitchen_book(tmp_path, ['На кухні плитка на підлозі.', 'Тиша в домі.', 'Тиша.'])
    with repo.db.connection() as db:
        store._write(db, store.load_locations(db, story.id)[kitchen].model_copy(update={
            'entries': [LocationEntry(id='le_lino', aspect='floor', text='лінолеум', availability='timeless', origin='author')],
            'conflicts': [LocationConflict(id='lc_old', aspect='floor', entry_id='le_lino', text='плитка', quote='плитка',
                                           scene_id=s2.id, origin='memory', also=[])]}))
    repo.db.bump_generation()
    run = published(repo, story, [s1], [found('pr1', s1, kitchen, 'floor', 'плитка', 'плитка на підлозі')])
    assert [(row['id'], row['scene_id']) for row in run.checkpoint['proposal']['conflicts']] == [('pc1', s1.id)]
    result = accept(repo, story, run, conflicts=['pc1'])
    (conflict,) = card(repo, story, kitchen).conflicts
    assert (result['applied'], conflict.scene_id, conflict.origin, conflict.also) == (
        [item('conflict', id='pc1')], s1.id, 'model', [])


def add_places(repo, story, *paths):
    with repo.write_transaction() as db:
        return store.ensure_locations(db, story.id, paths)


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_found_entry_on_a_place_the_scene_is_not_in_is_dropped(tmp_path):
    """s1 is in «Двір»: its floor of the kitchen is dropped. s2 has no place and is not checked."""
    repo, story, (s1, s2, _), kitchen = kitchen_book(tmp_path, ['На кухні плитка.', 'На кухні сірі стіни.', 'Тиша.'])
    (yard,) = add_places(repo, story, ('Двір',))
    set_model_places(repo, s1.id, [yard])
    run = published(repo, story, [s1, s2], [found('pr1', s1, kitchen, 'floor', 'плитка', 'плитка'),
                                            found('pr2', s2, kitchen, 'walls', 'сірі', 'сірі стіни')])
    proposal = run.checkpoint['proposal']
    assert ([(row['scene_id'], row['aspect']) for row in proposal['entries']], proposal['entries_dropped']) == (
        [(s2.id, 'walls')], 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_place_the_proposal_offers_the_scene_allows_its_entry(tmp_path):
    """s1 is in «Двір» and is offered the new «Дім / Ґанок»: an entry on another room of «Дім» stays."""
    repo, story, (s1, _, _), kitchen = kitchen_book(tmp_path, ['У домі плитка.', 'Тиша.', 'Тиша.'])
    yard, _, hall = add_places(repo, story, ('Двір',), ('Дім',), ('Дім', 'Передпокій'))
    set_model_places(repo, s1.id, [yard])
    run = published(repo, story, [s1], [found('pr1', s1, hall, 'floor', 'плитка', 'плитка'),
                                        found('pr2', s1, kitchen, 'floor', 'плитка', 'плитка')],
                    locations=[{'ref': 'newloc1', 'path': 'Дім / Ґанок', 'existing': False}],
                    scene_locations={s1.id: [{'ref': 'newloc1', 'suggested': False}]})
    proposal = run.checkpoint['proposal']
    assert [row['places'][0]['path'] for row in proposal['locations']] == ['Дім / Ґанок']
    assert ([row['card_id'] for row in proposal['entries']], proposal['entries_dropped']) == ([hall], 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_offered_merged_place_allows_its_target_and_not_its_old_parent(tmp_path):
    """«Дім / Передпокій» is merged into «Двір»: a scene offered it is in «Двір», not in «Дім»."""
    repo, story, (s1, _, _), _ = kitchen_book(tmp_path, ['Тут плитка.', 'Тиша.', 'Тиша.'])
    yard, house, hall = add_places(repo, story, ('Двір',), ('Дім',), ('Дім', 'Передпокій'))
    with repo.write_transaction() as db:
        store.merge_location(db, story.id, hall, yard)
    run = published(repo, story, [s1], [found('pr1', s1, yard, 'floor', 'плитка', 'плитка'),
                                        found('pr2', s1, house, 'floor', 'плитка', 'плитка')],
                    locations=[{'ref': 'newloc1', 'path': 'Дім / Передпокій', 'existing': False}],
                    scene_locations={s1.id: [{'ref': 'newloc1', 'suggested': False}]})
    proposal = run.checkpoint['proposal']
    assert len(proposal['locations']) == 1
    assert ([row['card_id'] for row in proposal['entries']], proposal['entries_dropped']) == ([yard], 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_moved_after_the_proposal_gives_the_place_nothing(tmp_path):
    repo, story, (s1, s2, s3), kitchen, run = tile_and_linoleum(tmp_path)
    (yard,) = add_places(repo, story, ('Двір',))
    set_model_places(repo, s1.id, [yard])
    before = card(repo, story, kitchen)
    result = accept(repo, story, run, entries=['pe1'])
    assert (result['skipped'], card(repo, story, kitchen)) == (
        [{'item': item('entry', id='pe1'), 'reason': SKIP_ENTRY_CHANGED}], before)
