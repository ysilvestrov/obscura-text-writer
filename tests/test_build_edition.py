import json

import pytest

from storygen import build_edition
from storygen.build_edition import BuildEdition, load_build_edition
from storygen.domain import ContentRating

REPORT = 'https://example.test/report'


def write(tmp_path, data):
    path = tmp_path / 'build_edition.json'
    path.write_text(json.dumps(data), encoding='utf-8')
    return path


def test_no_marker_file_is_full_edition(tmp_path):
    loaded = load_build_edition(tmp_path / 'absent.json')
    assert loaded == BuildEdition() and loaded.edition == 'full'
    assert loaded.max_rating == ContentRating(sexual=2, violence=2, themes=2)


def test_repository_ships_without_marker():
    assert build_edition.current().edition == 'full'


def test_store_edition_caps_only_sexual(tmp_path):
    loaded = load_build_edition(write(tmp_path, {'edition': 'store', 'report_url': REPORT, 'support_url': 'https://example.test/s'}))
    assert loaded.max_rating == ContentRating(sexual=1, violence=2, themes=2)
    assert (loaded.support_url, loaded.waitlist_url) == ('https://example.test/s', '')


def test_store_edition_requires_report_url(tmp_path):
    with pytest.raises(ValueError, match='report_url'):
        load_build_edition(write(tmp_path, {'edition': 'store'}))


@pytest.mark.parametrize('data', [
    {'edition': 'pro'},
    {'edition': 'store', 'report_url': REPORT, 'extra': 1},
    {'edition': 'store', 'report_url': 'javascript:alert(1)'},
    {'edition': 'full', 'support_url': 'http://example.test'},
    [],
])
def test_invalid_marker_is_rejected_not_ignored(tmp_path, data):
    with pytest.raises(ValueError, match='build_edition.json') as error:
        load_build_edition(write(tmp_path, data))
    # The message never echoes the file's content.
    assert 'javascript' not in str(error.value) and 'example.test' not in str(error.value)


def test_broken_json_is_rejected(tmp_path):
    path = tmp_path / 'build_edition.json'
    path.write_text('{', encoding='utf-8')
    with pytest.raises(ValueError, match='build_edition.json'):
        load_build_edition(path)


def test_over_limit_lists_axes(store_edition):
    assert build_edition.over_limit(ContentRating(sexual=2, violence=2, themes=2)) == ['sexual']
    assert build_edition.over_limit(ContentRating(sexual=1, violence=2, themes=2)) == []


def test_marker_that_is_not_a_file_is_rejected(tmp_path):
    # A present but unreadable marker must not silently become the full edition.
    path = tmp_path / 'build_edition.json'
    path.mkdir()
    with pytest.raises(ValueError, match='build_edition.json'):
        load_build_edition(path)


@pytest.mark.parametrize('url', ['https://', 'https:// example.test', 'https://example.test/a b', 'https://exa\nmple.test',
    'HTTPS://example.test/x y', 'https://example.test/\x07'])
def test_link_must_be_a_clean_https_url(tmp_path, url):
    with pytest.raises(ValueError, match='build_edition.json'):
        load_build_edition(write(tmp_path, {'edition': 'store', 'report_url': url}))


def test_clean_https_url_with_path_and_query_is_kept(tmp_path):
    url = 'https://example.test/form?src=obscura#top'
    assert load_build_edition(write(tmp_path, {'edition': 'store', 'report_url': url})).report_url == url


def test_paid_edition_has_long_prose_without_report_url(tmp_path):
    # BUILD-EDITION-001-S09: the paid build needs no complaint channel and keeps the full rating limit.
    loaded = load_build_edition(write(tmp_path, {'edition': 'paid'}))
    assert loaded.edition == 'paid' and loaded.long_prose
    assert loaded.max_rating == ContentRating(sexual=2, violence=2, themes=2)


def test_long_prose_only_outside_store(tmp_path):
    assert BuildEdition().long_prose
    assert not load_build_edition(write(tmp_path, {'edition': 'store', 'report_url': REPORT})).long_prose


@pytest.mark.req('WAITLIST-001')
@pytest.mark.parametrize('url,expected', [
    ('', ''),
    ('https://obscurawriter.com/paid.html', 'https://obscurawriter.com/paid.html?utm_source=store_trial'),
    ('https://obscurawriter.com/paid.html?utm_source=store_app', 'https://obscurawriter.com/paid.html?utm_source=store_trial'),
    ('https://obscurawriter.com/paid.html?a=1&utm_source=store_app&b=2&utm_source=x#f',
     'https://obscurawriter.com/paid.html?a=1&utm_source=store_trial&b=2#f'),
])
def test_s20_waitlist_label_replaces_utm_source(url, expected):
    assert build_edition.waitlist_with_source(url, 'store_trial') == expected


@pytest.mark.req('WAITLIST-001')
def test_s20_app_info_gives_the_trial_address(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from storygen.application.settings import AppSettings
    from storygen.web.app import create_app
    edition = BuildEdition(edition='store', report_url=REPORT, waitlist_url='https://obscurawriter.com/paid.html?utm_source=store_app')
    monkeypatch.setattr(build_edition, 'current', lambda: edition)
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    info = TestClient(app, base_url='http://127.0.0.1').get('/api/app-info').json()
    assert info['waitlist_url'] == 'https://obscurawriter.com/paid.html?utm_source=store_app'
    assert info['waitlist_trial_url'] == 'https://obscurawriter.com/paid.html?utm_source=store_trial'


@pytest.mark.req('ONBOARDING-ROUTE')
@pytest.mark.parametrize('edition', ['full', 'store', 'paid'])
def test_codex_onboarding_is_on_by_default_in_every_edition(edition, monkeypatch):
    monkeypatch.delenv('OBSCURA_CODEX_ONBOARDING', raising=False)
    monkeypatch.delenv('OBSCURA_CODEX_ONBOARDING_PREVIEW', raising=False)
    assert BuildEdition(edition=edition).codex_onboarding is True


@pytest.mark.req('ONBOARDING-ROUTE')
@pytest.mark.parametrize('edition', ['full', 'store', 'paid'])
def test_codex_onboarding_switch_turns_it_off(edition, monkeypatch):
    monkeypatch.setenv('OBSCURA_CODEX_ONBOARDING', '0')
    assert BuildEdition(edition=edition).codex_onboarding is False
