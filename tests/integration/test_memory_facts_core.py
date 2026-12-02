"""MEMORY-FACTS-S08: the stable-facts layer from the preview to a restored backup (neutral texts, a fake model)."""
import pytest

from storygen.generation.facts_plan import facts_plan
from storygen.memory.journal import MemoryJournal
from storygen.storage.backup import create_backup, restore_backup
from storygen.storage.integrity import check_integrity
from storygen.storage.repository import Repository
from tests.generation.test_audit_run import drive
from tests.generation.test_facts_plan import book
from tests.generation.test_facts_run import Reader, asked, layers, start, text
from tests.link_helpers import approve_links
from tests.storage.test_memory_facts_store import set_memory, set_prose, world


@pytest.mark.req('MEMORY-FACTS')
def test_core_end_to_end(tmp_path):
    repo, story, scenes = book(tmp_path / 'data')
    for scene_id in scenes:
        for kind, body in (('brief', '{"objective":"День","beats":[],"constraints":[],"proposed_changes":[]}'), ('draft', 'Чернетка.')):
            ref = repo.save_version(story, scene_id, kind, body, [])
            repo.set_head(scene_id, kind, ref.id, repo.get_scene(scene_id).revision)
    approve_links(repo, story)
    before = world(repo, story)
    assert facts_plan(repo, story)['scenes'] == scenes
    worker, run = start(repo, story, gateway := Reader())
    assert drive(worker, run.id).state == 'completed' and asked(gateway) == scenes
    assert layers(repo, story) == {s: [text(s)] for s in scenes}
    assert world(repo, story) == before
    assert facts_plan(repo, story)['scenes'] == []

    set_prose(repo, repo.get_scene(scenes[1]), 'Анна йде. Том удома.')
    assert facts_plan(repo, story)['scenes'] == [scenes[1]]
    ids = [repo.get_scene(s).heads['prose'] for s in scenes]
    for n, scene_id in enumerate(scenes[1:], 2):  # the later requests need the memory of the new prose
        set_memory(repo, repo.get_scene(scene_id), MemoryJournal(schema_version=3, source_prose_ids=ids[:n]), ids[:n])
    approve_links(repo, story)
    edited = world(repo, story)
    worker, run = start(repo, story, gateway := Reader(), request_id='again')
    assert drive(worker, run.id).state == 'completed' and asked(gateway) == [scenes[1]]
    assert world(repo, story) == edited
    kept = layers(repo, story)
    assert kept == {s: [text(s)] for s in scenes}

    assert check_integrity(repo.root).issues == []
    restored = Repository(restore_backup(create_backup(repo.root, tmp_path / 'backups'), tmp_path / 'restored'))
    assert layers(restored, story) == kept and world(restored, story) == edited
    assert check_integrity(restored.root).issues == []
