"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 6.3): ages and casts of the first chapters' scenes before memory is built."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.characters.service import read_character_material, save_character_material
from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.onboarding.ages import range_ages, write_ages
from storygen.web.app import create_app


def entry(id, text):
    return {'text': text, 'availability': 'timeless', 'origin': 'author'}


def book(repo, sexual=1, casts=(['Оля', 'Петро'], ['Оля'])):
    """A rated story with two server-identified cards (Оля without age, Петро 16); `ids` maps a name to its card id."""
    story = repo.create_story(StoryCreate(title='Маяк'))
    story = repo.update_story_rating(story.id, ContentRating(sexual=sexual, violence=0, themes=0), story.revision)
    cards = [{'name': 'Оля', 'entries': [entry('o1', 'Доглядачка маяка.')]},
             {'name': 'Петро', 'entries': [entry('p1', 'Рибалка.'), entry('p2', 'Вік: 16')]}]
    saved = save_character_material(repo, story.id, cards, repo.get_story(story.id).revision)
    ids.clear()
    ids.update({card['name']: card['id'] for card in saved['cards']})
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Розділ ({n + 1})', character_ids=[ids[name] for name in cast]))
              for n, cast in enumerate(casts)]
    return repo.get_story(story.id), scenes


ids = {}


@pytest.fixture
def app(tmp_path):
    return create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))


def ages(repo, story, scenes):
    return range_ages(repo.context_view(story.id), story, [scene.id for scene in scenes])


def test_no_adult_scenes_none(app):
    repo = app.state.repo
    story, scenes = book(repo, sexual=0)
    assert ages(repo, story, scenes) is None


def test_missing_and_minor(app):
    repo = app.state.repo
    story, scenes = book(repo)
    result = ages(repo, story, scenes)
    assert result['missing'] == [{'card_id': ids['Оля'], 'name': 'Оля'}]
    assert result['minors'] == [{'card_id': ids['Петро'], 'name': 'Петро', 'scene_ids': [scenes[0].id]}]
    assert result['empty_cast'] == []


def test_empty_cast(app):
    repo = app.state.repo
    story, scenes = book(repo, casts=(['Оля'], []))
    assert ages(repo, story, scenes)['empty_cast'] == [scenes[1].id]


def test_write_ages_appends_line(app):
    repo = app.state.repo
    story, scenes = book(repo)
    write_ages(repo, story.id, story.revision, {ids['Оля']: 'дорослий'})
    cards = {card['id']: card for card in read_character_material(repo, story.id)['cards']}
    texts = [item['text'] for item in cards[ids['Оля']]['entries']]
    assert texts == ['Доглядачка маяка.', 'Вік: дорослий']
    assert cards[ids['Оля']]['entries'][1]['availability'] == 'book_start'
    assert [item['text'] for item in cards[ids['Петро']]['entries']] == ['Рибалка.', 'Вік: 16']
    assert ages(repo, repo.get_story(story.id), scenes)['missing'] == []


def test_write_ages_stale_revision(app):
    client = TestClient(app, base_url='http://127.0.0.1')
    story, _ = book(app.state.repo)
    stale = client.post(f'/api/stories/{story.id}/onboarding/ages', json={'expected_revision': story.revision - 1,
                                                                          'ages': {ids['Оля']: 'дорослий'}})
    assert stale.status_code == 409


def test_endpoint_writes_and_answers(app):
    client = TestClient(app, base_url='http://127.0.0.1')
    story, scenes = book(app.state.repo)
    answer = client.post(f'/api/stories/{story.id}/onboarding/ages',
                         json={'expected_revision': story.revision, 'ages': {ids['Оля']: 'дорослий'}})
    assert answer.status_code == 200, answer.text
    assert answer.json()['ages']['missing'] == [] and answer.json()['revision'] > story.revision
    empty = client.post(f'/api/stories/{story.id}/onboarding/ages', json={'expected_revision': answer.json()['revision'],
                                                                          'ages': {ids['Оля']: '  '}})
    assert empty.status_code == 400 and empty.json()['detail'].endswith('Вкажіть вік або «дорослий»')


def test_scene_rating_override(app):
    repo = app.state.repo
    story, scenes = book(repo)
    first = repo.get_scene(scenes[0].id)
    repo.update_scene_rating(first.id, ContentRating(sexual=0, violence=0, themes=0), first.revision)
    result = ages(repo, story, [scenes[0]])
    assert result is None


def test_unreadable_age_refused(app):
    """Final review I-1: an age the safeguard cannot read is refused, not appended as one more unreadable line."""
    repo = app.state.repo
    story, _ = book(repo)
    with pytest.raises(ValueError, match='Вкажіть вік'):
        write_ages(repo, story.id, story.revision, {ids['Оля']: 'повнолітня'})


def test_unreadable_line_rewritten(app):
    """Final review I-1: the card's unreadable age line takes the new value instead of staying beside it."""
    repo = app.state.repo
    story, scenes = book(repo)
    cards = read_character_material(repo, story.id)['cards']
    olia = next(card for card in cards if card['id'] == ids['Оля'])
    olia['entries'].append(entry('o2', 'Вік: близько тридцяти'))
    save_character_material(repo, story.id, cards, repo.get_story(story.id).revision)
    story = repo.get_story(story.id)
    assert ages(repo, story, scenes)['missing'] == [{'card_id': ids['Оля'], 'name': 'Оля'}]
    write_ages(repo, story.id, story.revision, {ids['Оля']: '30'})
    olia = next(card for card in read_character_material(repo, story.id)['cards'] if card['id'] == ids['Оля'])
    assert [item['text'] for item in olia['entries']] == ['Доглядачка маяка.', 'Вік: 30']
    assert ages(repo, repo.get_story(story.id), scenes)['missing'] == []


def test_dangling_cast_id_is_not_an_age_field(app):
    # Wizard polish #7: a cast id with no card is a cast to fix, never an age input labelled with a raw id.
    repo = app.state.repo
    story, _ = book(repo, casts=())
    scene = repo.create_scene(story.id, SceneCreate(title='Розділ', character_ids=[ids['Оля'], 'gone-card']))
    found = ages(repo, story, [scene])
    assert [item['card_id'] for item in found['missing']] == [ids['Оля']]
    assert found['dangling'] == [{'card_id': 'gone-card', 'scene_ids': [scene.id]}]
