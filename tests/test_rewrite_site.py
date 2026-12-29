"""REWRITE-SITE: the static page rewrite.obscurawriter.com. Its logic runs in Node from a built directory."""
import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from scripts.build_rewrite import build

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp('rewrite') / 'dist'
    build(ROOT, out)
    return out


@pytest.mark.req('REWRITE-SITE')
def test_page_logic(site):
    node = shutil.which('node')
    if node is None:
        pytest.fail('Node.js потрібен для перевірки логіки rewrite.obscurawriter.com')
    result = subprocess.run([node, str(ROOT / 'tests/web/js/rewrite_site.mjs'), str(site), str(ROOT / 'tests/fixtures/ghost_overlap.json')],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=30)
    assert result.returncode == 0, result.stderr


CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'none'; "
       "form-action 'none'; base-uri 'none'; frame-ancestors 'none'")


@pytest.fixture
def copy(tmp_path):
    """A small root with only the sources of the page, free to break."""
    root = tmp_path / 'root'
    for name in ['workers/rewrite/src', 'docs/site', 'src/storygen/web/static']:
        (root / name).mkdir(parents=True)
    for path in (ROOT / 'workers/rewrite/src').iterdir():
        shutil.copyfile(path, root / 'workers/rewrite/src' / path.name)
    for name in ['docs/site/site.js', 'docs/site/favicon.svg', 'src/storygen/web/static/ghost-session.js', 'src/storygen/web/static/ghost-blocks.js']:
        shutil.copyfile(ROOT / name, root / name)
    return root


def files(folder):
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob('*') if path.is_file()}


@pytest.mark.req('REWRITE-SITE')
def test_build_contents(site):
    built = files(site)
    assert set(built) == {'index.html', 'en/index.html', '404.html', '_headers', 'robots.txt', 'sitemap.xml', 'favicon.svg', 'site.js',
                          'rewrite.css', 'rewrite.js', 'prepare.js', 'overlap.js', 'strings.js', 'ghost-session.js', 'ghost-blocks.js'}
    for name in ['ghost-session.js', 'ghost-blocks.js']:
        assert built[name] == (ROOT / 'src/storygen/web/static' / name).read_bytes()
    assert built['site.js'] == (ROOT / 'docs/site/site.js').read_bytes()


@pytest.mark.req('REWRITE-SITE')
def test_build_is_repeatable(site, tmp_path):
    out = tmp_path / 'dist'
    build(ROOT, out)
    build(ROOT, out)
    assert files(out) == files(site)


@pytest.mark.req('REWRITE-SITE')
def test_page_policy(site):
    headers = [line.strip() for line in (site / '_headers').read_text(encoding='utf-8').splitlines()]
    assert headers == ['/*', f'Content-Security-Policy: {CSP}', 'Referrer-Policy: strict-origin-when-cross-origin', 'X-Content-Type-Options: nosniff']
    for name in ['index.html', 'en/index.html', '404.html']:
        page = (site / name).read_text(encoding='utf-8')
        assert re.findall(r'<script(?![^>]*\ssrc=)', page) == []
        assert re.findall(r'<style|\sstyle=|\son\w+=', page) == []
        assert re.findall(r'(?:src|href)="(?:https?:)?//(?!(?:rewrite\.)?obscurawriter\.com/)[^"]*"', page) == []


@pytest.mark.req('REWRITE-SITE')
@pytest.mark.parametrize('name,lang,alt,canonical,home', [
    ('index.html', 'uk', '/en/', 'https://rewrite.obscurawriter.com/', 'https://obscurawriter.com/?utm_source=rewrite'),
    ('en/index.html', 'en', '/', 'https://rewrite.obscurawriter.com/en/', 'https://obscurawriter.com/en/?utm_source=rewrite'),
])
def test_language_pages(site, name, lang, alt, canonical, home):
    page = (site / name).read_text(encoding='utf-8')
    assert f'<html lang="{lang}" data-alt="{alt}">' in page
    assert f'<link rel="canonical" href="{canonical}">' in page
    assert re.findall(r'hreflang="([^"]+)" href="([^"]+)"', page) == [
        ('uk', 'https://rewrite.obscurawriter.com/'), ('en', 'https://rewrite.obscurawriter.com/en/'), ('x-default', 'https://rewrite.obscurawriter.com/en/')]
    assert f'href="{home}"' in page
    assert '{{' not in page


@pytest.mark.req('REWRITE-SITE')
def test_no_detector_promise():
    strings = (ROOT / 'workers/rewrite/src/strings.json').read_text(encoding='utf-8').lower()
    assert re.findall(r'детектор|detector|humaniz|гуманіз|undetect', strings) == []


@pytest.mark.req('REWRITE-SITE')
def test_language_keys_must_match(copy, tmp_path):
    path = copy / 'workers/rewrite/src/strings.json'
    strings = json.loads(path.read_text(encoding='utf-8'))
    del strings['en']['copy']
    path.write_text(json.dumps(strings), encoding='utf-8')
    with pytest.raises(ValueError, match='copy'):
        build(copy, tmp_path / 'dist')


@pytest.mark.req('REWRITE-SITE')
def test_unknown_template_key(copy, tmp_path):
    path = copy / 'workers/rewrite/src/page.html'
    path.write_text(path.read_text(encoding='utf-8') + '{{nowhere}}', encoding='utf-8')
    with pytest.raises(ValueError, match='nowhere'):
        build(copy, tmp_path / 'dist')


@pytest.mark.req('REWRITE-SITE')
def test_stray_file_stops_the_build(tmp_path):
    out = tmp_path / 'dist'
    out.mkdir()
    (out / 'notes.txt').write_text('mine', encoding='utf-8')
    with pytest.raises(ValueError, match='notes.txt'):
        build(ROOT, out)
    assert files(out) == {'notes.txt': b'mine'}


@pytest.mark.req('REWRITE-SITE')
def test_worker_config():
    config = tomllib.loads((ROOT / 'workers/rewrite/wrangler.toml').read_text(encoding='utf-8'))
    assert config == {
        'name': 'obscura-rewrite',
        'compatibility_date': '2026-11-01',
        'build': {'command': 'python ../../scripts/build_rewrite.py'},
        'assets': {'directory': './dist', 'not_found_handling': '404-page'},
        'routes': [{'pattern': 'rewrite.obscurawriter.com', 'custom_domain': True}],
    }
