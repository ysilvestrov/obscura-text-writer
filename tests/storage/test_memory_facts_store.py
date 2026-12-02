"""MEMORY-FACTS-S02: effective records, the head of the layer and the removed records; Ф1 and Ф3 (neutral texts)."""
import pytest

from storygen.domain import RevisionConflict, SceneCreate, StoryCreate
from storygen.generation.audit_context import build_audit_context
from storygen.generation.context import build_context
from storygen.memory.facts_models import FactsSettings, MemoryFacts
from storygen.memory.forwarding import memory_view_from_view
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.storage.links import scene_validity
from storygen.storage.memory_facts import lineage_facts, publish_memory_facts, scene_facts, set_fact_removed
from storygen.storage.repository import Repository
from tests.generation.test_audit_context import auditor
from tests.link_helpers import approve_links

P1 = 'Том — брат Анни. Млин стоїть у Фордгемі. Еллі дев’ять років.'
P2 = 'Анна йде до млина.'


def role():
    return RoleSettings(provider=ProviderSettings(model='fake'), memory_mode='evidence_delta', context_tokens=262144)


def event(scene, prose_id, text, quote, **kwargs):
    return _add_event('facts', text, prose_id, quote, 0, scene_id=scene.id, **kwargs)


def set_prose(repo, scene, text):
    prose = repo.save_version(scene.story_id, scene.id, 'manual', text, [])
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    return prose


def set_memory(repo, scene, journal, refs):
    ref = repo.save_version(scene.story_id, scene.id, 'memory', journal.model_dump_json(), refs)
    repo.set_head(scene.id, 'memory', ref.id, repo.get_scene(scene.id).revision)


def book(tmp_path, own=(), later=()):
    """Two scenes with prose, briefs, drafts and memory; `own`/`later` are (text, quote) facts of P1 each journal has."""
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга'))
    s1, s2 = (repo.create_scene(story.id, SceneCreate(title=t, beats='Вдома')) for t in ('1', '2'))
    p1, p2 = set_prose(repo, s1, P1), set_prose(repo, s2, P2)
    j1 = MemoryJournal(schema_version=3, source_prose_ids=[p1.id], events=[event(s1, p1.id, *row) for row in own])
    set_memory(repo, s1, j1, [p1.id])
    j2 = MemoryJournal(schema_version=3, source_prose_ids=[p1.id, p2.id], events=[event(s1, p1.id, *row) for row in [*own, *later]])
    set_memory(repo, s2, j2, [p1.id, p2.id])
    for scene in (s1, s2):
        brief = repo.save_version(story.id, scene.id, 'brief', '{"objective":"День","beats":[],"constraints":[],"proposed_changes":[]}', [])
        repo.set_head(scene.id, 'brief', brief.id, repo.get_scene(scene.id).revision)
        draft = repo.save_version(story.id, scene.id, 'draft', 'Чернетка.', [])
        repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)
    approve_links(repo, story.id)
    return repo, story.id, repo.get_scene(s1.id), repo.get_scene(s2.id)


TOM, MILL, AGE = (('Том — брат Анни', 'Том — брат Анни.'), ('Млин у Фордгемі', 'Млин стоїть у Фордгемі.'), ('Еллі 9 років', 'Еллі дев’ять років.'))


def layer(repo, scene, rows=(TOM, MILL), publish=True, **kwargs):
    prose_id = repo.get_scene(scene.id).heads['prose']
    facts = MemoryFacts(prose_version_id=prose_id, pass_id='x', settings=FactsSettings(provider='p', model='m'),
                        events=[event(scene, prose_id, *row, **kwargs) for row in rows])
    ref = repo.save_version(scene.story_id, scene.id, 'memory_facts', facts.model_dump_json(), [])
    if publish:
        assert publish_memory_facts(repo, scene.story_id, scene.id, ref.id, prose_id, repo.get_story(scene.story_id).revision)
    return facts, ref


def read(repo, scene):
    view = repo.context_view(scene.story_id)
    return scene_facts(view, view.peek_scene(scene.id))


def texts(events):
    return [e.text for e in events]


def remove(repo, scene, claim_id, removed=True):
    return set_fact_removed(repo, scene.story_id, scene.id, claim_id, removed, repo.get_story(scene.story_id).revision)


