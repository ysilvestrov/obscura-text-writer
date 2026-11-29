"""MEMORY-ENTITIES-S09: thread participants in the memory catalog and the warning on a closure outside the thread's people."""
import json

import pytest

from storygen.domain import MemoryEntityMark, SceneCreate, StoryCreate
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.memory.projection import memory_catalog_v4
from storygen.storage.repository import Repository


def test_catalog_shows_thread_participants_only_when_present():
    with_people = _add_event('open_threads', 'Чи напише Aia?', 'p1', 'q', 0, participant_ids=['B2', 'A2'])
    bare = _add_event('open_threads', 'Хто стукав?', 'p1', 'q2', 0)
    journal = MemoryJournal(schema_version=4, source_prose_ids=['p1'], events=[with_people, bare])
    threads = json.loads(memory_catalog_v4(journal, [], {}))['threads']
    assert threads == [{'claim_id': with_people.claim_id, 'text': 'Чи напише Aia?', 'participant_ids': ['B2', 'A2']},
                       {'claim_id': bare.claim_id, 'text': 'Хто стукав?'}]


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_prompt_requires_evidence_about_thread_participants(language):
    from storygen.generation.prompts import load_prompt
    text = load_prompt('memory_delta_v5', language)
    assert 'participant_ids' in text.split('threads:', 1)[1].split('\n\n', 1)[0]


CARDS = [('R', 'Борис'), ('BOT', 'Айя-бот'), ('F', 'Boris'), ('FA', 'Aia')]


def book(tmp_path, casts=(['R', 'BOT'], ['F', 'FA'])):
    """Two scenes: the thread opens in the first (real world), the second (the novel inside the story) closes it."""
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Агенти'))
    data = [dict(schema_version=2, id=i, name=n, entries=[dict(id='e' + i, text='Опис', availability='timeless', origin='author')])
            for i, n in CARDS]
    cards = repo.save_version(story.id, None, 'character_cards', json.dumps(data, ensure_ascii=False), []).id
    repo.publish_story_material(story.id, 'characters_version_id', cards, repo.get_story(story.id).revision)
    s1, s2 = (repo.create_scene(story.id, SceneCreate(title=f'С{i}', character_ids=cast)) for i, cast in enumerate(casts, 1))
    p1 = repo.save_version(story.id, s1.id, 'manual', 'Чи напише вона йому?', [])
    p2 = repo.save_version(story.id, s2.id, 'manual', 'Aia написала Boris.', [])
    return repo, repo.get_story(story.id), repo.get_scene(s1.id), repo.get_scene(s2.id), p1.id, p2.id


def guard(repo, story, scene, before, closed):
    from storygen.memory.thread_guard import foreign_closures
    return foreign_closures(repo.context_view(story.id), repo.get_story(story.id), scene, before, closed)


@pytest.mark.req('MEMORY-ENTITIES')
def test_thread_without_participants_falls_back_to_opening_scene_cast(tmp_path):
    repo, story, s1, s2, p1, _ = book(tmp_path)
    thread = _add_event('open_threads', 'Чи напише Айя Борису?', p1, 'Чи напише вона йому?', 0)
    before = MemoryJournal(schema_version=3, source_prose_ids=[p1], events=[thread])
    assert guard(repo, story, s2, before, [thread.claim_id]) == {thread.claim_id: ['R', 'BOT']}


@pytest.mark.req('MEMORY-ENTITIES')
def test_participants_decide_and_overlap_is_silent(tmp_path):
    repo, story, s1, s2, p1, _ = book(tmp_path)
    real = _add_event('open_threads', 'Лінія реальних', p1, 'Чи напише вона йому?', 0, participant_ids=['R'])
    novel = _add_event('open_threads', 'Лінія повісті', p1, 'Чи напише вона йому?', 0, participant_ids=['FA'])
    before = MemoryJournal(schema_version=4, source_prose_ids=[p1], events=[real, novel])
    # The novel thread opened in a real-world scene, but its participant is in the closing scene: no warning.
    assert guard(repo, story, s2, before, [real.claim_id, novel.claim_id]) == {real.claim_id: ['R']}


