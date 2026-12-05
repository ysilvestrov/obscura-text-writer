"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 5): the built-in sample for a person without a manuscript."""
import re
from importlib import resources

import pytest

from storygen.onboarding.first_scenes import first_scenes
from storygen.onboarding.sample import import_sample
from storygen.storage.long_prose_trial import trial_state
from tests.onboarding.test_route_apply import client, with_route  # noqa: F401 (fixture)

ZERO = {'sexual': 0, 'violence': 0, 'themes': 0}
HEADING = {'uk': re.compile(r'^## Розділ \d+', re.M), 'en': re.compile(r'^## Chapter \d+', re.M)}
FOREIGN = {'uk': re.compile(r'[A-Za-z]'), 'en': re.compile(r'[А-Яа-яІіЇїЄєҐґ]')}


def text(language):
    return resources.files('storygen.onboarding').joinpath(f'resources/sample_{language}.md').read_text(encoding='utf-8')


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_sample_files(language):
    sample = text(language)
    assert sample.startswith('# ')
    assert 5 <= len(HEADING[language].findall(sample)) <= 7
    assert 3500 <= len(sample.split()) <= 5000  # English runs longer than the same Ukrainian story
    assert not FOREIGN[language].search(sample), FOREIGN[language].search(sample)


def temp_files(repo):
    folder = repo.files.root / 'manuscript-import'
    return [path.name for path in folder.iterdir()] if folder.exists() else []


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_import_sample(client, language):
    with_route(client, mode='author')
    repo = client.app.state.repo
    answer = client.post('/api/onboarding/sample', json={'language': language})
    assert answer.status_code == 200, answer.text
    story = repo.get_story(answer.json()['story_id'])
    assert story.content_rating.model_dump() == ZERO and story.language == language and story.writing_mode == 'author'
    titles = [scene.title for scene in repo.list_scenes(story.id)]
    # The import drops the «Розділ N.» / «Chapter N.» numbering and keeps the chapter names.
    assert titles == re.findall(r'^## (?:Розділ|Chapter) \d+\. (.+)$', text(language), re.M)
    assert len(first_scenes(repo.context_view(story.id))) >= 2
    assert temp_files(repo) == []


def test_sample_store_edition(client, store_edition):
    result = import_sample(client.app.state.repo, 'uk')
    story = client.app.state.repo.get_story(result['story_id'])
    assert story.content_rating.model_dump() == ZERO
    assert trial_state(client.app.state.repo)['state'] == 'available'  # the sample never spends the long prose trial


def test_unknown_language_422(client):
    assert client.post('/api/onboarding/sample', json={'language': 'de'}).status_code == 422
