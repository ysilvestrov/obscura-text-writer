"""MEMORY-FACTS-S07: the rows of the stable-facts layer in the memory table (neutral texts)."""
import pytest

from storygen.memory.forwarding import memory_view
from tests.storage.test_memory_facts_store import MILL, P1, TOM, book, layer, remove, set_prose


def rows(repo, scene):
    return [(r['text'], r['source_scene'], r['removed']) for r in memory_view(repo, scene.id)['fact_rows']]


@pytest.mark.req('MEMORY-FACTS')
def test_rows_of_the_lineage_and_the_scene_itself(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    assert rows(repo, s2) == []
    facts, _ = layer(repo, s1)
    layer(repo, s2, rows=(('Анна ходить', 'Анна йде до млина.'),))
    assert rows(repo, s1) == [(TOM[0], 1, False), (MILL[0], 1, False)]
    assert rows(repo, s2) == [(TOM[0], 1, False), (MILL[0], 1, False), ('Анна ходить', 2, False)]
    assert memory_view(repo, s2.id)['fact_rows'][0] == {
        'claim_id': facts.events[0].claim_id, 'scene_id': s1.id, 'text': TOM[0], 'quote': TOM[1], 'supporting_quotes': [],
        'source_scene': 1, 'source_title': '1', 'removed': False}


@pytest.mark.req('MEMORY-FACTS')
def test_removed_row_keeps_its_place(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    facts, _ = layer(repo, s1)
    remove(repo, s1, facts.events[0].claim_id)
    assert rows(repo, s2) == [(TOM[0], 1, True), (MILL[0], 1, False)]


@pytest.mark.req('MEMORY-FACTS')
def test_stale_layer_shows_only_effective_records(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1)
    set_prose(repo, s1, P1.replace('Фордгемі', 'Ранкорні'))
    assert rows(repo, s1) == [(TOM[0], 1, False)]


@pytest.mark.req('MEMORY-FACTS')
def test_journal_rows_do_not_depend_on_the_layer(tmp_path):
    repo, story, s1, s2 = book(tmp_path, own=(TOM,))
    before = memory_view(repo, s2.id)
    layer(repo, s1, rows=(MILL,))
    after = memory_view(repo, s2.id)
    assert (after['rows'], after['fingerprint']) == (before['rows'], before['fingerprint']) and before['rows']


@pytest.mark.req('MEMORY-FACTS')
def test_view_without_a_memory_head(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        scene = repo.get_scene(s1.id)
        repo._save_scene(db, scene.model_copy(update={'heads': {'prose': scene.heads['prose']}}))
    view = memory_view(repo, s1.id)
    assert view['rows'] == [] and len(view['fact_rows']) == 2
    assert view['story_revision'] == repo.get_story(story).revision


@pytest.mark.req('MEMORY-FACTS')
def test_mcp_view_has_no_fact_rows(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1)
    assert 'fact_rows' not in memory_view(repo, s1.id, place_details=False)
