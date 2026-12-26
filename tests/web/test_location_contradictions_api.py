"""LOCATION-ENTRIES-S15: the author's decisions on two entries that contradict each other — marking a pair, choosing, joining,
dating the change, changing the choice — what the page is told of them and what editing and deleting do."""
import pytest

from storygen.location_entries import EntryGiven, EntrySource, LocationConflict, LocationEntry
from storygen.storage import locations as store
from tests.web.test_location_entries_api import (book, card_of, entry, lid, loaded, revision, seed, shown,
                                                 stored_cards, timeless)

GONE = "Суперечність уже розв'язано або видалено"
NOT_NOW = 'Ця дія із суперечністю вже недоступна; оновіть локації'


def said(id, text, scene, aspect='furniture', origin='memory'):
    return LocationEntry(id=id, aspect=aspect, text=text, availability='from_scene', available_from_scene_id=scene.id, origin=origin,
                         sources=[EntrySource(scene_id=scene.id, quote=text)])


class Room:
    """A kitchen of two scenes with the round table of a file (e001) and the narrow one of the second scene (n)."""

    def __init__(self, tmp_path, *more, first='Дім / Кухня', made=None):
        self.client, self.repo, self.story, self.s1, self.s2 = book(tmp_path, first=first, second=first)
        self.card = lid(self.story, *[part.strip() for part in first.split('/')])
        self.put(*(made or [timeless(1, 'furniture', 'круглий стіл', 'imported'), said('n', 'вузький стіл', self.s2)]), *more)

    def put(self, *entries, conflicts=(), card=None):
        seed(self.repo, self.story, card or self.card, entries, conflicts)

    def base(self, card=None):
        return f'/api/stories/{self.story.id}/locations/{card or self.card}/contradictions'

    def post(self, url, **body):
        return self.client.post(url, json={'expected_revision': revision(self.repo, self.story), **body})

    def mark(self, *ids, card=None):
        return self.post(self.base(card), entry_ids=list(ids))

    def act(self, action, record=0, card=None, **body):
        return self.post(f'{self.base(card)}/{self.records()[record]["id"]}/resolve', action=action, **body)

    def view(self, card=None):
        return card_of(self.client.get(f'/api/stories/{self.story.id}/locations').json(), card or self.card)

    def records(self):
        return self.view()['contradictions']

    def shown(self):
        return [[text for _, text in shown(self.repo, self.story, scene)] for scene in (self.s1, self.s2)]

    def refused(self, response):
        return response.status_code, response.json()['detail']


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_marked_pair_is_shown_with_its_actions_and_the_prose_ends_the_file(tmp_path):
    room = Room(tmp_path)
    assert room.shown() == [['круглий стіл'], ['круглий стіл', 'вузький стіл']]
    data = room.mark('e001', 'n').json()
    [record] = card_of(data, room.card)['contradictions']
    assert {key: value for key, value in record.items() if key != 'id'} == {
        'aspect': 'furniture', 'older_id': 'e001', 'newer_id': 'n', 'by': 'author', 'reason': '', 'decision': 'open',
        'carrier_id': None, 'merged_text': None, 'since_scene_id': room.s2.id, 'actions': ['choose', 'merge', 'since', 'both']}
    assert (room.shown(), data['story_revision']) == ([['круглий стіл'], ['вузький стіл']], room.story.revision + 1)
    assert [e['state'] for e in room.view()['entries']] == [
        {'gone': None, 'held': False, 'from_scene_id': None, 'until_scene_id': room.s2.id}, None]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('action,body,in_force,decision,carrier', [
    ('choose', {'entry_id': 'e001'}, [['круглий стіл']] * 2, 'chosen', 'e001'),
    ('choose', {'entry_id': 'n'}, [['вузький стіл']] * 2, 'chosen', 'n'),
    ('since', {}, [['круглий стіл'], ['вузький стіл']], 'since', 'n'),
    ('both', {}, [['круглий стіл'], ['круглий стіл', 'вузький стіл']], 'both', 'e001')])
