"""STORY-LANGUAGE-S02: English stories get the English prompt set; Ukrainian prompts stay byte-for-byte (#32)."""
import hashlib
import json
import re
from importlib.resources import files
from types import SimpleNamespace

import pytest

from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.generation.context import build_context
from storygen.generation.prompts import role_prompt
from storygen.language import PROMPTS, load_prompt
from storygen.prompt_contracts import brief_introduced_contract, expected_contract, markdown_preservation
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.rating.instructions import higher_scenes_block, rating_block
from storygen.storage.repository import Repository
from tests.link_helpers import approve_links

CYRILLIC = re.compile('[Ѐ-ӿ]')

# SHA-256 prefixes of the Ukrainian prompts before #32; Ukrainian requests must not change.
UK_BASELINE = {
    'role:prepare': 'd33418790b6a0bb6',
    # CARD-PHRASING: the standard prompts are brief_v4, writer_v4 and assisted_writer_v2 (embody the card, do not retell it).
    # The previous texts stay pinned under their own keys.
    'role:brief': '7c531e2c7254444f',
    'role:draft': 'c9cf761d47f20efd',
    'brief_v3': '62689cc18f4538fb',
    'writer_v3': 'c015dab6fe0620eb',
    'brief_v2': '3bbf05d8d1f606c2',
    'writer_v1': 'ee176d3435113848',
    'writer_v2': '529d616e36b657dc',
    'role:edit:prose': '6c2fd38d50e1fd8a',
    'role:edit:patches': '4bdb0bdcdff5b486',
    # SCENE-OUTLINE-S06: errors-only (diff) is rewrite_editor_v2 with typography; v1 stays pinned for replay.
    'role:edit:diff': '0d9f42c6d2701e21',
    'rewrite_editor_v1': '5d1b6c79ae42a112',
    # MEMORY-002 (#365): the standard memory prompt is memory_delta_v5 (wire v5); v4 is no longer shipped.
    # MEMORY-002-S23: plus the sentence on an emptied carried / company slot.
    'role:memory': '17b5a2a7cd8a3d40',
    'assisted_writer_v1': '3922abece0145c4a',
    'assisted_writer_v2': 'bd7115338ab4d02e',
    'publication_metadata_v1': '437acd9305806407',
    'publication_metadata_v2': 'ed83df328420932c',  # R16-SUGGEST-S07: the idea and the coverage of a long book
    'markdown': '765b0f5d1cdaeaf3',
    'brief_contract': 'd90e6ef926f0ffba',
    'rating': '48a7f1766c500c59',
    'higher': '59a3e391542ee0b6',
}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def modes(edit_mode='prose'):
    return SimpleNamespace(edit_mode=edit_mode, memory_mode='evidence_delta')


def ukrainian_texts():
    out = {f'role:{stage}': role_prompt(stage, modes(), 'uk') for stage in ['prepare', 'brief', 'draft', 'memory']}
    out.update({f'role:edit:{mode}': role_prompt('edit', modes(mode), 'uk') for mode in ['prose', 'patches', 'diff']})
    out.update({key: load_prompt(key, 'uk') for key in UK_BASELINE if key in PROMPTS})
    out['markdown'] = markdown_preservation('uk')
    out['brief_contract'] = brief_introduced_contract('uk')
    out['rating'] = rating_block(ContentRating(sexual=1, violence=2, themes=0), 'uk')
    out['higher'] = higher_scenes_block([(2, ['sexual']), (4, ['violence', 'themes'])], 'uk')
    return out


@pytest.mark.req('STORY-LANGUAGE')
def test_ukrainian_prompts_unchanged():
    assert {key: digest(text) for key, text in ukrainian_texts().items()} == UK_BASELINE


@pytest.mark.req('STORY-LANGUAGE')
def test_registry_parity():
    resources = files('storygen.generation').joinpath('resources')
    for key, (package, name, languages) in PROMPTS.items():
        version = key.rsplit('_', 1)[1]
        assert 'uk' in languages, key
        for language in languages:
            text = files(package).joinpath('resources', f'{name}_{language}_{version}.txt').read_text(encoding='utf-8')
            if language == 'en':
                assert not CYRILLIC.search(text), f'{key}: Cyrillic in the English prompt'
    english = {path.name for path in resources.iterdir() if '_en_' in path.name}
    expected = {f'{name}_en_{key.rsplit("_", 1)[1]}.txt' for key, (package, name, languages) in PROMPTS.items()
                if 'en' in languages and package == 'storygen.generation'}
    assert english == expected


@pytest.mark.req('STORY-LANGUAGE')
def test_english_fragments_have_no_cyrillic():
    english = [role_prompt(stage, modes(), 'en') for stage in ['prepare', 'brief', 'draft', 'memory']]
    english += [role_prompt('edit', modes(mode), 'en') for mode in ['prose', 'patches', 'diff']]
    english += [markdown_preservation('en'), brief_introduced_contract('en'),
                rating_block(ContentRating(sexual=2, violence=1, themes=0), 'en'),
                higher_scenes_block([(2, ['sexual']), (4, ['violence', 'themes'])], 'en')]
    for text in english:
        assert text and not CYRILLIC.search(text)


