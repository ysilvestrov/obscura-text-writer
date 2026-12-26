"""LOCATION-ENTRIES (spec 2, 6): the entries API of a location card — add, edit, delete under the story revision, the
400/404/409 refusals that write nothing, and the card view (`entries`, `conflicts`, `disagreements`)."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.context import build_context
from storygen.generation.models import StyleProfile
from storygen.location_entries import EntryGiven, EntrySource, LocationConflict, LocationEntry
from storygen.location_setting import SettingItem, apply_setting
from storygen.locations import location_id, normalize
from storygen.storage import locations as store
from storygen.web.app import create_app
from tests.generation.test_location_context import role, section, with_brief


def book(tmp_path, first='Дім / Кухня', second='Ліс'):
    """Story with scene s1 «Ранок» (with a brief head) in `first` and scene s2 «Вечір» in `second`."""
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Пристань'))
    cards = [{'schema_version': 2, 'id': 'j', 'name': 'Юлія', 'entries': []}]
    ref = repo.save_version(story.id, None, 'character_cards', json.dumps(cards, ensure_ascii=False), [])
    repo.publish_story_material(story.id, 'characters_version_id', ref.id, repo.get_story(story.id).revision)
    style = repo.save_version(story.id, None, 'style', StyleProfile().model_dump_json(), [])
    repo.publish_story_material(story.id, 'style_version_id', style.id, repo.get_story(story.id).revision)
    s1 = repo.create_scene(story.id, SceneCreate(title='Ранок', beats=f'Хто бере участь: Юлія\nЛокація: {first}\nЮлія чекає.',
                                                 character_ids=['j']))
    s2 = repo.create_scene(story.id, SceneCreate(title='Вечір', beats=f'Локація: {second}', character_ids=[]))
    s1 = with_brief(repo, story, s1)
    return TestClient(app, base_url='http://127.0.0.1'), repo, repo.get_story(story.id), s1, repo.get_scene(s2.id)


def lid(story, *parts):
    return location_id(story.id, normalize(parts))


def entries(story, card):
    return f'/api/stories/{story.id}/locations/{card}/entries'


def entry(story, card, eid):
    return f'{entries(story, card)}/{eid}'


def revision(repo, story):
    return repo.get_story(story.id).revision


def card_of(data, card):
    return next(c for c in data['locations'] if c['id'] == card)


def entry_rows_of(data, card):
    return [(e['aspect'], e['text'], e['availability'], e['available_from_scene_id'], e['origin'])
            for e in card_of(data, card)['entries']]


def decided_rows(data, card):
    """(text, origin, own start, why it is out, the start the decision gives it) of every entry of the card."""
    return [(e['text'], e['origin'], e['available_from_scene_id'], (e['state'] or {}).get('gone'),
             (e['state'] or {}).get('from_scene_id')) for e in card_of(data, card)['entries']]


def seed(repo, story, card, made, conflicts=()):
    """Writes entries (and conflicts) onto a card directly, as an import or a model run would."""
    with repo.db.connection() as db:
        stored = store.load_locations(db, story.id)[card]
        store._write(db, stored.model_copy(update={'entries': list(made), 'conflicts': list(conflicts)}))
    repo.db.bump_generation()


def timeless(n, aspect='furniture', text=None, origin='author', sources=()):
    return LocationEntry(id=f'e{n:03d}', aspect=aspect, text=text or f'річ {n}', availability='timeless',
                         origin=origin, sources=list(sources))


def stored_cards(repo, story):
    with repo.db.connection() as db:
        return dict(db.execute('SELECT id, payload FROM story_locations WHERE story_id=?', (story.id,)).fetchall())


def brief_section(repo, scene):
    return section(build_context(repo, scene.id, 'brief', role()).user_text).split('\n')


@pytest.mark.req('LOCATION-ENTRIES')
def test_add_edit_delete_entry_moves_the_revision_and_lists_dependents(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen, rev = lid(story, 'Дім', 'Кухня'), story.revision
    r = client.post(entries(story, kitchen), json={'aspect': 'floor', 'text': ' плитка ', 'availability': 'timeless',
                                                   'expected_revision': rev}).json()
    assert entry_rows_of(r, kitchen) == [('floor', 'плитка', 'timeless', None, 'author')]
    assert (r['dependent_scene_ids'], r['story_revision']) == ([s1.id], rev + 1)
    eid = card_of(r, kitchen)['entries'][0]['id']
    assert re.fullmatch('le_[0-9a-f]{24}', eid)
    r = client.put(entry(story, kitchen, eid), json={'aspect': 'floor', 'text': 'плитка', 'availability': 'timeless',
                                                     'expected_revision': rev + 1}).json()
    assert (r['dependent_scene_ids'], r['story_revision']) == ([], rev + 2)
    r = client.put(entry(story, kitchen, eid), json={'aspect': 'floor', 'text': 'лінолеум', 'availability': 'from_scene',
                                                     'available_from_scene_id': s1.id, 'expected_revision': rev + 2}).json()
    assert card_of(r, kitchen)['entries'] == [{'id': eid, 'aspect': 'floor', 'text': 'лінолеум', 'availability': 'from_scene',
                                              'available_from_scene_id': s1.id, 'origin': 'author', 'waiting_scene_ids': [],
                                              'anchor_trashed': False, 'given': [], 'sources': [], 'state': None}]
    assert (r['dependent_scene_ids'], r['story_revision']) == ([s1.id], rev + 3)
    r = client.request('DELETE', entry(story, kitchen, eid), json={'expected_revision': rev + 3}).json()
    assert (entry_rows_of(r, kitchen), r['dependent_scene_ids'], r['story_revision']) == ([], [s1.id], rev + 4)


@pytest.mark.req('LOCATION-ENTRIES')
def test_entry_on_a_place_no_scene_shows_lists_no_dependents(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    forest = lid(story, 'Ліс')  # s2 holds it, but has no brief
    r = client.post(entries(story, forest), json={'aspect': 'general', 'text': 'сосни', 'availability': 'timeless',
                                                  'expected_revision': story.revision}).json()
    assert (entry_rows_of(r, forest), r['dependent_scene_ids']) == ([('general', 'сосни', 'timeless', None, 'author')], [])


def post_case(body):
    """A POST on the kitchen card with the given body fields."""
    return lambda client, repo, story, s1, s2: ('POST', entries(story, lid(story, 'Дім', 'Кухня')),
                                                {'aspect': 'floor', 'text': 'плитка', 'availability': 'timeless', **body})


def trashed_anchor(client, repo, story, s1, s2):
    repo.set_scene_trashed(story.id, s2.id, s2.revision, False)
    return post_case({'availability': 'from_scene', 'available_from_scene_id': s2.id})(client, repo, story, s1, s2)


def foreign_anchor(client, repo, story, s1, s2):
    other = repo.create_story(StoryCreate(title='Інший'))
    scene = repo.create_scene(other.id, SceneCreate(title='Чужа', beats='', character_ids=[]))
    return post_case({'availability': 'from_scene', 'available_from_scene_id': scene.id})(client, repo, story, s1, s2)


def full_card(client, repo, story, s1, s2):
    seed(repo, story, lid(story, 'Дім', 'Кухня'), [timeless(n) for n in range(200)])
    return post_case({})(client, repo, story, s1, s2)


def merged_card(client, repo, story, s1, s2):
    kitchen, forest = lid(story, 'Дім', 'Кухня'), lid(story, 'Ліс')
    assert client.post(f'/api/stories/{story.id}/locations/{kitchen}/merge',
                       json={'into': forest, 'expected_revision': story.revision}).status_code == 200
    return post_case({})(client, repo, story, s1, s2)


def edit_with_newline(client, repo, story, s1, s2):
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1)])
    return ('PUT', entry(story, kitchen, 'e001'), {'aspect': 'furniture', 'text': 'стіл\nстілець', 'availability': 'timeless'})


def from_scene(n, aspect, text, scene):
    return LocationEntry(id=f'e{n:03d}', aspect=aspect, text=text, availability='from_scene',
                         available_from_scene_id=scene.id, origin='author')


def to_card(story, kitchen):
    return entries(story, kitchen)


def to_entry(eid):
    return lambda story, kitchen: entry(story, kitchen, eid)


def on_kitchen(made, method, url, body):
    """Seeds the kitchen card with made(s1, s2) and sends body(s1, s2) to url(story, kitchen)."""
    def build(client, repo, story, s1, s2):
        kitchen = lid(story, 'Дім', 'Кухня')
        seed(repo, story, kitchen, made(s1, s2))
        return method, url(story, kitchen), body(s1, s2)
    return build


def floor_body(text):
    """A timeless floor entry body."""
    return lambda s1, s2: {'aspect': 'floor', 'text': text, 'availability': 'timeless'}


def floor_from(text, pick):
    return lambda s1, s2: {'aspect': 'floor', 'text': text, 'availability': 'from_scene',
                           'available_from_scene_id': pick(s1, s2).id}


def first(s1, s2):
    return s1


def second(s1, s2):
    return s2


SAME_START = 'Для цього аспекту вже є відомість із тим самим початком; змініть її'
REPEAT = 'Така відомість уже є'


ERRORS = {
    'single_add_timeless': (on_kitchen(lambda s1, s2: [timeless(1, 'floor', 'плитка')], 'POST', to_card,
                                       floor_body('паркет')), SAME_START),
    'single_add_from_scene': (on_kitchen(lambda s1, s2: [from_scene(1, 'floor', 'плитка', s1)], 'POST', to_card,
                                         floor_from('паркет', first)), SAME_START),
    'single_edit_timeless': (on_kitchen(lambda s1, s2: [timeless(1, 'floor', 'плитка'), timeless(2, 'furniture', 'стіл')],
                                        'PUT', to_entry('e002'), floor_body('паркет')), SAME_START),
    'single_edit_from_scene': (on_kitchen(lambda s1, s2: [from_scene(1, 'floor', 'плитка', s1), timeless(2, 'floor', 'бетон')],
                                          'PUT', to_entry('e002'), floor_from('паркет', first)), SAME_START),
    'repeat_add_timeless': (on_kitchen(lambda s1, s2: [timeless(1, 'furniture', 'Старий «стіл».')], 'POST', to_card,
                                       lambda s1, s2: {'aspect': 'furniture', 'text': 'старий стіл', 'availability': 'timeless'}),
                            REPEAT),
    'repeat_add_from_scene': (on_kitchen(lambda s1, s2: [from_scene(1, 'furniture', 'стіл', s2)], 'POST', to_card,
                                         lambda s1, s2: {'aspect': 'furniture', 'text': 'Стіл', 'availability': 'from_scene',
                                                         'available_from_scene_id': s2.id}), REPEAT),
    'repeat_edit': (on_kitchen(lambda s1, s2: [timeless(1, 'furniture', 'стіл'), timeless(2, 'furniture', 'шафа')], 'PUT',
                               to_entry('e002'),
                               lambda s1, s2: {'aspect': 'furniture', 'text': 'стіл', 'availability': 'timeless'}), REPEAT),
    'repeat_edit_single': (on_kitchen(lambda s1, s2: [timeless(1, 'floor', 'плитка'), timeless(2, 'furniture', 'шафа')],
                                      'PUT', to_entry('e002'), floor_body('Плитка.')), REPEAT),
    'unknown_aspect': (post_case({'aspect': 'roof'}), 'Невідомий аспект'),
    'blank': (post_case({'text': '  '}), 'Порожня відомість'),
    'newline': (post_case({'text': 'a\nb'}), 'Відомість — один рядок'),
    'carriage_return': (post_case({'text': 'a\rb'}), 'Відомість — один рядок'),
    'floor_301': (post_case({'text': 'x' * 301}), 'Відомість задовга'),
    'general_2001': (post_case({'aspect': 'general', 'text': 'x' * 2001}), 'Відомість задовга'),
    'trashed_anchor': (trashed_anchor, 'Сцена недоступна'),
    'foreign_anchor': (foreign_anchor, 'Сцена недоступна'),
    'missing_anchor': (post_case({'availability': 'from_scene'}), 'Сцена недоступна'),
    'unknown_anchor': (post_case({'availability': 'from_scene', 'available_from_scene_id': 'sc_missing'}), 'Сцена недоступна'),
    'entry_201': (full_card, 'У картці вже 200 відомостей'),
    'merged_card': (merged_card, 'Картку злито'),
    'edit_newline': (edit_with_newline, 'Відомість — один рядок'),
}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('case', list(ERRORS))
def test_entry_errors_write_nothing(tmp_path, case):
    client, repo, story, s1, s2 = book(tmp_path)
    build, detail = ERRORS[case]
    method, url, body = build(client, repo, story, s1, s2)
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.request(method, url, json={**body, 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        400, {'detail': detail}, rev, before)


ALLOWED = {
    # A single-valued aspect with another start is a renovation; another text or another aspect is not a repeat.
    'single_add_other_start': (
        on_kitchen(lambda s1, s2: [from_scene(1, 'floor', 'плитка', s1)], 'POST', to_card, floor_body('паркет')),
        lambda s1, s2: [('floor', 'паркет', 'timeless', None, 'author'), ('floor', 'плитка', 'from_scene', s1.id, 'author')]),
    'single_add_later_scene': (
        on_kitchen(lambda s1, s2: [from_scene(1, 'floor', 'плитка', s1)], 'POST', to_card, floor_from('паркет', second)),
        lambda s1, s2: [('floor', 'плитка', 'from_scene', s1.id, 'author'), ('floor', 'паркет', 'from_scene', s2.id, 'author')]),
    'single_edit_other_start': (
        on_kitchen(lambda s1, s2: [from_scene(1, 'floor', 'плитка', s1), timeless(2, 'floor', 'бетон')],
                   'PUT', to_entry('e002'), floor_from('паркет', second)),
        lambda s1, s2: [('floor', 'плитка', 'from_scene', s1.id, 'author'), ('floor', 'паркет', 'from_scene', s2.id, 'author')]),
    'repeat_text_other_start': (
        on_kitchen(lambda s1, s2: [timeless(1, 'furniture', 'стіл')], 'POST', to_card,
                   lambda s1, s2: {'aspect': 'furniture', 'text': 'стіл', 'availability': 'from_scene',
                                   'available_from_scene_id': s1.id}),
        lambda s1, s2: [('furniture', 'стіл', 'timeless', None, 'author'), ('furniture', 'стіл', 'from_scene', s1.id, 'author')]),
    'same_text_other_aspect': (
        on_kitchen(lambda s1, s2: [timeless(1, 'floor', 'плитка')], 'POST', to_card,
                   lambda s1, s2: {'aspect': 'walls', 'text': 'плитка', 'availability': 'timeless'}),
        lambda s1, s2: [('floor', 'плитка', 'timeless', None, 'author'), ('walls', 'плитка', 'timeless', None, 'author')]),
    'other_text_same_start': (
        on_kitchen(lambda s1, s2: [timeless(1, 'furniture', 'стіл')], 'POST', to_card,
                   lambda s1, s2: {'aspect': 'furniture', 'text': 'шафа', 'availability': 'timeless'}),
        lambda s1, s2: [('furniture', 'стіл', 'timeless', None, 'author'), ('furniture', 'шафа', 'timeless', None, 'author')]),
}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('case', list(ALLOWED))
def test_entry_with_another_start_text_or_aspect_is_accepted(tmp_path, case):
    client, repo, story, s1, s2 = book(tmp_path)
    build, rows = ALLOWED[case]
    method, url, body = build(client, repo, story, s1, s2)
    rev = revision(repo, story)
    response = client.request(method, url, json={**body, 'expected_revision': rev})
    assert (response.status_code, entry_rows_of(response.json(), lid(story, 'Дім', 'Кухня')),
            response.json()['story_revision']) == (200, rows(s1, s2), rev + 1)


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('method,url,body', [
    pytest.param('POST', lambda story: entries(story, 'loc_missing'),
                 {'aspect': 'floor', 'text': 'плитка', 'availability': 'timeless'}, id='POST'),
    pytest.param('PUT', lambda story: entry(story, 'loc_missing', 'e001'),
                 {'aspect': 'floor', 'text': 'плитка', 'availability': 'timeless'}, id='PUT'),
    pytest.param('DELETE', lambda story: entry(story, 'loc_missing', 'e001'), {}, id='DELETE'),
])
def test_unknown_card_is_404(tmp_path, method, url, body):
    client, repo, story, s1, s2 = book(tmp_path)
    seed(repo, story, lid(story, 'Дім', 'Кухня'), [timeless(1)])
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.request(method, url(story), json={**body, 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        404, {'detail': 'Невідома локація'}, rev, before)


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('aspect,text,count', [
    pytest.param('floor', 'x' * 300, 0, id='floor_300'),
    pytest.param('general', 'x' * 2000, 0, id='general_2000'),
    pytest.param('furniture', 'стіл', 199, id='entry_200'),
])
def test_entry_at_the_limits_is_accepted(tmp_path, aspect, text, count):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(n, 'general') for n in range(count)])
    r = client.post(entries(story, kitchen), json={'aspect': aspect, 'text': text, 'availability': 'timeless',
                                                   'expected_revision': story.revision})
    assert (r.status_code, len(card_of(r.json(), kitchen)['entries']), r.json()['story_revision']) == (
        200, count + 1, story.revision + 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_timeless_entry_drops_a_sent_scene(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    r = client.post(entries(story, kitchen), json={'aspect': 'walls', 'text': 'сірі', 'availability': 'timeless',
                                                   'available_from_scene_id': s1.id, 'expected_revision': story.revision})
    assert entry_rows_of(r.json(), kitchen) == [('walls', 'сірі', 'timeless', None, 'author')]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('method,url,body', [
    pytest.param('POST', lambda story, card: entries(story, card), {'aspect': 'floor', 'text': 'плитка', 'availability': 'timeless'}, id='POST'),
    pytest.param('PUT', lambda story, card: entry(story, card, 'e001'), {'aspect': 'floor', 'text': 'плитка', 'availability': 'timeless'}, id='PUT'),
    pytest.param('DELETE', lambda story, card: entry(story, card, 'e001'), {}, id='DELETE'),
])
def test_stale_revision_is_409(tmp_path, method, url, body):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1)])
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.request(method, url(story, kitchen), json={**body, 'expected_revision': rev - 1})
    assert (response.status_code, response.json()['detail'], revision(repo, story), stored_cards(repo, story)) == (
        409, 'Твір уже змінено. Оновіть локації; зміну не збережено.', rev, before)


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('method,body', [
    pytest.param('PUT', {'aspect': 'floor', 'text': 'плитка', 'availability': 'timeless'}, id='PUT'),
    pytest.param('DELETE', {}, id='DELETE'),
])
def test_unknown_entry_is_404(tmp_path, method, body):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1)])
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.request(method, entry(story, kitchen, 'le_missing'), json={**body, 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        404, {'detail': 'Відомість не знайдено'}, rev, before)


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('origin,sources', [
    pytest.param('imported', [], id='imported'),
    pytest.param('model', [EntrySource(scene_id='sc_1', quote='Плитка блищала.')], id='model'),
])
def test_author_edit_of_an_imported_entry_keeps_id_and_marks_author(tmp_path, origin, sources):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(7, 'floor', 'плитка', origin, sources)])
    client.put(entry(story, kitchen, 'e007'), json={'aspect': 'floor', 'text': 'лінолеум', 'availability': 'timeless',
                                                    'expected_revision': story.revision})
    with repo.db.connection() as db:
        e = store.load_locations(db, story.id)[kitchen].entries[0]
    assert (e.id, e.origin, e.text, e.sources) == ('e007', 'author', 'лінолеум', sources)


@pytest.mark.req('LOCATION-ENTRIES')
def test_view_shows_merge_disagreement_on_the_target_and_scene_sees_the_target(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path, first='Кухня', second='Кухонька')
    target, other = lid(story, 'Кухня'), lid(story, 'Кухонька')
    rev = client.post(entries(story, target), json={'aspect': 'floor', 'text': 'плитка', 'availability': 'timeless',
                                                    'expected_revision': story.revision}).json()['story_revision']
    rev = client.post(entries(story, other), json={'aspect': 'floor', 'text': 'лінолеум', 'availability': 'timeless',
                                                   'expected_revision': rev}).json()['story_revision']
    data = client.post(f'/api/stories/{story.id}/locations/{other}/merge', json={'into': target, 'expected_revision': rev}).json()
    ids = {id: card_of(data, id)['entries'][0]['id'] for id in (target, other)}
    assert (card_of(data, target)['disagreements'], card_of(data, other)['disagreements']) == ([
        {'aspect': 'floor', 'current_entry_id': ids[target],
         'options': [{'entry_id': ids[target], 'card_id': target, 'text': 'плитка', 'start_scene_id': None},
                     {'entry_id': ids[other], 'card_id': other, 'text': 'лінолеум', 'start_scene_id': None}],
         'both_start_scene_id': None}], [])
    assert brief_section(repo, s1) == ['— Кухня', '  · покриття: плитка']


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_disagreement_lists_a_repeated_text_once_and_names_no_current_entry_when_scenes_get_none(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path, first='Кухня', second='Кухонька')
    target, other = lid(story, 'Кухня'), lid(story, 'Кухонька')
    late = LocationEntry(id='e002', aspect='floor', text='лінолеум', availability='from_scene', available_from_scene_id=s2.id,
                         origin='author')
    seed(repo, story, other, [timeless(1, 'floor', 'плитка'), late])
    seed(repo, story, target, [LocationEntry(id='e003', aspect='floor', text='Плитка.', availability='from_scene',
                                             available_from_scene_id=s1.id, origin='author'), late.model_copy(update={'id': 'e004'})])
    data = client.post(f'/api/stories/{story.id}/locations/{other}/merge', json={'into': target, 'expected_revision': story.revision}).json()
    assert card_of(data, target)['disagreements'] == []   # the same texts on both cards
    seed(repo, story, target, [LocationEntry(id='e003', aspect='floor', text='дошки', availability='from_scene',
                                             available_from_scene_id=s2.id, origin='author')])
    shown = lambda: [(d['current_entry_id'], [o['text'] for o in d['options']])
                     for d in card_of(client.get(f'/api/stories/{story.id}/locations').json(), target)['disagreements']]
    assert shown() == [('e003', ['дошки', 'плитка', 'лінолеум'])]
    seed(repo, story, target, [])
    seed(repo, story, other, [])
    assert shown() == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_entry_shows_its_active_scenes_in_book_order(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    said = [EntrySource(scene_id=s2.id, quote='Стіл хитався.', kind='plan'), EntrySource(scene_id='sc_gone', quote='стіл'),
            EntrySource(scene_id=s1.id, quote='Стіл рипнув.')]
    seed(repo, story, kitchen, [timeless(1, text='стіл', origin='memory', sources=said)])
    sources = lambda: [(s['scene_id'], s['scene_title'], s['position'], s['quote'], s['kind'])
                       for s in card_of(client.get(f'/api/stories/{story.id}/locations').json(), kitchen)['entries'][0]['sources']]
    second = (s2.id, s2.title, s2.position, 'Стіл хитався.', 'plan')
    assert sources() == [(s1.id, s1.title, s1.position, 'Стіл рипнув.', 'prose'), second]
    repo.set_scene_trashed(story.id, s1.id, repo.get_scene(s1.id).revision, False)
    assert sources() == [(s2.id, s2.title, 0, 'Стіл хитався.', 'plan')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_entry_with_trashed_anchor_is_marked_and_listed_last_in_its_aspect(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    rev = story.revision
    for availability, scene, text in (('from_scene', s2.id, 'лінолеум'), ('timeless', None, 'плитка')):
        rev = client.post(entries(story, kitchen), json={'aspect': 'floor', 'text': text, 'availability': availability,
                                                         'available_from_scene_id': scene, 'expected_revision': rev}).json()['story_revision']
    repo.set_scene_trashed(story.id, s2.id, repo.get_scene(s2.id).revision, False)
    rows = card_of(client.get(f'/api/stories/{story.id}/locations').json(), kitchen)['entries']
    assert [(e['text'], e['anchor_trashed']) for e in rows] == [('плитка', False), ('лінолеум', True)]


@pytest.mark.req('LOCATION-ENTRIES')
def test_view_lists_entries_by_aspect_then_anchor(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    rev = story.revision
    for aspect, text, availability, scene in (
            ('general', 'тісно', 'timeless', None), ('floor', 'лінолеум', 'from_scene', s2.id),
            ('floor', 'дошки', 'from_scene', s1.id), ('layout', 'вузька', 'timeless', None), ('floor', 'плитка', 'timeless', None)):
        rev = client.post(entries(story, kitchen), json={
            'aspect': aspect, 'text': text, 'availability': availability,
            'available_from_scene_id': scene, 'expected_revision': rev}).json()['story_revision']
    rows = card_of(client.get(f'/api/stories/{story.id}/locations').json(), kitchen)['entries']
    assert [(e['aspect'], e['text']) for e in rows] == [
        ('layout', 'вузька'), ('floor', 'плитка'), ('floor', 'дошки'), ('floor', 'лінолеум'), ('general', 'тісно')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_view_shows_only_open_conflicts(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='покриття підлоги: лінолеум',
                         origin='imported'),
        LocationConflict(id='c2', aspect='floor', entry_id='e001', text='дошки', quote='дошки', scene_id=s1.id,
                         origin='model', status='kept')])
    data = client.get(f'/api/stories/{story.id}/locations').json()
    assert card_of(data, kitchen)['conflicts'] == [{'id': 'c1', 'aspect': 'floor', 'entry_id': 'e001', 'text': 'лінолеум',
                                                    'quote': 'покриття підлоги: лінолеум', 'origin': 'imported',
                                                    'scene_id': None, 'scene_title': None, 'waiting_scene_ids': [], 'given': [], 'sources': [],
                                                    'actions': ['keep', 'replace', 'both']}]


@pytest.mark.req('LOCATION-ENTRIES')
def test_deleting_an_entry_drops_its_conflicts_and_keeps_the_others(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported'), timeless(2, 'walls', 'сірі', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', origin='imported'),
        LocationConflict(id='c2', aspect='floor', entry_id='e001', text='дошки', quote='дошки', scene_id=s1.id,
                         origin='model', status='kept'),
        LocationConflict(id='c3', aspect='walls', entry_id='e002', text='білі', quote='білі', origin='imported')])
    data = client.request('DELETE', entry(story, kitchen, 'e001'), json={'expected_revision': story.revision}).json()
    with repo.db.connection() as db:
        stored = store.load_locations(db, story.id)[kitchen].conflicts
    assert ([c['id'] for c in card_of(data, kitchen)['conflicts']], [c.id for c in stored]) == (['c3'], ['c3'])


def conflicted_kitchen(client, repo, story, s1):
    """Kitchen with e001 floor «плитка» (open c1 «лінолеум», kept c2 «дошки») and e002 walls «сірі» (open c3 «білі»)."""
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported'), timeless(2, 'walls', 'сірі', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', origin='imported'),
        LocationConflict(id='c2', aspect='floor', entry_id='e001', text='дошки', quote='дошки', scene_id=s1.id,
                         origin='model', status='kept'),
        LocationConflict(id='c3', aspect='walls', entry_id='e002', text='білі', quote='білі', origin='imported')])
    return kitchen


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('aspect,text,shown,kept', [
    pytest.param('ceiling', 'біла', ['c3'], ['c3'], id='other_aspect'),
    pytest.param('floor', 'Лінолеум.', ['c3'], ['c2', 'c3'], id='conflict_text'),
    pytest.param('floor', 'паркет', ['c1', 'c3'], ['c1', 'c2', 'c3'], id='same_aspect_other_text'),
])
def test_editing_an_entry_drops_the_conflicts_it_no_longer_has(tmp_path, aspect, text, shown, kept):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = conflicted_kitchen(client, repo, story, s1)
    data = client.put(entry(story, kitchen, 'e001'), json={'aspect': aspect, 'text': text, 'availability': 'timeless',
                                                           'expected_revision': story.revision}).json()
    with repo.db.connection() as db:
        stored = store.load_locations(db, story.id)[kitchen].conflicts
    assert ([c['id'] for c in card_of(data, kitchen)['conflicts']], [c.id for c in stored]) == (shown, kept)


def resolve(story, card, cid):
    return f'/api/stories/{story.id}/locations/{card}/conflicts/{cid}/resolve'


def stored_conflicts(repo, story, card):
    with repo.db.connection() as db:
        return [(c.id, c.status) for c in store.load_locations(db, story.id)[card].conflicts]


@pytest.mark.req('LOCATION-ENTRIES')
def test_keep_closes_the_conflict_and_hides_it(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = conflicted_kitchen(client, repo, story, s1)
    data = client.post(resolve(story, kitchen, 'c1'), json={'action': 'keep', 'expected_revision': story.revision}).json()
    assert ([c['id'] for c in card_of(data, kitchen)['conflicts']], stored_conflicts(repo, story, kitchen),
            decided_rows(data, kitchen)[:2], data['story_revision'], data['dependent_scene_ids']) == (
        ['c3'], [('c2', 'kept'), ('c3', 'open')],
        [('плитка', 'imported', None, None, None), ('лінолеум', 'imported', None, 'chosen', None)], story.revision + 1, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_replace_puts_the_new_text_in_force_and_leaves_the_old_one_out(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = conflicted_kitchen(client, repo, story, s1)
    data = client.post(resolve(story, kitchen, 'c1'), json={'action': 'replace', 'expected_revision': story.revision}).json()
    assert (decided_rows(data, kitchen), [c['id'] for c in card_of(data, kitchen)['conflicts']],
            stored_conflicts(repo, story, kitchen), data['dependent_scene_ids'], data['story_revision']) == (
        [('плитка', 'imported', None, 'chosen', None), ('лінолеум', 'imported', None, None, None),
         ('сірі', 'imported', None, None, None)],
        ['c3'], [('c2', 'kept'), ('c3', 'open')], [s1.id], story.revision + 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_replace_keeps_both_texts_takes_the_earlier_start_and_drops_the_open_conflict_with_the_same_text(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    source = EntrySource(scene_id=s1.id, quote='Плитка блищала.')
    made = LocationEntry(id='e001', aspect='floor', text='плитка', availability='from_scene', available_from_scene_id=s1.id,
                         origin='model', sources=[source])
    seed(repo, story, kitchen, [made], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s2.id, origin='model'),
        LocationConflict(id='c2', aspect='floor', entry_id='e001', text='Лінолеум.', quote='Лінолеум', scene_id=s2.id, origin='memory'),
        LocationConflict(id='c3', aspect='floor', entry_id='e001', text='дошки', quote='дошки', scene_id=s2.id, origin='model'),
        LocationConflict(id='c4', aspect='floor', entry_id='e001', text='ЛІНОЛЕУМ', quote='ЛІНОЛЕУМ', scene_id=s2.id, origin='memory',
                         status='kept')])
    data = client.post(resolve(story, kitchen, 'c1'), json={'action': 'replace', 'expected_revision': story.revision}).json()
    old, new = loaded(repo, story, kitchen).entries
    assert (old, new.sources, decided_rows(data, kitchen), stored_conflicts(repo, story, kitchen)) == (
        made, [EntrySource(scene_id=s2.id, quote='лінолеум', by='model')],
        [('плитка', 'model', s1.id, 'chosen', s1.id), ('лінолеум', 'model', s2.id, None, s1.id)], [('c3', 'open'), ('c4', 'kept')])
    assert loaded(repo, story, kitchen).conflicts[0].entry_id == new.id


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_adds_an_entry_and_keeps_the_existing(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='Лінолеум блищав.', scene_id=s2.id,
                         origin='model')])
    data = client.post(resolve(story, kitchen, 'c1'), json={'action': 'from_scene', 'expected_revision': story.revision}).json()
    assert (data['dependent_scene_ids'], entry_rows_of(data, kitchen), card_of(data, kitchen)['conflicts'],
            stored_conflicts(repo, story, kitchen), re.fullmatch('le_[0-9a-f]{24}', card_of(data, kitchen)['entries'][1]['id']) is not None) == (
        [], [('floor', 'плитка', 'timeless', None, 'imported'), ('floor', 'лінолеум', 'from_scene', s2.id, 'model')],
        [], [], True)
    assert loaded(repo, story, kitchen).entries[1].sources == [EntrySource(scene_id=s2.id, quote='Лінолеум блищав.', by='model')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_over_the_source_limit_keeps_the_first_twenty(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    many = [EntrySource(scene_id=f'sc_{n}', quote='плитка') for n in range(20)]
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'author', many)], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s2.id, origin='model')])
    assert both(client, repo, story, kitchen, 'c1', 'плитка; лінолеум').status_code == 200
    assert loaded(repo, story, kitchen).entries[0].sources == many


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_rerun_of_the_scene_leaves_the_accepted_text_and_its_source(tmp_path):
    from storygen.location_setting import retract_scene
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s2.id, origin='memory')])
    client.post(resolve(story, kitchen, 'c1'), json={'action': 'replace', 'expected_revision': story.revision})
    card = loaded(repo, story, kitchen)
    assert card.entries[1].sources == [EntrySource(scene_id=s2.id, quote='лінолеум')]
    assert retract_scene([card], s2.id, {s1.id: 0, s2.id: 1}) == [card]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('action,cid,status,detail', [
    pytest.param('keep', 'c9', 404, "Розбіжність уже розв'язано або видалено", id='unknown'),
    pytest.param('replace', 'c2', 404, "Розбіжність уже розв'язано або видалено", id='already_kept'),
    pytest.param('from_scene', 'c1', 400, 'Для розбіжності з файлу немає сцени', id='imported_has_no_scene'),
    pytest.param('from_scene', 'c4', 400, 'Сцена розбіжності не пізніша за наявну відомість', id='scene_is_the_anchor'),
    pytest.param('from_scene', 'c5', 400, 'Сцени розбіжності немає', id='scene_is_gone'),
])
def test_resolve_refusals(tmp_path, action, cid, status, detail):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    anchored = LocationEntry(id='e002', aspect='floor', text='дошки', availability='from_scene', available_from_scene_id=s2.id,
                             origin='imported')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported'), anchored], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', origin='imported'),
        LocationConflict(id='c2', aspect='floor', entry_id='e001', text='бетон', quote='бетон', scene_id=s1.id, origin='model',
                         status='kept'),
        LocationConflict(id='c3', aspect='floor', entry_id='e002', text='лінолеум', quote='лінолеум', scene_id=s1.id, origin='model'),
        LocationConflict(id='c4', aspect='floor', entry_id='e002', text='мармур', quote='мармур', scene_id=s2.id, origin='model'),
        LocationConflict(id='c5', aspect='floor', entry_id='e001', text='глина', quote='глина', scene_id='sc_gone', origin='model')])
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.post(resolve(story, kitchen, cid), json={'action': action, 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        status, {'detail': detail}, rev, before)


def loaded(repo, story, card):
    with repo.db.connection() as db:
        return store.load_locations(db, story.id)[card]


def both_book(tmp_path):
    """Kitchen floor «гравій» from s2 (memory): c1 «трава» of the earlier s1, c2 «Трава» and c3 «трава біля води» repeat
    parts of the text to come, c4 «мармур» does not, c5 «пісок» is kept."""
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    source = EntrySource(scene_id=s2.id, quote='гравій')
    made = LocationEntry(id='e001', aspect='floor', text='гравій', availability='from_scene', available_from_scene_id=s2.id,
                         origin='memory', sources=[source])
    say = lambda id, text, scene, **more: LocationConflict(id=id, aspect='floor', entry_id='e001', text=text, quote=text,
                                                           scene_id=scene, origin='model', **more)
    seed(repo, story, kitchen, [made], [say('c1', 'трава', s1.id), say('c2', 'Трава', s2.id), say('c3', 'трава біля води', s2.id),
                                        say('c4', 'мармур', s2.id), say('c5', 'пісок', s2.id, status='kept')])
    return client, repo, story, s1, kitchen, source


def in_force(data, card):
    return next(e for e in card_of(data, card)['entries'] if e['aspect'] == 'floor' and not (e['state'] or {}).get('gone'))


def both(client, repo, story, card, cid, text):
    return client.post(resolve(story, card, cid), json={'action': 'both', 'text': text,
                                                        'expected_revision': revision(repo, story)})


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_adds_the_joined_text_with_the_sources_of_the_two_and_settles_their_other_conflicts(tmp_path):
    client, repo, story, s1, kitchen, source = both_book(tmp_path)
    response = both(client, repo, story, kitchen, 'c1', ' гравій; трава біля води ')
    card = loaded(repo, story, kitchen)
    old, new, e = card.entries
    assert (response.status_code, response.json()['story_revision']) == (200, story.revision + 1)
    assert (old.id, old.text, new.text, e.text, e.origin, e.availability, e.available_from_scene_id, e.sources) == (
        'e001', 'гравій', 'трава', 'гравій; трава біля води', 'author', 'from_scene', s1.id,
        [source, EntrySource(scene_id=s1.id, quote='трава', by='model')])
    assert [(c.text, c.status, c.entry_id) for c in card.conflicts] == [('мармур', 'open', e.id), ('пісок', 'kept', 'e001')]
    assert ('трава', 'model', s1.id, 'merged', s1.id) in decided_rows(response.json(), kitchen)


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_keeps_every_file_and_an_edit_leaves_them(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    files = [EntryGiven(kind='file', name=name) for name in ('перший.md', 'другий.md', 'третій.md')]
    say = lambda id, text, given: LocationConflict(id=id, aspect='floor', entry_id='e001', text=text, quote=text,
                                                   origin='imported', given=given)
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported').model_copy(update={'given': files[0]})],
         [say('c1', 'лінолеум', files[1]), say('c2', 'дошки', files[2]), say('c3', 'килим', files[0])])
    both(client, repo, story, kitchen, 'c1', 'плитка; лінолеум')
    both(client, repo, story, kitchen, 'c2', 'плитка; лінолеум; дошки')
    last = both(client, repo, story, kitchen, 'c3', 'плитка; лінолеум; дошки; килим').json()
    client.put(f'/api/stories/{story.id}/locations/{kitchen}/entries/{in_force(last, kitchen)["id"]}', json={
        'aspect': 'floor', 'text': 'плитка, лінолеум, дошки й килим', 'availability': 'timeless',
        'expected_revision': revision(repo, story)})
    entry = in_force(client.get(f'/api/stories/{story.id}/locations').json(), kitchen)
    assert (entry['text'], entry['given']) == ('плитка, лінолеум, дошки й килим', [
        {'kind': 'file', 'name': name, 'likely': False} for name in ('перший.md', 'другий.md', 'третій.md')])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_conflict_quoted_from_the_plan_names_the_plan_and_so_does_the_accepted_text(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    for kind, material, text in (('scene_plan', 'plan', 'На підлозі лінолеум.'), ('manual', 'prose', 'Стояла тиша.')):
        version = repo.save_version(story.id, s2.id, kind, text, [])
        repo.set_head(s2.id, material, version.id, repo.get_scene(s2.id).revision)
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'author')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s2.id, origin='model')])
    shown = card_of(client.get(f'/api/stories/{story.id}/locations').json(), kitchen)['conflicts'][0]['sources']
    assert [(s['scene_id'], s['quote'], s['kind']) for s in shown] == [(s2.id, 'лінолеум', 'plan')]
    client.post(resolve(story, kitchen, 'c1'), json={'action': 'replace', 'expected_revision': revision(repo, story)})
    assert loaded(repo, story, kitchen).entries[1].sources == [
        EntrySource(scene_id=s2.id, quote='лінолеум', by='model', kind='plan')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_again_keeps_every_text_and_one_in_force(tmp_path):
    client, repo, story, s1, kitchen, _ = both_book(tmp_path)
    both(client, repo, story, kitchen, 'c1', 'гравій; трава')
    both(client, repo, story, kitchen, 'c4', 'гравій')
    both(client, repo, story, kitchen, 'c3', 'гравій; трава біля води')
    card = loaded(repo, story, kitchen)
    assert ([(c.text, c.status) for c in card.conflicts], [e.text for e in card.entries]) == (
        [('пісок', 'kept')], ['гравій', 'трава', 'гравій; трава', 'мармур', 'гравій', 'трава біля води', 'гравій; трава біля води'])
    assert in_force(client.get(f'/api/stories/{story.id}/locations').json(), kitchen)['text'] == 'гравій; трава біля води'


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_of_a_conflict_from_a_file_keeps_the_start(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = conflicted_kitchen(client, repo, story, s1)
    data = both(client, repo, story, kitchen, 'c1', 'плитка; лінолеум').json()
    e = in_force(data, kitchen)
    assert (e['text'], e['availability'], e['origin'], data['dependent_scene_ids']) == ('плитка; лінолеум', 'timeless', 'author', [s1.id])


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('body,detail', [
    pytest.param({}, 'Порожня відомість', id='missing'),
    pytest.param({'text': '  '}, 'Порожня відомість', id='empty'),
    pytest.param({'text': 'гравій\nтрава'}, 'Відомість — один рядок', id='two_lines'),
    pytest.param({'text': 'г' * 301}, 'Відомість задовга', id='too_long'),
])
def test_both_refuses_a_bad_text_and_writes_nothing(tmp_path, body, detail):
    client, repo, story, s1, kitchen, _ = both_book(tmp_path)
    before = stored_cards(repo, story)
    response = client.post(resolve(story, kitchen, 'c1'), json={'action': 'both', 'expected_revision': story.revision, **body})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        400, {'detail': detail}, story.revision, before)


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_takes_exactly_300_characters(tmp_path):
    client, repo, story, s1, kitchen, _ = both_book(tmp_path)
    e = in_force(both(client, repo, story, kitchen, 'c1', 'г' * 300).json(), kitchen)
    assert (e['text'], e['available_from_scene_id'], e['origin']) == ('г' * 300, s1.id, 'author')


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('said', ['гравій', 'трава', 'мармур'])
def test_after_both_a_scene_that_says_a_settled_text_changes_nothing(tmp_path, said):
    client, repo, story, s1, kitchen, _ = both_book(tmp_path)
    both(client, repo, story, kitchen, 'c1', 'змішаний берег')
    client.post(resolve(story, kitchen, 'c4'), json={'action': 'keep', 'expected_revision': revision(repo, story)})
    card = loaded(repo, story, kitchen)
    scenes = {scene.id: scene.position for scene in repo.list_scenes(story.id)}
    item = SettingItem(place='l1', aspect='floor', text=said, quote=said)
    outcome = apply_setting([card], repo.list_scenes(story.id)[1].id, scenes, said, {'l1': kitchen}, {}, [item], lambda prefix: prefix + 'new')
    assert (outcome.added, outcome.conflicts, outcome.repeats) == (0, 0, 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_on_an_entry_of_the_author_leaves_it_as_it_was(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'гравій')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='трава', quote='трава', scene_id=s1.id, origin='model')])
    both(client, repo, story, kitchen, 'c1', 'берег')
    card = loaded(repo, story, kitchen)
    assert (card.conflicts, [(e.text, e.origin) for e in card.entries]) == (
        [], [('гравій', 'author'), ('трава', 'model'), ('берег', 'author')])


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_on_a_merged_group_settles_the_conflicts_of_every_card(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path, first='Кухня', second='Кухонька')
    target, other = lid(story, 'Кухня'), lid(story, 'Кухонька')
    client.post(f'/api/stories/{story.id}/locations/{other}/merge',
                json={'into': target, 'expected_revision': story.revision})
    say = lambda id, text: LocationConflict(id=id, aspect='floor', entry_id='e001', text=text, quote=text, origin='imported')
    seed(repo, story, target, [timeless(1, 'floor', 'гравій', 'imported')], [say('c2', 'трава')])
    with repo.db.connection() as db:
        merged_card = store.load_locations(db, story.id)[other]
        store._write(db, merged_card.model_copy(update={'conflicts': [say('c1', 'трава'), say('c3', 'мармур')]}))
    repo.db.bump_generation()
    data = both(client, repo, story, other, 'c1', 'гравій; трава').json()
    assert {row[0]: row[1:] for row in decided_rows(data, target)} == {
        'гравій': ('imported', None, 'merged', None), 'трава': ('imported', None, 'merged', None), 'гравій; трава': ('author', None, None, None)}
    joined = in_force(data, target)['id']
    assert [[(c.text, c.status, c.entry_id) for c in loaded(repo, story, card).conflicts] for card in (target, other)] == [
        [], [('мармур', 'open', joined)]]


@pytest.mark.req('LOCATION-ENTRIES')
def test_both_onto_a_taken_start_is_refused(tmp_path):
    client, repo, story, s1, kitchen, _ = both_book(tmp_path)
    card = loaded(repo, story, kitchen)
    taken = LocationEntry(id='e002', aspect='floor', text='бетон', availability='from_scene', available_from_scene_id=s1.id,
                          origin='author')
    seed(repo, story, kitchen, [*card.entries, taken], card.conflicts)
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = both(client, repo, story, kitchen, 'c1', 'гравій; трава')
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        400, {'detail': 'Для цього аспекту вже є відомість із тим самим початком; змініть її'}, rev, before)


def refusal_book(tmp_path):
    """The conflicts of `test_resolve_refusals` and more: c6 from a scene in the trash, c7 whose entry is gone, c8 an
    imported conflict that names a scene (the import never writes one; the refusal goes by `origin` too)."""
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    s3 = repo.create_scene(story.id, SceneCreate(title='Ніч', beats='Локація: Дім / Кухня', character_ids=[]))
    anchored = LocationEntry(id='e002', aspect='floor', text='дошки', availability='from_scene', available_from_scene_id=s2.id,
                             origin='imported')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported'), anchored], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', origin='imported'),
        LocationConflict(id='c3', aspect='floor', entry_id='e002', text='лінолеум', quote='лінолеум', scene_id=s1.id, origin='model'),
        LocationConflict(id='c4', aspect='floor', entry_id='e002', text='мармур', quote='мармур', scene_id=s2.id, origin='model'),
        LocationConflict(id='c5', aspect='floor', entry_id='e001', text='глина', quote='глина', scene_id='sc_gone', origin='model'),
        LocationConflict(id='c6', aspect='floor', entry_id='e001', text='килим', quote='килим', scene_id=s3.id, origin='memory'),
        LocationConflict(id='c7', aspect='floor', entry_id='e009', text='бетон', quote='бетон', scene_id=s1.id, origin='memory'),
        LocationConflict(id='c8', aspect='floor', entry_id='e001', text='камінь', quote='камінь', scene_id=s1.id, origin='imported')])
    repo.set_scene_trashed(story.id, s3.id, repo.get_scene(s3.id).revision, False)
    return client, repo, story, kitchen


@pytest.mark.req('LOCATION-ENTRIES')
def test_view_offers_the_actions_resolve_takes(tmp_path):
    """Design §6 (PR 3): the view's `actions` follow the refusals of «Змінилось зі сцени» — a conflict from a file, the
    anchor scene of the existing entry, a scene that is gone or in the trash — and a conflict whose entry is gone keeps
    only «Лишити наявне»."""
    client, repo, story, kitchen = refusal_book(tmp_path)
    data = client.get(f'/api/stories/{story.id}/locations').json()
    assert {c['id']: c['actions'] for c in card_of(data, kitchen)['conflicts']} == {
        'c1': ['keep', 'replace', 'both'], 'c3': ['keep', 'replace', 'both', 'from_scene'], 'c4': ['keep', 'replace', 'both'],
        'c5': ['keep', 'replace', 'both'], 'c6': ['keep', 'replace', 'both'], 'c7': ['keep'], 'c8': ['keep', 'replace', 'both']}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('cid,action,status,detail', [
    pytest.param('c1', 'from_scene', 400, 'Для розбіжності з файлу немає сцени', id='file'),
    pytest.param('c8', 'from_scene', 400, 'Для розбіжності з файлу немає сцени', id='file_naming_a_scene'),
    pytest.param('c4', 'from_scene', 400, 'Сцена розбіжності не пізніша за наявну відомість', id='anchor_scene'),
    pytest.param('c5', 'from_scene', 400, 'Сцени розбіжності немає', id='gone_scene'),
    pytest.param('c6', 'from_scene', 400, 'Сцени розбіжності немає', id='trashed_scene'),
    pytest.param('c7', 'replace', 404, 'Відомість не знайдено', id='gone_entry_replace'),
    pytest.param('c7', 'from_scene', 404, 'Відомість не знайдено', id='gone_entry_from_scene'),
])
def test_an_action_the_view_does_not_offer_is_refused(tmp_path, cid, action, status, detail):
    client, repo, story, kitchen = refusal_book(tmp_path)
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.post(resolve(story, kitchen, cid), json={'action': action, 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        status, {'detail': detail}, rev, before)


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_offered_from_scene_is_taken(tmp_path):
    client, repo, story, kitchen = refusal_book(tmp_path)
    first, second = [scene.id for scene in repo.list_scenes(story.id)][:2]
    response = client.post(resolve(story, kitchen, 'c3'), json={'action': 'from_scene', 'expected_revision': revision(repo, story)})
    data = response.json()
    assert (response.status_code, [c['id'] for c in card_of(data, kitchen)['conflicts']]) == (
        200, ['c1', 'c4', 'c5', 'c6', 'c7', 'c8'])
    assert entry_rows_of(data, kitchen) == [('floor', 'плитка', 'timeless', None, 'imported'),
                                            ('floor', 'лінолеум', 'from_scene', first, 'model'),
                                            ('floor', 'дошки', 'from_scene', second, 'imported')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_resolve_stale_revision_is_409_and_changes_nothing(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = conflicted_kitchen(client, repo, story, s1)
    client.post(resolve(story, kitchen, 'c1'), json={'action': 'keep', 'expected_revision': story.revision})
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.post(resolve(story, kitchen, 'c3'), json={'action': 'replace', 'expected_revision': story.revision})
    assert (response.status_code, response.json()['detail'], revision(repo, story), stored_cards(repo, story)) == (
        409, 'Твір уже змінено. Оновіть локації; зміну не збережено.', rev, before)


@pytest.mark.req('LOCATION-ENTRIES')
def test_resolve_on_a_merged_group(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path, first='Кухня', second='Кухонька')
    target, other = lid(story, 'Кухня'), lid(story, 'Кухонька')
    rev = client.post(f'/api/stories/{story.id}/locations/{other}/merge',
                      json={'into': target, 'expected_revision': story.revision}).json()['story_revision']
    seed(repo, story, target, [timeless(1, 'floor', 'плитка', 'imported')])
    with repo.db.connection() as db:
        merged_card = store.load_locations(db, story.id)[other]
        store._write(db, merged_card.model_copy(update={'conflicts': [LocationConflict(
            id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', origin='imported')]}))
    repo.db.bump_generation()
    data = client.post(resolve(story, other, 'c1'), json={'action': 'replace', 'expected_revision': rev}).json()
    assert (decided_rows(data, target), stored_conflicts(repo, story, other), data['story_revision']) == (
        [('плитка', 'imported', None, 'chosen', None), ('лінолеум', 'imported', None, None, None)], [], rev + 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_view_conflict_names_its_scene(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', origin='imported'),
        LocationConflict(id='c2', aspect='floor', entry_id='e001', text='дошки', quote='дошки', scene_id=s2.id, origin='model')])
    rows = card_of(client.get(f'/api/stories/{story.id}/locations').json(), kitchen)['conflicts']
    assert [(c['id'], c['scene_id'], c['scene_title']) for c in rows] == [('c1', None, None), ('c2', s2.id, 'Вечір')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_in_a_split_group_adds_to_the_canonical_card(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path, first='Кухня', second='Кухонька')
    target, other = lid(story, 'Кухня'), lid(story, 'Кухонька')
    rev = client.post(f'/api/stories/{story.id}/locations/{other}/merge',
                      json={'into': target, 'expected_revision': story.revision}).json()['story_revision']
    seed(repo, story, target, [timeless(2, 'floor', 'дошки', 'imported')])
    with repo.db.connection() as db:
        merged_card = store.load_locations(db, story.id)[other]
        store._write(db, merged_card.model_copy(update={'entries': [timeless(1, 'floor', 'плитка', 'imported')], 'conflicts': [
            LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s2.id,
                             origin='model')]}))
    repo.db.bump_generation()
    data = client.post(resolve(story, other, 'c1'), json={'action': 'from_scene', 'expected_revision': rev}).json()
    assert (entry_rows_of(data, target), entry_rows_of(data, other), stored_conflicts(repo, story, other),
            data['dependent_scene_ids'], data['story_revision']) == (
        [('floor', 'дошки', 'timeless', None, 'imported'), ('floor', 'лінолеум', 'from_scene', s2.id, 'model')],
        [('floor', 'плитка', 'timeless', None, 'imported')], [], [], rev + 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_resolve_of_a_conflict_whose_entry_is_gone_is_404(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', origin='imported')])
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.post(resolve(story, kitchen, 'c1'), json={'action': 'replace', 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        404, {'detail': 'Відомість не знайдено'}, rev, before)


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_with_a_trashed_conflict_scene_is_400(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s2.id, origin='model')])
    repo.set_scene_trashed(story.id, s2.id, repo.get_scene(s2.id).revision, False)
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.post(resolve(story, kitchen, 'c1'), json={'action': 'from_scene', 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        400, {'detail': 'Сцени розбіжності немає'}, rev, before)


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_after_a_gone_anchor_is_allowed(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    anchored = LocationEntry(id='e001', aspect='floor', text='плитка', availability='from_scene',
                             available_from_scene_id='sc_gone', origin='imported')
    seed(repo, story, kitchen, [anchored], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s1.id, origin='model')])
    data = client.post(resolve(story, kitchen, 'c1'), json={'action': 'from_scene', 'expected_revision': story.revision}).json()
    assert (entry_rows_of(data, kitchen), data['dependent_scene_ids']) == (
        [('floor', 'лінолеум', 'from_scene', s1.id, 'model'), ('floor', 'плитка', 'from_scene', 'sc_gone', 'imported')], [s1.id])


def merged_pair(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path, first='Кухня', second='Кухонька')
    target, other = lid(story, 'Кухня'), lid(story, 'Кухонька')
    rev = client.post(f'/api/stories/{story.id}/locations/{other}/merge',
                      json={'into': target, 'expected_revision': story.revision}).json()['story_revision']
    return client, repo, story, s1, s2, target, other, rev


def shown(repo, story, scene):
    """The (aspect, text) entries the scene's context shows, across its places."""
    rows = store.scene_entry_rows(repo.context_view(story.id), repo.get_scene(scene.id))
    return [(e.aspect, e.text) for _, entries_ in rows for e in entries_]


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_keeps_the_existing_entry_for_earlier_scenes_when_the_target_has_none(tmp_path):
    client, repo, story, s1, s2, target, other, rev = merged_pair(tmp_path)
    seed(repo, story, other, [timeless(1, 'floor', 'плитка', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s2.id, origin='model')])
    data = client.post(resolve(story, other, 'c1'), json={'action': 'from_scene', 'expected_revision': rev}).json()
    assert (entry_rows_of(data, target), entry_rows_of(data, other), shown(repo, story, s1), shown(repo, story, s2)) == (
        [], [('floor', 'плитка', 'timeless', None, 'imported'), ('floor', 'лінолеум', 'from_scene', s2.id, 'model')],
        [('floor', 'плитка')], [('floor', 'лінолеум')])


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_in_a_split_group_is_read_by_the_scene_after_the_anchor(tmp_path):
    client, repo, story, s1, s2, target, other, rev = merged_pair(tmp_path)
    seed(repo, story, target, [timeless(2, 'floor', 'дошки', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e002', text='лінолеум', quote='лінолеум', scene_id=s2.id, origin='model')])
    with repo.db.connection() as db:
        store._write(db, store.load_locations(db, story.id)[other].model_copy(update={'entries': [timeless(1, 'floor', 'плитка', 'imported')]}))
    repo.db.bump_generation()
    data = client.post(resolve(story, target, 'c1'), json={'action': 'from_scene', 'expected_revision': rev}).json()
    assert (entry_rows_of(data, target), entry_rows_of(data, other), shown(repo, story, s1), shown(repo, story, s2)) == (
        [('floor', 'дошки', 'timeless', None, 'imported'), ('floor', 'лінолеум', 'from_scene', s2.id, 'model')],
        [('floor', 'плитка', 'timeless', None, 'imported')], [('floor', 'дошки')], [('floor', 'лінолеум')])


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_refuses_a_repeat_on_another_card_of_the_group(tmp_path):
    client, repo, story, s1, s2, target, other, rev = merged_pair(tmp_path)
    seed(repo, story, target, [timeless(2, 'floor', 'дошки', 'imported')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e002', text='Лінолеум', quote='лінолеум', scene_id=s2.id, origin='model')])
    repeated = LocationEntry(id='e003', aspect='floor', text='лінолеум', availability='from_scene', available_from_scene_id=s2.id,
                             origin='imported')
    with repo.db.connection() as db:
        store._write(db, store.load_locations(db, story.id)[other].model_copy(update={'entries': [repeated]}))
    repo.db.bump_generation()
    before = stored_cards(repo, story)
    response = client.post(resolve(story, target, 'c1'), json={'action': 'from_scene', 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        400, {'detail': 'Така відомість уже є'}, rev, before)


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_on_a_full_target_card_is_refused(tmp_path):
    client, repo, story, s1, s2 = book(tmp_path)
    kitchen = lid(story, 'Дім', 'Кухня')
    full = [timeless(1, 'floor', 'плитка', 'imported'), *[timeless(n, 'furniture', f'річ {n}') for n in range(2, 201)]]
    seed(repo, story, kitchen, full, [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s2.id, origin='model')])
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.post(resolve(story, kitchen, 'c1'), json={'action': 'from_scene', 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        400, {'detail': 'У картці вже 200 відомостей'}, rev, before)


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_ignores_a_target_entry_anchored_in_the_trash(tmp_path):
    client, repo, story, s1, s2, target, other, rev = merged_pair(tmp_path)
    s3 = repo.create_scene(story.id, SceneCreate(title='Ніч', beats='Локація: Кухня'))
    trashed = LocationEntry(id='e002', aspect='floor', text='дошки', availability='from_scene', available_from_scene_id=s3.id,
                            origin='imported')
    seed(repo, story, target, [trashed])
    with repo.db.connection() as db:
        store._write(db, store.load_locations(db, story.id)[other].model_copy(update={
            'entries': [timeless(1, 'floor', 'плитка', 'imported')], 'conflicts': [
                LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s2.id,
                                 origin='model')]}))
    repo.db.bump_generation()
    repo.set_scene_trashed(story.id, s3.id, repo.get_scene(s3.id).revision, False)
    data = client.post(resolve(story, other, 'c1'), json={'action': 'from_scene', 'expected_revision': revision(repo, story)}).json()
    assert (entry_rows_of(data, target), entry_rows_of(data, other), shown(repo, story, s1)) == (
        [('floor', 'дошки', 'from_scene', s3.id, 'imported')],
        [('floor', 'плитка', 'timeless', None, 'imported'), ('floor', 'лінолеум', 'from_scene', s2.id, 'model')],
        [('floor', 'плитка')])


def early_kitchen(tmp_path):
    """Four kitchen scenes s1–s4 (s1 with a brief); memory «лінолеум» from s4 and the open conflict c1: s1 says «плитка»."""
    client, repo, story, s1, s2 = book(tmp_path, second='Дім / Кухня')
    s3 = repo.create_scene(story.id, SceneCreate(title='Обід', beats='Локація: Дім / Кухня'))
    s4 = repo.create_scene(story.id, SceneCreate(title='Ніч', beats='Локація: Дім / Кухня'))
    kitchen = lid(story, 'Дім', 'Кухня')
    lino = LocationEntry(id='e001', aspect='floor', text='лінолеум', availability='from_scene', available_from_scene_id=s4.id,
                         origin='memory', sources=[EntrySource(scene_id=s4.id, quote='Лінолеум рипів.')])
    seed(repo, story, kitchen, [lino], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='плитка', quote='Плитка блищала.', scene_id=s1.id,
                         origin='memory')])
    return client, repo, repo.get_story(story.id), (s1, s2, s3, s4), kitchen


def shown_by(repo, story, scenes):
    return [shown(repo, story, scene) for scene in scenes]


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_of_an_earlier_conflict_adds_the_entry_and_leaves_the_later_one(tmp_path):
    client, repo, story, scenes, kitchen = early_kitchen(tmp_path)
    s1, s2, s3, s4 = scenes
    data = client.post(resolve(story, kitchen, 'c1'), json={'action': 'from_scene', 'expected_revision': story.revision}).json()
    with repo.db.connection() as db:
        later = store.load_locations(db, story.id)[kitchen].entries[0]
    assert (entry_rows_of(data, kitchen), (later.id, later.sources), stored_conflicts(repo, story, kitchen),
            data['dependent_scene_ids'], data['story_revision'], shown_by(repo, story, scenes)) == (
        [('floor', 'плитка', 'from_scene', s1.id, 'memory'), ('floor', 'лінолеум', 'from_scene', s4.id, 'memory')],
        ('e001', [EntrySource(scene_id=s4.id, quote='Лінолеум рипів.')]), [], [s1.id], story.revision + 1,
        [[('floor', 'плитка')], [('floor', 'плитка')], [('floor', 'плитка')], [('floor', 'лінолеум')]])


@pytest.mark.req('LOCATION-ENTRIES')
def test_replace_of_an_earlier_conflict_holds_from_the_conflict_scene_on(tmp_path):
    client, repo, story, scenes, kitchen = early_kitchen(tmp_path)
    s1, s2, s3, s4 = scenes
    data = client.post(resolve(story, kitchen, 'c1'), json={'action': 'replace', 'expected_revision': story.revision}).json()
    with repo.db.connection() as db:
        moved = store.load_locations(db, story.id)[kitchen].entries[1]
    assert (decided_rows(data, kitchen), moved.sources, stored_conflicts(repo, story, kitchen),
            data['dependent_scene_ids'], shown_by(repo, story, scenes)) == (
        [('плитка', 'memory', s1.id, None, None), ('лінолеум', 'memory', s4.id, 'chosen', s4.id)],
        [EntrySource(scene_id=s1.id, quote='Плитка блищала.')],
        [], [s1.id], [[('floor', 'плитка')], [('floor', 'плитка')], [('floor', 'плитка')], [('floor', 'плитка')]])


@pytest.mark.req('LOCATION-ENTRIES')
def test_keep_of_an_earlier_conflict_holds_from_the_conflict_scene_on(tmp_path):
    client, repo, story, scenes, kitchen = early_kitchen(tmp_path)
    s1, s2, s3, s4 = scenes
    data = client.post(resolve(story, kitchen, 'c1'), json={'action': 'keep', 'expected_revision': story.revision}).json()
    assert (decided_rows(data, kitchen), stored_conflicts(repo, story, kitchen), data['dependent_scene_ids'],
            shown_by(repo, story, scenes)) == (
        [('плитка', 'memory', s1.id, 'chosen', s1.id), ('лінолеум', 'memory', s4.id, None, s1.id)], [], [s1.id],
        [[('floor', 'лінолеум')]] * 4)


@pytest.mark.req('LOCATION-ENTRIES')
def test_view_shows_an_earlier_conflict_with_its_scene_and_the_later_entry(tmp_path):
    client, repo, story, scenes, kitchen = early_kitchen(tmp_path)
    s1, s2, s3, s4 = scenes
    row = card_of(client.get(f'/api/stories/{story.id}/locations').json(), kitchen)
    assert ([(c['entry_id'], c['text'], c['scene_id'], c['scene_title']) for c in row['conflicts']], entry_rows_of({'locations': [row]}, kitchen)) == (
        [('e001', 'плитка', s1.id, 'Ранок')], [('floor', 'лінолеум', 'from_scene', s4.id, 'memory')])


def early_conflict_on(repo, story, kitchen, scene_id):
    """Replaces the conflicts of the kitchen with an open «плитка» of `scene_id` against the s4 linoleum."""
    with repo.db.connection() as db:
        stored = store.load_locations(db, story.id)[kitchen]
        store._write(db, stored.model_copy(update={'conflicts': [LocationConflict(
            id='c2', aspect='floor', entry_id='e001', text='плитка', quote='плитка', scene_id=scene_id, origin='memory')]}))
    repo.db.bump_generation()


@pytest.mark.req('LOCATION-ENTRIES')
def test_replace_of_a_conflict_whose_scene_is_trashed_keeps_the_anchor(tmp_path):
    client, repo, story, scenes, kitchen = early_kitchen(tmp_path)
    s1, s2, s3, s4 = scenes
    early_conflict_on(repo, story, kitchen, s2.id)
    repo.set_scene_trashed(story.id, s2.id, repo.get_scene(s2.id).revision, False)
    data = client.post(resolve(story, kitchen, 'c2'), json={'action': 'replace', 'expected_revision': revision(repo, story)}).json()
    assert (decided_rows(data, kitchen), stored_conflicts(repo, story, kitchen)) == (
        [('лінолеум', 'memory', s4.id, 'chosen', s4.id), ('плитка', 'author', s4.id, None, None)], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_replace_of_a_conflict_whose_scene_is_gone_keeps_the_anchor(tmp_path):
    client, repo, story, scenes, kitchen = early_kitchen(tmp_path)
    s1, s2, s3, s4 = scenes
    early_conflict_on(repo, story, kitchen, 'sc_gone')
    data = client.post(resolve(story, kitchen, 'c2'), json={'action': 'replace', 'expected_revision': story.revision}).json()
    assert (decided_rows(data, kitchen), stored_conflicts(repo, story, kitchen)) == (
        [('лінолеум', 'memory', s4.id, 'chosen', s4.id), ('плитка', 'author', s4.id, None, None)], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_replace_of_an_earlier_conflict_onto_a_taken_start_is_refused(tmp_path):
    """The card already has a floor entry from s1 (the conflict is stale): moving the linoleum there is refused."""
    client, repo, story, scenes, kitchen = early_kitchen(tmp_path)
    s1, s2, s3, s4 = scenes
    with repo.db.connection() as db:
        stored = store.load_locations(db, story.id)[kitchen]
        store._write(db, stored.model_copy(update={'entries': [*stored.entries, LocationEntry(
            id='e002', aspect='floor', text='бетон', availability='from_scene', available_from_scene_id=s1.id, origin='author')]}))
    repo.db.bump_generation()
    rev, before = revision(repo, story), stored_cards(repo, story)
    response = client.post(resolve(story, kitchen, 'c1'), json={'action': 'replace', 'expected_revision': rev})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        400, {'detail': 'Для цього аспекту вже є відомість із тим самим початком; змініть її'}, rev, before)


def silent_book(tmp_path):
    """«плитка» of the kitchen; both scenes said «лінолеум», only «Вечір» still says it; «дошки» no scene says."""
    client, repo, story, s1, s2 = book(tmp_path, second='Дім / Кухня')
    kitchen = lid(story, 'Дім', 'Кухня')
    seed(repo, story, kitchen, [timeless(1, 'floor', 'плитка')], [
        LocationConflict(id='c1', aspect='floor', entry_id='e001', text='лінолеум', quote='лінолеум', scene_id=s1.id,
                         origin='memory', also=[EntrySource(scene_id=s2.id, quote='лінолеум')]),
        LocationConflict(id='c2', aspect='floor', entry_id='e001', text='дошки', quote='дошки', scene_id=s1.id,
                         origin='memory', also=[])])
    for scene, text in ((s1, 'На кухні тихо.'), (s2, 'На кухні лінолеум.')):
        prose = repo.save_version(story.id, scene.id, 'manual', text, [])
        repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    return client, repo, repo.get_story(story.id), kitchen, s2


@pytest.mark.req('LOCATION-ENTRIES')
def test_from_scene_starts_at_the_scene_the_page_shows(tmp_path):
    client, repo, story, kitchen, s2 = silent_book(tmp_path)
    response = client.post(resolve(story, kitchen, 'c1'), json={'action': 'from_scene', 'expected_revision': story.revision})
    assert (response.status_code, entry_rows_of(response.json(), kitchen)[1]) == (
        200, ('floor', 'лінолеум', 'from_scene', s2.id, 'memory'))


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('action', ['keep', 'replace', 'both', 'from_scene'])
def test_resolve_of_a_conflict_no_scene_says_is_404(tmp_path, action):
    client, repo, story, kitchen, _ = silent_book(tmp_path)
    before = stored_cards(repo, story)
    response = client.post(resolve(story, kitchen, 'c2'), json={'action': action, 'expected_revision': story.revision})
    assert (response.status_code, response.json(), revision(repo, story), stored_cards(repo, story)) == (
        404, {'detail': 'Розбіжність уже розв\'язано або видалено'}, story.revision, before)