@pytest.mark.req('MEMORY-FACTS')
def test_fresh_layer_is_effective(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    assert read(repo, s1) == type(read(repo, s1))(s1.id, False)
    facts, _ = layer(repo, s1)
    found = read(repo, s1)
    assert found.fresh and found.events == facts.events and found.removed == []
    view = repo.context_view(story)
    scenes = view.list_scenes(story)
    assert [(f.scene_id, f.events) for f in lineage_facts(view, view.get_story(story), scenes, scenes[1])] == [(s1.id, facts.events)]
    assert lineage_facts(view, view.get_story(story), scenes, scenes[0]) == []


@pytest.mark.req('MEMORY-FACTS')
def test_prose_edit_keeps_only_facts_with_surviving_quotes(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1)
    set_prose(repo, s1, P1.replace('Фордгемі', 'Ранкорні'))
    found = read(repo, s1)
    assert not found.fresh and texts(found.events) == [TOM[0]]


@pytest.mark.req('MEMORY-FACTS')
def test_missing_supporting_quote_drops_the_fact(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1, rows=(TOM,), supporting=('Еллі дев’ять років.',))
    set_prose(repo, s1, P1.replace('дев’ять', 'десять'))
    assert read(repo, s1).events == []


@pytest.mark.req('MEMORY-FACTS')
def test_claim_in_own_or_later_journal_wins(tmp_path):
    repo, story, s1, s2 = book(tmp_path, own=[TOM], later=[MILL])
    layer(repo, s1, rows=(TOM, MILL, AGE))
    assert texts(read(repo, s1).events) == [AGE[0]]


@pytest.mark.req('MEMORY-FACTS')
def test_claim_in_earlier_journal_does_not_hide(tmp_path):
    repo, story, s1, s2 = book(tmp_path, own=[TOM])
    prose_id = s2.heads['prose']
    claim = event(s1, s1.heads['prose'], *TOM).claim_id
    set_memory(repo, s2, MemoryJournal(schema_version=3, source_prose_ids=[s1.heads['prose'], prose_id]), [s1.heads['prose'], prose_id])
    made = event(s2, prose_id, 'Анна йде', 'Анна йде').model_copy(update={'claim_id': claim})
    facts = MemoryFacts(prose_version_id=prose_id, pass_id='x', settings=FactsSettings(provider='p', model='m'), events=[made])
    ref = repo.save_version(story, s2.id, 'memory_facts', facts.model_dump_json(), [])
    publish_memory_facts(repo, story, s2.id, ref.id, prose_id, repo.get_story(story).revision)
    assert texts(read(repo, s2).events) == ['Анна йде']


@pytest.mark.req('MEMORY-FACTS')
def test_removed_fact_absent_from_events_but_listed_and_returns(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    facts, _ = layer(repo, s1)
    claim = facts.events[0].claim_id
    revision = remove(repo, s1, claim).revision
    found = read(repo, s1)
    assert texts(found.events) == [MILL[0]] and texts(found.removed) == [TOM[0]]
    assert remove(repo, s1, claim).revision == revision, 'a repeat changes nothing'
    remove(repo, s1, claim, removed=False)
    assert read(repo, s1).removed == [] and repo.get_story(story).memory_facts_removed == []
    assert remove(repo, s1, claim, removed=False).revision == revision + 1, 'nothing to return'


@pytest.mark.req('MEMORY-FACTS')
def test_removal_is_by_claim_only(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    other = ('Анна має брата', TOM[1])
    facts, _ = layer(repo, s1, rows=(TOM, other))
    remove(repo, s1, facts.events[0].claim_id)
    assert (texts(read(repo, s1).events), texts(read(repo, s1).removed)) == ([other[0]], [TOM[0]])
    remove(repo, s1, facts.events[1].claim_id)
    remove(repo, s1, facts.events[0].claim_id, removed=False)
    assert (texts(read(repo, s1).events), texts(read(repo, s1).removed)) == ([TOM[0]], [other[0]])
    layer(repo, s1, rows=(TOM, ('Анна — сестра Тома', TOM[1]), other))  # a reworded record of a new pass is a new record
    assert texts(read(repo, s1).events) == [TOM[0], 'Анна — сестра Тома'] and texts(read(repo, s1).removed) == [other[0]]


@pytest.mark.req('MEMORY-FACTS')
def test_only_a_known_fact_can_be_removed(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    facts, _ = layer(repo, s1)
    for scene, claim in ((s1, 'unknown'), (s2, facts.events[0].claim_id)):
        with pytest.raises(ValueError, match='Запису немає в доповненні'):
            remove(repo, scene, claim)
    with pytest.raises(RevisionConflict):
        set_fact_removed(repo, story, s1.id, facts.events[0].claim_id, True, repo.get_story(story).revision - 1)


@pytest.mark.req('MEMORY-FACTS')
def test_publish_refuses_changed_prose(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    _, ref = layer(repo, s1, publish=False)
    old = s1.heads['prose']
    set_prose(repo, s1, P1 + ' Ще.')
    before = repo.get_story(story).model_dump_json()
    assert publish_memory_facts(repo, story, s1.id, ref.id, old, repo.get_story(story).revision) is None
    assert repo.get_story(story).model_dump_json() == before


@pytest.mark.req('MEMORY-FACTS')
def test_publish_conflict_on_revision_and_foreign_version(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    _, ref = layer(repo, s1, publish=False)
    revision = repo.get_story(story).revision
    with pytest.raises(RevisionConflict):
        publish_memory_facts(repo, story, s1.id, ref.id, s1.heads['prose'], revision + 1)
    for scene, version in ((s2, ref.id), (s1, s1.heads['prose'])):
        with pytest.raises(ValueError):
            publish_memory_facts(repo, story, scene.id, version, repo.get_scene(scene.id).heads['prose'], revision)


@pytest.mark.req('MEMORY-FACTS')
def test_empty_pass_result_is_published_and_fresh(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1, rows=())
    found = read(repo, s1)
    assert found.fresh and found.events == []


@pytest.mark.req('MEMORY-FACTS')
def test_trashed_and_restored_scene_keeps_its_layer(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    facts, ref = layer(repo, s2, rows=(('Анна йде', 'Анна йде'),))
    repo.set_scene_trashed(story, s2.id, repo.get_scene(s2.id).revision, False)
    assert publish_memory_facts(repo, story, s2.id, ref.id, s2.heads['prose'], repo.get_story(story).revision) is None
    repo.set_scene_trashed(story, s2.id, repo.get_scene(s2.id, include_trashed=True).revision, True)
    assert read(repo, s2).events == facts.events


def world(repo, story):
    """Everything Ф1 promises not to depend on the layer."""
    view = repo.context_view(story)
    found = {}
    for scene in view.list_scenes(story):
        for stage in ('brief', 'draft', 'edit', 'memory'):
            bundle = build_context(repo, scene.id, stage, role())
            found[scene.id, stage] = (bundle.fingerprint, bundle.system_text, bundle.user_text, bundle.dependency_snapshot)
        for link in ('brief', 'prose', 'memory'):
            bundle = build_audit_context(repo, scene.id, link)
            found[scene.id, 'audit', link] = (bundle.fingerprint, bundle.system_text, bundle.user_text, bundle.input_refs, bundle.fragments)
        found[scene.id, 'validity'] = scene_validity(view, scene.id)
        found[scene.id, 'review'] = (scene.needs_review, scene.revision, scene.heads, view.effective_scene(scene.id).needs_review)
        rows = memory_view_from_view(view, scene.id)
        found[scene.id, 'rows'] = (rows['rows'], rows['fingerprint'])
    found['stale'] = {v: view.is_stale(v) for v, ref in view.versions.items() if ref.kind != 'memory_facts'}
    return found


@pytest.mark.req('MEMORY-FACTS')
def test_layer_changes_no_request_staleness_or_validity(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    auditor(repo, repo.get_story(story))
    before = world(repo, story)
    facts, _ = layer(repo, s1)
    layer(repo, s2, rows=(('Анна йде', 'Анна йде'),))
    assert world(repo, story) == before
    remove(repo, s1, facts.events[0].claim_id)
    assert world(repo, story) == before


@pytest.mark.req('MEMORY-FACTS')
def test_prose_edit_acts_the_same_with_a_layer(tmp_path):
    states = []
    for root, with_layer in ((tmp_path / 'plain', False), (tmp_path / 'layer', True)):
        repo, story, s1, s2 = book(root)
        if with_layer:
            layer(repo, s1)
        set_prose(repo, s1, P1.replace('Фордгемі', 'Ранкорні'))
        view = repo.context_view(story)
        states.append([(scene_validity(view, s.id), s.needs_review, {h: view.is_stale(v) for h, v in s.heads.items()})
                       for s in view.list_scenes(story)])
    assert states[0] == states[1]
