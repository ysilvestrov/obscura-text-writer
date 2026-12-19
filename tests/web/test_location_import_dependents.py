"""VALID-CARDS (import), spec 2026-12-19 §2: an import of `locations.md` returns the scenes with a brief whose shown
entries it changed and the cards it gave entries, by the rule of the Locations page, and keeps both out of the journal."""
import json

import pytest

from tests.web.test_location_entries_api import book, entries, lid, revision


def send(client, story, text, name='locations.md'):
    response = client.post(f'/api/stories/{story.id}/sources',
                           files=[('locations', (name, text.encode('utf-8'), 'text/markdown'))])
    return response.status_code, response.json()


def dependents(data):
    file = data['files'][0]
    return file['status'], file['dependent_scene_ids'], file['changed_locations']


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_entry_of_the_scene_place_makes_the_scene_with_a_brief_dependent(tmp_path):
    client, repo, story, s1, _ = book(tmp_path)
    status, data = send(client, story, '## Дім / Кухня\nПокриття підлоги: плитка\n')
    assert status == 200
    assert dependents(data) == ('imported', [s1.id], [{'id': lid(story, 'Дім', 'Кухня'), 'path': 'Дім / Кухня'}])


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_page_gives_the_same_scene_for_the_same_entry(tmp_path):
    client, repo, story, s1, _ = book(tmp_path)
    response = client.post(entries(story, lid(story, 'Дім', 'Кухня')),
                           json={'aspect': 'floor', 'text': 'плитка', 'availability': 'timeless',
                                 'expected_revision': revision(repo, story)})
    assert response.json()['dependent_scene_ids'] == [s1.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_ancestor_entry_makes_the_scene_dependent(tmp_path):
    client, repo, story, s1, _ = book(tmp_path)
    _, data = send(client, story, '## Дім\nСтіни: білі\n')
    assert dependents(data) == ('imported', [s1.id], [{'id': lid(story, 'Дім'), 'path': 'Дім'}])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_repeat_of_the_same_file_has_no_dependents(tmp_path):
    client, repo, story, s1, _ = book(tmp_path)
    send(client, story, '## Дім / Кухня\nПокриття підлоги: плитка\n')
    _, data = send(client, story, '## Дім / Кухня\nПокриття підлоги: плитка\n')
    assert dependents(data) == ('imported', [], [])
    assert data['files'][0]['skipped_repeats'] == 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_conflict_alone_changes_nothing_shown(tmp_path):
    client, repo, story, s1, _ = book(tmp_path)
    send(client, story, '## Дім / Кухня\nПокриття підлоги: плитка\n')
    _, data = send(client, story, '## Дім / Кухня\nПокриття підлоги: лінолеум\n')
    assert dependents(data) == ('imported', [], [])
    assert data['files'][0]['conflicts'] == 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_without_a_brief_is_not_dependent(tmp_path):
    client, repo, story, _, _ = book(tmp_path)
    _, data = send(client, story, '## Ліс\nЗагальне: соснова тиша\n')
    assert dependents(data) == ('imported', [], [{'id': lid(story, 'Ліс'), 'path': 'Ліс'}])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_new_card_without_scenes_gives_no_dependents(tmp_path):
    client, repo, story, _, _ = book(tmp_path)
    _, data = send(client, story, '## Сад\nМеблі: лавка\n')
    assert dependents(data) == ('imported', [], [{'id': lid(story, 'Сад'), 'path': 'Сад'}])


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_entry_the_2000_limit_drops_gives_no_dependents(tmp_path):
    client, repo, story, s1, _ = book(tmp_path)
    send(client, story, '## Дім / Кухня\nЗагальне: ' + 'а' * 1995 + '\n')
    _, data = send(client, story, '## Дім\nЗагальне: історія будинку\n')
    assert dependents(data) == ('imported', [], [{'id': lid(story, 'Дім'), 'path': 'Дім'}])


@pytest.mark.req('LOCATION-ENTRIES')
def test_changed_cards_follow_the_file_order(tmp_path):
    client, repo, story, s1, _ = book(tmp_path)
    _, data = send(client, story, '## Сад\nМеблі: лавка\n## Дім / Кухня\nМеблі: стіл\n## Дім\nСтіни: білі\n')
    assert [c['path'] for c in data['files'][0]['changed_locations']] == ['Сад', 'Дім / Кухня', 'Дім']
    assert data['files'][0]['dependent_scene_ids'] == [s1.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_refused_file_has_no_dependents(tmp_path):
    client, repo, story, _, _ = book(tmp_path)
    text = '## Дім / Кухня\n' + ''.join(f'Меблі: річ {n}\n' for n in range(201))
    status, data = send(client, story, text)
    assert status == 400
    assert dependents(data) == ('failed', [], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_journal_row_keeps_neither_field(tmp_path):
    client, repo, story, s1, _ = book(tmp_path)
    send(client, story, '## Дім / Кухня\nПокриття підлоги: плитка\n')
    with repo.db.connection() as db:
        rows = [json.loads(r[0]) for r in db.execute('SELECT payload FROM source_files WHERE story_id=?', (story.id,))]
    assert [sorted(set(row) & {'dependent_scene_ids', 'changed_locations'}) for row in rows] == [[]]