def test_a_decision_holds_and_can_be_changed(tmp_path, action, body, in_force, decision, carrier):
    room = Room(tmp_path)
    room.mark('e001', 'n')
    assert room.act(action, **body).status_code == 200
    [record] = room.records()
    assert (room.shown(), record['decision'], record['carrier_id'], record['actions']) == (in_force, decision, carrier, ['open'])
    assert room.act('open').status_code == 200
    [record] = room.records()
    assert (room.shown(), record['decision'], record['carrier_id'], record['actions']) == (
        [['круглий стіл'], ['вузький стіл']], 'open', None, ['choose', 'merge', 'since', 'both'])
    assert [e.text for e in loaded(room.repo, room.story, room.card).entries] == ['круглий стіл', 'вузький стіл']


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_joined_text_rests_on_both_and_comes_back_after_a_change_of_mind(tmp_path):
    room = Room(tmp_path, made=[
        LocationEntry(id='e001', aspect='furniture', text='круглий стіл', availability='timeless', origin='imported',
                      given=EntryGiven(kind='file', name='план.md'))])
    room.put(*loaded(room.repo, room.story, room.card).entries, said('n', 'вузький стіл', room.s2))
    room.mark('e001', 'n')
    room.act('merge', text='два столи')
    old, new, joined = loaded(room.repo, room.story, room.card).entries
    assert (old.text, new.text, joined.text, joined.origin, joined.availability, joined.sources, joined.given) == (
        'круглий стіл', 'вузький стіл', 'два столи', 'author', 'timeless', new.sources, old.given)
    assert (room.shown(), room.records()[0]['carrier_id']) == ([['два столи']] * 2, joined.id)
    room.act('open')
    assert ([e['text'] for e in room.view()['entries']], room.records()[0]['merged_text']) == (
        ['круглий стіл', 'вузький стіл'], 'два столи')
    room.act('merge', text='стіл і столик')
    assert [(e.id, e.text) for e in loaded(room.repo, room.story, room.card).entries] == [
        ('e001', 'круглий стіл'), ('n', 'вузький стіл'), (joined.id, 'стіл і столик')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_last_choice_always_holds(tmp_path):
    room = Room(tmp_path, timeless(3, 'furniture', 'лава'))
    room.mark('e001', 'n'), room.mark('n', 'e003')
    room.act('choose', 0, entry_id='n')
    room.act('choose', 1, entry_id='e003')
    assert (room.shown(), [r['decision'] for r in room.records()]) == ([['лава']] * 2, ['chosen'])
    room.mark('e001', 'e003')   # refused: e001 is out
    room.act('open')
    room.act('choose', 1, entry_id='n')
    assert room.shown() == [['вузький стіл']] * 2
    room.act('open', 0)
    room.act('choose', 0, entry_id='e001')
    assert (room.shown(), [r.decision for r in loaded(room.repo, room.story, room.card).contradictions]) == (
        [['круглий стіл']] * 2, ['chosen', 'chosen'])


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('ids,status,detail', [
    (['e001', 'e001'], 400, 'Оберіть дві різні відомості'),
    (['e001', 'e009'], 404, 'Відомість не знайдено'),
    (['e001', 'w'], 400, 'Суперечити можуть дві відомості одного аспекту, крім підлоги, стін, стелі й загального'),
    (['f1', 'f2'], 400, 'Суперечити можуть дві відомості одного аспекту, крім підлоги, стін, стелі й загального'),
    (['g1', 'g2'], 400, 'Суперечити можуть дві відомості одного аспекту, крім підлоги, стін, стелі й загального'),
    (['e001', 't'], 400, 'Відомість починається зі сцени в кошику'),
    (['e001', 'n'], 409, NOT_NOW)])
def test_a_pair_that_cannot_contradict_is_refused(tmp_path, ids, status, detail):
    room = Room(tmp_path)
    gone = LocationEntry(id='t', aspect='furniture', text='шафа', availability='from_scene', available_from_scene_id='sc_gone', origin='author')
    make = lambda id, aspect, text: LocationEntry(id=id, aspect=aspect, text=text, availability='timeless', origin='author')
    room.put(*loaded(room.repo, room.story, room.card).entries, gone, make('w', 'windows', 'два вікна'), make('f1', 'floor', 'плитка'),
             said('f2', 'дошки', room.s2, 'floor'), make('g1', 'general', 'тісно'), make('g2', 'general', 'просторо'))
    room.mark('e001', 'n')
    before = revision(room.repo, room.story), stored_cards(room.repo, room.story)
    assert room.refused(room.mark(*ids)) == (status, detail)
    assert (revision(room.repo, room.story), stored_cards(room.repo, room.story)) == before


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('first,action,body,status,detail', [
    ('since', 'choose', {'entry_id': 'n'}, 409, NOT_NOW),   # decided in another tab
    ('open', 'open', {}, 409, NOT_NOW),
    ('open', 'choose', {'entry_id': 'e009'}, 404, 'Відомість не знайдено'),
    ('open', 'choose', {}, 404, 'Відомість не знайдено'),
    ('open', 'merge', {'text': ' '}, 400, 'Порожня відомість')])
def test_a_decision_that_cannot_be_taken_writes_nothing(tmp_path, first, action, body, status, detail):
    room = Room(tmp_path)
    room.mark('e001', 'n')
    room.act(first)
    before = revision(room.repo, room.story), stored_cards(room.repo, room.story)
    assert room.refused(room.act(action, **body)) == (status, detail)
    assert (revision(room.repo, room.story), stored_cards(room.repo, room.story)) == before
    assert room.refused(room.post(f'{room.base()}/ct_no/resolve', action='open')) == (404, GONE)


@pytest.mark.req('LOCATION-ENTRIES')
def test_two_entries_of_one_scene_have_no_change_to_date(tmp_path):
    room = Room(tmp_path)
    room.put(said('a', 'круглий стіл', room.s2), said('b', 'вузький стіл', room.s2))
    room.mark('a', 'b')
    assert room.records()[0]['actions'] == ['choose', 'merge', 'both']
    assert room.refused(room.act('since')) == (409, NOT_NOW)


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_pair_let_be_is_asked_about_again(tmp_path):
    room = Room(tmp_path)
    room.mark('e001', 'n')
    room.act('both')
    assert room.mark('n', 'e001').status_code == 200
    assert [(r['decision'], r['by']) for r in room.records()] == [('open', 'author')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_full_card_takes_no_joined_text(tmp_path):
    room = Room(tmp_path, *[timeless(n, 'furniture', f'річ {n}') for n in range(3, 201)])
    room.mark('e001', 'n')
    assert room.refused(room.act('merge', text='два столи')) == (400, 'У картці вже 200 відомостей')


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_pair_on_two_merged_cards_is_decided_from_either_and_sleeps_after_a_split(tmp_path):
    room = Room(tmp_path, first='Кухня')
    with room.repo.db.connection() as db:
        [other] = store.ensure_locations(db, room.story.id, [('Кухонька',)])
    room.put(timeless(1, 'furniture', 'круглий стіл', 'imported'))
    room.put(said('n', 'вузький стіл', room.s2), card=other)
    room.post(f'/api/stories/{room.story.id}/locations/{other}/merge', into=room.card)
    room.mark('n', 'e001')   # the record lies with `n`, on the merged card
    [record] = room.view(other)['contradictions']
    response = room.post(f'{room.base()}/{record["id"]}/resolve', action='choose', entry_id='n')
    assert (response.status_code, room.shown()) == (200, [['вузький стіл']] * 2)
    room.post(f'/api/stories/{room.story.id}/locations/{other}/split')
    assert (room.shown(), room.view(other)['contradictions']) == ([['круглий стіл']] * 2, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_deleting_the_text_not_chosen_changes_nothing_in_force(tmp_path):
    room = Room(tmp_path, timeless(3, 'furniture', 'лава', 'imported'))
    room.mark('e001', 'n'), room.mark('n', 'e003')
    room.act('choose', 0, entry_id='e001')
    room.act('open', 0)
    room.act('choose', 0, entry_id='n')      # n took out the round table and holds from the start
    room.act('choose', 1, entry_id='e003')   # the bench took out n
    before = room.shown()
    data = room.client.request('DELETE', entry(room.story, room.card, 'n'), json={'expected_revision': revision(room.repo, room.story)})
    assert (before, data.status_code, data.json()['dependent_scene_ids'], room.shown()) == ([['лава']] * 2, 200, [], [['лава']] * 2)
    [record] = loaded(room.repo, room.story, room.card).contradictions
    assert (record.entry_ids, record.decision, record.chosen_id) == (['e003', 'e001'], 'chosen', 'e003')


@pytest.mark.req('LOCATION-ENTRIES')
def test_deleting_the_earlier_text_leaves_the_chosen_one_its_start(tmp_path):
    room = Room(tmp_path)
    room.mark('e001', 'n')
    room.act('choose', entry_id='n')
    room.client.request('DELETE', entry(room.story, room.card, 'e001'), json={'expected_revision': revision(room.repo, room.story)})
    card = loaded(room.repo, room.story, room.card)
    assert ([(e.id, e.availability, e.origin) for e in card.entries], card.contradictions, room.shown()) == (
        [('n', 'timeless', 'author')], [], [['вузький стіл']] * 2)


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision,aspect,text,left', [
    ('open', 'furniture', 'низький стіл', []), ('since', 'furniture', 'низький стіл', ['since']),
    ('open', 'furniture', 'Вузький стіл.', ['open']), ('since', 'appliances', 'вузький стіл', [])])
def test_an_edit_takes_off_what_it_makes_pointless(tmp_path, decision, aspect, text, left):
    room = Room(tmp_path)
    room.mark('e001', 'n')
    room.act(decision)
    response = room.client.put(entry(room.story, room.card, 'n'), json={
        'aspect': aspect, 'text': text, 'availability': 'from_scene', 'available_from_scene_id': room.s2.id,
        'expected_revision': revision(room.repo, room.story)})
    assert (response.status_code, [r.decision for r in loaded(room.repo, room.story, room.card).contradictions]) == (200, left)


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_floor_conflict_can_be_decided_again(tmp_path):
    room = Room(tmp_path)
    room.put(timeless(1, 'floor', 'плитка'), conflicts=[
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='дошки', quote='дошки', scene_id=room.s2.id, origin='memory')])
    url = f'/api/stories/{room.story.id}/locations/{room.card}/conflicts/c1/resolve'
    assert room.post(url, action='keep').status_code == 200
    assert room.shown() == [['плитка']] * 2
    room.act('open')
    assert (room.shown(), room.records()[0]['actions'], [(e['text'], e['state']['held']) for e in room.view()['entries'] if e['state']]) == (
        [['плитка']] * 2, ['choose', 'merge', 'since'], [('дошки', True)])
    room.act('since')
    assert room.shown() == [['плитка'], ['дошки']]


