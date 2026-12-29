"""Build rewrite.obscurawriter.com (REWRITE-SITE) into workers/rewrite/dist: static files, no network, standard library only.

The block split and the rewrite session come from the application itself, so the page and Ghost Mode share them;
the language choice comes from the main site. `npx wrangler deploy` in workers/rewrite runs this script itself.
The build never deletes: a file it did not make stops it."""
import argparse
import html
import json
import re
from pathlib import Path

BASE = 'https://rewrite.obscurawriter.com'
PAGES = {
    'uk': {'file': 'index.html', 'self': '/', 'alt': '/en/', 'alt_lang': 'en', 'alt_name': 'English', 'locale': 'uk_UA', 'home': 'https://obscurawriter.com/?utm_source=rewrite'},
    'en': {'file': 'en/index.html', 'self': '/en/', 'alt': '/', 'alt_lang': 'uk', 'alt_name': 'Українська', 'locale': 'en_US', 'home': 'https://obscurawriter.com/en/?utm_source=rewrite'},
}
OWN = ['rewrite.js', 'prepare.js', 'overlap.js', 'rewrite.css', '_headers', '404.html']
SHARED = ['src/storygen/web/static/ghost-session.js', 'src/storygen/web/static/ghost-blocks.js', 'docs/site/site.js', 'docs/site/favicon.svg']


def _page(template, lang, strings):
    page = PAGES[lang]
    values = {**strings, **page, 'lang': lang, 'canonical': BASE + page['self']}

    def value(match):
        if match[1] not in values:
            raise ValueError(f'page.html: невідомий ключ {match[1]}')
        return html.escape(values[match[1]])
    return re.sub(r'\{\{([\w.]+)\}\}', value, template)


def build(root: Path, out: Path) -> list[str]:
    source = root / 'workers/rewrite/src'
    strings = json.loads((source / 'strings.json').read_text(encoding='utf-8'))
    if set(strings) != set(PAGES):
        raise ValueError(f'strings.json: мови мають бути {sorted(PAGES)}')
    differ = set(strings['uk']) ^ set(strings['en'])
    if differ:
        raise ValueError(f'strings.json: ключі є лише в одній мові: {", ".join(sorted(differ))}')
    template = (source / 'page.html').read_text(encoding='utf-8')
    files = {PAGES[lang]['file']: _page(template, lang, strings[lang]).encode() for lang in PAGES}
    files |= {name: (source / name).read_bytes() for name in OWN}
    files |= {Path(name).name: (root / name).read_bytes() for name in SHARED}
    files['strings.js'] = ('// Built from strings.json.\nexport default ' + json.dumps(strings, ensure_ascii=False, indent=1) + ';\n').encode()
    files['robots.txt'] = f'User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n'.encode()
    urls = ''.join(f'<url><loc>{BASE}{page["self"]}</loc></url>' for page in PAGES.values())
    files['sitemap.xml'] = f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'.encode()
    present = {path.relative_to(out).as_posix() for path in out.rglob('*') if path.is_file()} if out.is_dir() else set()
    stray = sorted(present - set(files))
    if stray:
        raise ValueError(f'{out}: сторонні файли, приберіть їх самі: {", ".join(stray)}')
    for name, content in files.items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return sorted(files)


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=root / 'workers/rewrite/dist')
    out = parser.parse_args().out
    print(f'rewrite.obscurawriter.com: {len(build(root, out))} files in {out}')
