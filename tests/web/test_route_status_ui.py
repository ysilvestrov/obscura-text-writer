"""ONBOARDING-ROUTE: the «Типові моделі не застосовано» line in the story settings and in the workspace."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate
from storygen.web.app import create_app

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / 'src/storygen/web/static/i18n.json').read_text(encoding='utf-8'))
REASONS = ('Пресет типової дороги не знайдено', 'Не вдалося застосувати типові моделі', 'Пресет комплекту пошкоджено',
           'Твір уже має налаштовані ролі; змініть їх у налаштуваннях твору')


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env')), base_url='http://127.0.0.1')


@pytest.mark.parametrize('path', ['/stories/{id}', '/stories/{id}/settings'])
def test_route_status_line_on_story_pages(client, path):
    story = client.app.state.repo.create_story(StoryCreate(title='Маяк'))
    page = client.get(path.format(id=story.id)).text
    line = re.search(r'<p id="route-status"[^>]*>.*?</p>', page, re.S)
    assert line and ' hidden' in line.group(0).split('>')[0]
    assert 'id="route-status-apply"' in line.group(0) and 'data-i18n="route_status.apply"' in line.group(0)
    assert '/static/route-status.js' in page


def test_route_status_texts_are_translated():
    for key in ('route_status.failed', 'route_status.apply', 'route_status.applied'):
        assert CATALOG['uk'].get(key) and CATALOG['en'].get(key), key
    english = {CATALOG['uk'][key]: CATALOG['en'][key] for key in CATALOG['uk'] if key in CATALOG['en']}
    for reason in REASONS:
        assert reason in english, reason


def test_onboarding_server_texts_are_translated():
    """The wizard's server answers a person can meet in the English interface have catalog entries (final review I2)."""
    from storygen.onboarding.ages import AGE_REQUIRED
    from storygen.onboarding.wizard import RUN_FOREIGN, STORY_ABSENT
    english = {CATALOG['uk'][key]: CATALOG['en'][key] for key in CATALOG['uk'] if key in CATALOG['en']}
    for text in (AGE_REQUIRED, STORY_ABSENT, RUN_FOREIGN, 'Ліміт запуску не може перевищувати ліміт твору'):
        assert text in english, text