@pytest.mark.req('LOCATION-ENTRIES')
def test_another_open_floor_follows_what_is_in_force_at_its_scene(tmp_path):
    room = Room(tmp_path)
    say = lambda id, text, scene: LocationConflict(id=id, aspect='floor', entry_id='e001', text=text, quote=text, scene_id=scene.id, origin='memory')
    room.put(timeless(1, 'floor', 'плитка', 'imported'), conflicts=[
        say('c1', 'дошки', room.s2), say('c2', 'килим', room.s2), say('c3', 'камінь', room.s1), say('c4', 'Дошки.', room.s1)])
    room.post(f'/api/stories/{room.story.id}/locations/{room.card}/conflicts/c1/resolve', action='from_scene')
    card = loaded(room.repo, room.story, room.card)
    assert [(c.id, c.entry_id) for c in card.conflicts] == [('c2', card.entries[1].id), ('c3', 'e001'), ('c4', 'e001')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_common_text_of_merged_cards_takes_the_open_contradiction_off(tmp_path):
    room = Room(tmp_path, first='Кухня')
    with room.repo.db.connection() as db:
        [other] = store.ensure_locations(db, room.story.id, [('Кухонька',)])
    room.put(timeless(1, 'floor', 'плитка'), conflicts=[
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='дошки', quote='дошки', scene_id=room.s2.id, origin='memory')])
    room.put(timeless(5, 'floor', 'килим'), card=other)
    room.post(f'/api/stories/{room.story.id}/locations/{other}/merge', into=room.card)
    room.post(f'/api/stories/{room.story.id}/locations/{room.card}/conflicts/c1/resolve', action='keep')
    room.act('open')
    response = room.post(f'/api/stories/{room.story.id}/locations/{room.card}/disagreements/floor/settle', text='мармур')
    assert (response.status_code, loaded(room.repo, room.story, room.card).contradictions) == (200, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_deleting_the_text_not_chosen_keeps_the_same_text_of_a_merged_card_out(tmp_path):
    room = Room(tmp_path, first='Кухня')
    with room.repo.db.connection() as db:
        [other] = store.ensure_locations(db, room.story.id, [('Кухонька',)])
    room.put(timeless(5, 'furniture', 'Круглий стіл.'), card=other)
    room.post(f'/api/stories/{room.story.id}/locations/{other}/merge', into=room.card)
    room.mark('e001', 'n')
    room.act('choose', entry_id='n')
    room.client.request('DELETE', entry(room.story, room.card, 'e001'), json={'expected_revision': revision(room.repo, room.story)})
    assert (room.shown(), [r.entry_ids for r in loaded(room.repo, room.story, room.card).contradictions]) == (
        [['вузький стіл']] * 2, [['e005', 'n']])
