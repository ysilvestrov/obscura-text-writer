"""LOCATION-ENTRIES-S15: what of a contradiction reaches the next book of the series and the plan file."""
import pytest

from storygen.application.plan_export import plan_markdown
from storygen.authoring.imports import SourceFile, import_sources
from storygen.location_entries import Contradiction, EntrySource, LocationEntry
from storygen.storage import locations as places
from tests.series.test_series_locations import cards_of, entries, first_book, next_book, write


def table(id, text, origin, scene=None, sources=()):
    return LocationEntry(id=id, aspect='furniture', text=text, origin=origin, sources=list(sources),
                         availability='from_scene' if scene else 'timeless', available_from_scene_id=scene)


def contradict(repo, story, scene, merged, decision, **more):
    """The card «Дім» with an imported table, another one the prose of `scene` says and the texts `merged` of the author."""
    def action(db):
        id = places.ensure_locations(db, story.id, [('Дім',)])[0]
        rows = [table('a', 'круглий стіл', 'imported'),
                table('n', 'вузький стіл', 'memory', scene.id, [EntrySource(scene_id=scene.id, quote='стіл')]),
                *(table('m', text, 'author', scene.id) for text in merged)]
        record = Contradiction(id='k', aspect='furniture', entry_ids=['a', 'n'], by='author', decision=decision, **more)
        places._write(db, places.load_locations(db, story.id)[id].model_copy(update={'entries': rows, 'contradictions': [record]}))
    write(repo, action)


JOINED = ['два столи']
CASES = [
    ('open', {}, [], ['вузький стіл'], ['круглий стіл', 'вузький стіл (від сцени 2: Сцена 2)']),
    ('chosen', {'chosen_id': 'a'}, [], ['круглий стіл'], ['круглий стіл']),
    ('chosen', {'chosen_id': 'n'}, [], ['вузький стіл'], ['вузький стіл']),
    ('merged', {'merged_id': 'm'}, JOINED, ['два столи'], ['два столи']),
    ('both', {'merged_id': 'm'}, JOINED, ['круглий стіл', 'вузький стіл'], ['круглий стіл', 'вузький стіл (від сцени 2: Сцена 2)']),
]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision,more,merged,inherited,exported', CASES)
def test_the_next_book_and_the_plan_file_get_what_is_in_force(tmp_path, decision, more, merged, inherited, exported):
    repo, item, first, scenes = first_book(tmp_path)
    contradict(repo, first, scenes[1], merged, decision, **more)
    second = next_book(repo, item)
    assert entries(repo, second, 'Дім') == [('furniture', text) for text in inherited]
    assert [c.contradictions for c in cards_of(repo, second).values()] == [[]]
    text = plan_markdown(repo, first.id)[1].decode('utf-8')
    assert text.split('### Дім\n\n')[1].splitlines() == [f'- меблі: {line}' for line in exported]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_file_that_repeats_a_text_not_chosen_changes_nothing(tmp_path):
    repo, _, first, scenes = first_book(tmp_path)
    contradict(repo, first, scenes[1], [], 'chosen', chosen_id='n')
    before, revision = cards_of(repo, first), repo.get_story(first.id).revision
    file = SourceFile(name='місця.md', raw='## Дім\nмеблі: круглий стіл\n'.encode(), kind='source_locations')
    [item] = import_sources(repo, first.id, [file]).files
    assert (item.status, item.skipped_repeats) == ('imported', 1)
    assert (cards_of(repo, first), repo.get_story(first.id).revision) == (before, revision)