@pytest.mark.req('MEMORY-ENTITIES')
def test_overlay_participants_and_deleted_cards(tmp_path):
    repo, story, s1, s2, p1, _ = book(tmp_path, casts=(['R', 'GONE'], ['F', 'FA']))
    thread = _add_event('open_threads', 'Лінія', p1, 'Чи напише вона йому?', 0)
    before = MemoryJournal(schema_version=3, source_prose_ids=[p1], events=[thread])
    # A deleted card of the opening cast never reaches the warning.
    assert guard(repo, story, s2, before, [thread.claim_id]) == {thread.claim_id: ['R']}
    # An overlay mark replaces the fallback: Aia is in the closing scene, so nothing is reported.
    repo.set_head(s1.id, 'prose', p1, repo.get_scene(s1.id).revision)
    memory = repo.save_version(story.id, s1.id, 'memory', before.model_dump_json(), [p1])
    repo.set_head(s1.id, 'memory', memory.id, repo.get_scene(s1.id).revision)
    repo.update_memory_entities(story.id, thread.claim_id, ['FA'], [], repo.get_story(story.id).revision)
    assert guard(repo, story, s2, before, [thread.claim_id]) == {}


@pytest.mark.req('MEMORY-ENTITIES')
def test_no_cast_means_no_judgement(tmp_path):
    repo, story, s1, s2, p1, _ = book(tmp_path, casts=([], ['F', 'FA']))
    thread = _add_event('open_threads', 'Лінія', p1, 'Чи напише вона йому?', 0)
    before = MemoryJournal(schema_version=3, source_prose_ids=[p1], events=[thread])
    assert guard(repo, story, s2, before, [thread.claim_id]) == {}
    repo2, story2, _, t2, q1, _ = book(tmp_path / 'b', casts=(['R'], []))
    thread2 = _add_event('open_threads', 'Лінія', q1, 'Чи напише вона йому?', 0)
    before2 = MemoryJournal(schema_version=3, source_prose_ids=[q1], events=[thread2])
    assert guard(repo2, story2, t2, before2, [thread2.claim_id]) == {}


@pytest.mark.req('MEMORY-ENTITIES')
def test_memory_stage_and_core_review_warn_about_foreign_closure(tmp_path):
    from storygen.memory.core_review import core_review
    from tests.link_helpers import approve_links
    from tests.memory.test_core_review import run_memory
    from tests.memory.wire_helpers import v4_response
    repo, story, s1, s2, p1, p2 = book(tmp_path)
    repo.set_head(s1.id, 'prose', p1, repo.get_scene(s1.id).revision)
    thread = _add_event('open_threads', 'Чи напише Айя Борису?', p1, 'Чи напише вона йому?', 0)
    journal = MemoryJournal(schema_version=3, source_prose_ids=[p1], events=[thread])
    memory = repo.save_version(story.id, s1.id, 'memory', journal.model_dump_json(), [p1])
    repo.set_head(s1.id, 'memory', memory.id, repo.get_scene(s1.id).revision)
    repo.set_head(s2.id, 'prose', p2, repo.get_scene(s2.id).revision)
    approve_links(repo, story.id)
    closed = {thread.claim_id: {'status': 'closed', 'resolution': 'Aia написала Boris', 'evidence_ids': ['f000001']}}
    attempt = run_memory(repo, repo.get_scene(s2.id), v4_response({}, closed))
    assert attempt.context['memory_warnings'] == [
        'Лінію «Чи напише Айя Борису?» закрито в сцені без її учасників (Борис, Айя-бот). Перевірте розв’язку в панелі «Зміни».']
    (row,) = core_review(repo, s2.id)['threads']
    assert row['status'] == 'closed'
    assert row['foreign_participants'] == [{'id': 'R', 'name': 'Борис'}, {'id': 'BOT', 'name': 'Айя-бот'}]