@pytest.mark.req('STORY-LANGUAGE')
def test_evaluator_has_no_english_prompt():
    assert load_prompt('evaluator_v1', 'uk')
    with pytest.raises(ValueError):
        load_prompt('evaluator_v1', 'en')
    with pytest.raises(ValueError):
        load_prompt('no_such_v1', 'uk')


def english_story(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Tide', language='en'))
    scene = repo.create_scene(story.id, SceneCreate(title='Arrival', beats='Anna waits at the pier.'))
    return repo, story, repo.get_scene(scene.id)


def role(**values):
    return RoleSettings(provider=ProviderSettings(model='test'), **{'context_tokens': 262144, **values})


@pytest.mark.req('STORY-LANGUAGE')
def test_english_story_gets_english_brief_prompt(tmp_path):
    repo, story, scene = english_story(tmp_path)
    context = build_context(repo, scene.id, 'brief', role())
    assert context.system_text.startswith(load_prompt('brief_v4', 'en'))
    assert not CYRILLIC.search(context.system_text)


@pytest.mark.req('STORY-LANGUAGE')
def test_custom_prompt_kept_in_english_story(tmp_path):
    repo, story, scene = english_story(tmp_path)
    draft = repo.save_version(story.id, scene.id, 'draft', 'Anna waits.', [])
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)
    settings = role(edit_mode='patches')
    prompt = repo.save_version(story.id, None, 'prompt', 'Власна редактура автора.', [],
                               prompt_contract=expected_contract('edit', settings))
    context = build_context(repo, scene.id, 'edit', settings.model_copy(update={'prompt_version_id': prompt.id}))
    assert context.system_text.startswith('Власна редактура автора.')


# SHA-256 prefixes of composed Ukrainian system messages, computed on 3d53405 (before #32) for this exact world.
# brief: brief_v4, draft: writer_v4, rewrite: assisted_writer_v2 (CARD-PHRASING).
UK_COMPOSED = {'brief': 'd94b83f781635658', 'draft': 'd9f9a22c6abe98ff', 'edit:prose': '0dc1fc7617be6fee',
               'edit:patches': '6c75942798c4c7f9', 'edit:diff': '741b53530766c35b', 'memory': '17b5a2a7cd8a3d40',
               'rewrite': '6705063735505f18'}


@pytest.mark.req('STORY-LANGUAGE')
def test_ukrainian_composed_system_messages_unchanged(tmp_path):
    from storygen.memory.journal import MemoryJournal, _add_event
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Маяк'))
    story = repo.update_story_rating(story.id, ContentRating(sexual=0, violence=1, themes=1), story.revision)
    first = repo.create_scene(story.id, SceneCreate(title='Дім', beats='Анна вдома.', character_ids=['A']))
    second = repo.create_scene(story.id, SceneCreate(title='Пристань', beats='Анна чекає.', character_ids=['A']))
    prose = repo.save_version(story.id, first.id, 'manual', 'Анна вдома.', [])
    repo.set_head(first.id, 'prose', prose.id, repo.get_scene(first.id).revision)
    journal = MemoryJournal(schema_version=3, source_prose_ids=[prose.id], events=[_add_event('facts', 'Маяк на мапі', prose.id, 'вдома', 0)])
    memory = repo.save_version(story.id, first.id, 'memory', journal.model_dump_json(), [prose.id])
    repo.set_head(first.id, 'memory', memory.id, repo.get_scene(first.id).revision)
    brief = repo.save_version(story.id, second.id, 'brief', '{"objective":"Чекає","beats":["Чекає"],"constraints":[],"proposed_changes":[]}', [])
    repo.set_head(second.id, 'brief', brief.id, repo.get_scene(second.id).revision)
    draft = repo.save_version(story.id, second.id, 'draft', 'Анна чекала.', [brief.id])
    repo.set_head(second.id, 'draft', draft.id, repo.get_scene(second.id).revision)
    prose2 = repo.save_version(story.id, second.id, 'manual', 'Анна чекала.', [draft.id])
    repo.set_head(second.id, 'prose', prose2.id, repo.get_scene(second.id).revision)
    approve_links(repo, story.id)
    cases = {'brief': ('brief', {}), 'draft': ('draft', {}), 'edit:prose': ('edit', {}),
             'edit:patches': ('edit', {'edit_mode': 'patches'}), 'edit:diff': ('edit', {'edit_mode': 'diff'}),
             'memory': ('memory', {}), 'rewrite': ('rewrite', {})}
    found = {}
    for key, (stage, values) in cases.items():
        extra = {'editor_source_id': draft.id} if stage == 'rewrite' else {}
        found[key] = digest(build_context(repo, second.id, stage, role(**values), **extra).system_text)
    assert found == UK_COMPOSED
