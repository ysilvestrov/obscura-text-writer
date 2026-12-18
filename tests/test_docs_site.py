import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts.build_site import build
from scripts.site_common import heading_id

ROOT=Path(__file__).resolve().parents[1]


def make_site(root,pages=None):
    """A minimal two-page, two-language site tree under root."""
    pages=pages or {
        'install':{'uk':'# Встановлення\n\n## Вимоги\n\nPython.\n\n## Вимоги\n\nЩе раз.\n','en':'# Install\n\n## Requirements\n\nPython.\n'},
        'first-story':{'uk':'# Перший твір\n\nДив. [вимоги](install.md#вимоги) і [сайт](https://example.com/a.md).\n','en':'# First story\n\nSee [requirements](install.md#requirements).\n'},
    }
    site=root/'docs/site'
    for lang in ['uk','en']:(site/lang).mkdir(parents=True,exist_ok=True)
    for slug,texts in pages.items():
        for lang,text in texts.items():(site/lang/f'{slug}.md').write_text(text,encoding='utf-8')
    manifest={'languages':['uk','en'],'pages':[{'slug':slug,'title':{'uk':slug,'en':slug}} for slug in pages]}
    (site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    for name in ['template.html','site.css','site.js']:(site/name).write_text((ROOT/'docs/site'/name).read_text(encoding='utf-8'),encoding='utf-8')
    for name in ['favicon.svg','apple-touch-icon.png','store-badge-uk.svg','store-badge-en.svg']:shutil.copyfile(ROOT/'docs/site'/name,site/name)
    (root/'docs/images/site').mkdir(parents=True,exist_ok=True)
    return site


@pytest.mark.req('DOCS-SITE')
def test_heading_ids_keep_cyrillic_and_number_repeats():
    seen={}
    assert heading_id('Вимоги',seen)=='вимоги'
    assert heading_id('Вимоги',seen)=='вимоги-2'
    assert heading_id('Вимоги',seen)=='вимоги-3'
    assert heading_id('Пам’ять і «сцени»!',seen)=='память-і-сцени'
    assert heading_id('Step 2: run `start.ps1`',seen)=='step-2-run-startps1'


@pytest.mark.req('DOCS-SITE')
def test_section_link_is_rewritten_and_target_has_id(tmp_path):
    make_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    page=(out/'first-story.html').read_text(encoding='utf-8')
    assert 'href="install.html#вимоги"' in page
    assert 'href="https://example.com/a.md"' in page  # external links are left alone
    install=(out/'install.html').read_text(encoding='utf-8')
    assert 'id="вимоги"' in install and 'id="вимоги-2"' in install


@pytest.mark.req('DOCS-SITE')
def test_build_is_relative_and_deterministic(tmp_path):
    make_site(tmp_path)
    build(tmp_path,tmp_path/'a');build(tmp_path,tmp_path/'b')
    files=sorted(p.relative_to(tmp_path/'a') for p in (tmp_path/'a').rglob('*') if p.is_file())
    assert Path('install.html') in files and Path('en/install.html') in files and Path('site.css') in files
    assert Path('favicon.svg') in files and Path('apple-touch-icon.png') in files
    for rel in files:assert (tmp_path/'a'/rel).read_bytes()==(tmp_path/'b'/rel).read_bytes(),rel
    for rel in [p for p in files if p.suffix=='.html']:
        html=(tmp_path/'a'/rel).read_text(encoding='utf-8')
        for target in re.findall(r'(?:href|src)="([^"]+)"',html):
            if target.startswith(('http://','https://','mailto:')):continue
            assert not target.startswith('/'),(rel,target)
            path=target.split('#',1)[0]
            if path:assert ((tmp_path/'a'/rel).parent/path).resolve().is_file(),(rel,target)
    en=(tmp_path/'a/en/install.html').read_text(encoding='utf-8')
    assert '<html lang="en" data-alt="../install.html">' in en and 'href="../install.html"' in en and 'href="../site.css"' in en
    assert '<link rel="icon" href="../favicon.svg" type="image/svg+xml">' in en and 'href="../apple-touch-icon.png"' in en
    uk=(tmp_path/'a/install.html').read_text(encoding='utf-8')
    assert '<html lang="uk" data-alt="en/install.html">' in uk and 'href="en/install.html"' in uk


def synced(root,**pages):
    from scripts.check_site import rehash
    site=make_site(root,**pages)
    for page in json.loads((site/'site.json').read_text(encoding='utf-8'))['pages']:rehash(root,page['slug'])
    return site


def site_errors(root):
    from scripts.check_site import check
    return check(root)


def test_synced_site_has_no_errors(tmp_path):
    synced(tmp_path)
    assert site_errors(tmp_path)==[]


@pytest.mark.req('DOCS-SITE')
@pytest.mark.parametrize('lang',['uk','en'])
def test_changed_one_language_fails_with_rehash_hint(tmp_path,lang):
    site=synced(tmp_path)
    page=site/lang/'install.md';page.write_text(page.read_text(encoding='utf-8')+'\nНовий рядок.\n',encoding='utf-8')
    errors=site_errors(tmp_path)
    assert len(errors)==1 and 'install' in errors[0] and f'docs/site/{lang}/install.md' in errors[0]
    assert 'python scripts/check_site.py --rehash install' in errors[0]


def test_line_endings_alone_do_not_need_rehash(tmp_path):
    site=synced(tmp_path)
    page=site/'uk/install.md';data=page.read_bytes()
    page.write_bytes(data.replace(b'\r\n',b'\n') if b'\r\n' in data else data.replace(b'\n',b'\r\n'))
    assert site_errors(tmp_path)==[]


@pytest.mark.req('DOCS-SITE')
@pytest.mark.parametrize('target',['../../superpowers/plans/x.md','../../research/a.md','../../diagnostics/a.md','../../specs/a.md','../../../SPEC.MD','../../spec-sections/A-001.md','../../STATUS.md#стан'])
def test_internal_material_link_fails(tmp_path,target):
    site=make_site(tmp_path)
    (site/'uk/install.md').write_text(f'# Встановлення\n\n## Вимоги\n\n[план]({target})\n',encoding='utf-8')
    from scripts.check_site import rehash
    for slug in ['install','first-story']:rehash(tmp_path,slug)
    errors=site_errors(tmp_path)
    assert any('внутрішн' in e and 'docs/site/uk/install.md:5' in e for e in errors),errors


@pytest.mark.req('DOCS-SITE')
def test_missing_anchor_fails(tmp_path):
    site=synced(tmp_path)
    (site/'en/first-story.md').write_text('# First story\n\nSee [x](install.md#no-such-part).\n',encoding='utf-8')
    from scripts.check_site import rehash
    rehash(tmp_path,'first-story')
    errors=site_errors(tmp_path)
    assert any('install.md#no-such-part' in e and 'docs/site/en/first-story.md:3' in e for e in errors),errors


def test_missing_pair_image_alt_and_outside_md(tmp_path):
    site=synced(tmp_path)
    (site/'en/install.md').unlink()
    (tmp_path/'docs/images/site/uk').mkdir(parents=True)
    (tmp_path/'docs/images/site/uk/a.png').write_bytes(b'png')
    (site/'uk/first-story.md').write_text('# Перший твір\n\n![](../../images/site/uk/a.png)\n\n![Знімок](../../images/site/uk/none.png)\n\n[README](../../../README.md)\n',encoding='utf-8')
    errors='\n'.join(site_errors(tmp_path))
    assert 'docs/site/en/install.md' in errors and 'немає' in errors
    assert 'docs/site/uk/first-story.md:3' in errors and 'alt' in errors
    assert 'none.png' in errors
    assert 'README.md' in errors


def test_rehash_records_both_hashes(tmp_path):
    synced(tmp_path)
    data=json.loads((tmp_path/'docs/site/sync.json').read_text(encoding='utf-8'))
    assert set(data)=={'install','first-story'} and all(set(v)=={'uk','en'} and len(v['uk'])==64 for v in data.values())


def test_check_docs_includes_site_errors(tmp_path,monkeypatch):
    import scripts.check_docs as check_docs
    site=synced(tmp_path)
    (site/'uk/install.md').write_text('# змінено\n',encoding='utf-8')
    monkeypatch.setattr(check_docs,'spec_index',lambda text:({},{},[]))
    (tmp_path/'SPEC.MD').write_text('',encoding='utf-8');(tmp_path/'docs/verification').mkdir(parents=True)
    (tmp_path/'docs/verification/traceability.json').write_text('{"version":1,"scenarios":[]}',encoding='utf-8')
    errors=check_docs.check(tmp_path,documents=[])
    assert any('--rehash install' in e for e in errors),errors


def workflow_jobs(text):
    """Split the workflow into top-level job blocks by two-space-indented keys under `jobs:`."""
    body=text.split('\njobs:\n',1)[1];jobs={};name=None
    for line in body.splitlines():
        match=re.match(r'^  ([A-Za-z0-9_-]+):\s*$',line)
        if match:name=match[1];jobs[name]=[]
        elif name:jobs[name].append(line)
    return {key:'\n'.join(value) for key,value in jobs.items()},text.split('\njobs:\n',1)[0]


@pytest.mark.req('DOCS-SITE','WAITLIST-001')
def test_workflow_publishes_only_from_main():
    text=(ROOT/'.github/workflows/site.yml').read_text(encoding='utf-8')
    jobs,head=workflow_jobs(text)
    assert 'pull_request:' in head and 'push:' in head and 'branches: [main]' in head
    assert re.search(r'^permissions:\n  contents: read\n(?!  )',head,re.M),head
    assert 'pages: write' not in head and 'id-token: write' not in head
    deploy=[name for name,block in jobs.items() if 'actions/deploy-pages@' in block]
    assert deploy==['deploy'],deploy
    block=jobs['deploy']
    assert "if: github.event_name == 'push' && github.ref == 'refs/heads/main'" in block
    assert 'group: pages' in block and 'cancel-in-progress: false' in block
    assert 'pages: write' in block and 'id-token: write' in block
    assert 'curl --fail' in block
    for name,job in jobs.items():
        if name!='deploy':assert 'pages: write' not in job and 'upload-pages-artifact' not in job,name
    assert 'scripts/build_site.py' in jobs['build'] and 'scripts/check_site.py' in jobs['build']
    # WAITLIST-001-S10: publishing stops before the build while the waitlist is not configured.
    assert 'scripts/check_site.py --publish' in block
    assert block.index('scripts/check_site.py --publish')<block.index('scripts/build_site.py')
    assert text.count("- 'workers/waitlist/wrangler.toml'")==2


@pytest.mark.req('DOCS-SITE')
def test_deploy_retries_once_when_the_artifact_is_not_listed_yet():
    import yaml
    steps=yaml.safe_load((ROOT/'.github/workflows/site.yml').read_text(encoding='utf-8'))['jobs']['deploy']['steps']
    deploys=[s for s in steps if str(s.get('uses','')).startswith('actions/deploy-pages@')]
    assert [s.get('id') for s in deploys]==['deployment','deployment_retry']
    first,retry=deploys
    assert first.get('continue-on-error') is True and 'continue-on-error' not in retry
    assert "steps.deployment.outcome == 'failure'" in retry['if']
    ids=[s.get('id') or s.get('name') for s in steps]
    wait=next(s for s in steps if s.get('name')=='Wait before the second publication attempt')
    assert "steps.deployment.outcome == 'failure'" in wait['if'] and wait['run'].strip()=='sleep 30'
    assert ids.index('deployment')<ids.index('Wait before the second publication attempt')<ids.index('deployment_retry')<ids.index('Check the published address')
    check=next(s for s in steps if s.get('name')=='Check the published address')
    assert check['env']['PAGE_URL']=='${{ steps.deployment.outputs.page_url || steps.deployment_retry.outputs.page_url }}'
    assert '$PAGE_URL' in check['run'] and 'curl --fail' in check['run']


@pytest.mark.req('DOCS-SITE')
def test_heading_suffix_collision_gets_a_fresh_id():
    seen={}
    assert [heading_id(t,seen) for t in ['A','A-2','A']]==['a','a-2','a-3']


@pytest.mark.req('DOCS-SITE')
@pytest.mark.parametrize('body,needle',[
    ('[тут][x]\n\n[x]: missing.md\n','missing.md'),
    ('![][img]\n\n[img]: ../../images/site/uk/none.png\n','none.png'),
    ('![](https://example.com/shot.png)\n','https://example.com/shot.png'),
])
def test_reference_links_and_external_images_are_checked(tmp_path,body,needle):
    site=synced(tmp_path)
    (site/'uk/first-story.md').write_text('# Перший твір\n\n'+body,encoding='utf-8')
    from scripts.check_site import rehash
    rehash(tmp_path,'first-story')
    assert any(needle in e for e in site_errors(tmp_path)),site_errors(tmp_path)


@pytest.mark.req('DOCS-SITE')
def test_dot_slash_page_link_is_rewritten(tmp_path):
    site=synced(tmp_path)
    (site/'uk/first-story.md').write_text('# Перший твір\n\n[встановлення](./install.md#вимоги)\n',encoding='utf-8')
    from scripts.check_site import rehash
    rehash(tmp_path,'first-story')
    assert site_errors(tmp_path)==[]
    build(tmp_path,tmp_path/'_site')
    assert 'href="install.html#вимоги"' in (tmp_path/'_site/first-story.html').read_text(encoding='utf-8')


@pytest.mark.req('DOCS-SITE')
def test_deploy_skips_a_commit_that_is_no_longer_main():
    jobs,head=workflow_jobs((ROOT/'.github/workflows/site.yml').read_text(encoding='utf-8'))
    block=jobs['deploy']
    assert 'git ls-remote' in block and 'refs/heads/main' in block and 'GITHUB_SHA' in block
    assert block.index('git ls-remote')<block.index('actions/deploy-pages@')


@pytest.mark.req('DOCS-SITE')
def test_reference_link_to_internal_material_and_raw_html_are_not_published(tmp_path):
    site=synced(tmp_path)
    (site/'uk/first-story.md').write_text('# Перший твір\n\n[план\nдалі][r]\n\n[r]: ../../../SPEC.MD\n\n<a href="../../superpowers/x.md">x</a>\n',encoding='utf-8')
    from scripts.check_site import rehash
    rehash(tmp_path,'first-story')
    assert any('внутрішній' in e and 'SPEC.MD' in e for e in site_errors(tmp_path)),site_errors(tmp_path)
    build(tmp_path,tmp_path/'_site')
    assert '<a href="../../superpowers' not in (tmp_path/'_site/first-story.html').read_text(encoding='utf-8')


@pytest.mark.req('DOCS-SITE')
def test_heading_id_uses_visible_text_only(tmp_path):
    make_site(tmp_path,{'install':{'uk':'# Розділ з `code` і [лінком](first-story.md)\n','en':'# Install\n'},'first-story':{'uk':'# A\n','en':'# A\n'}})
    build(tmp_path,tmp_path/'_site')
    assert 'id="розділ-з-code-і-лінком"' in (tmp_path/'_site/install.html').read_text(encoding='utf-8')


def with_base(site,base='https://obscurawriter.com/'):
    manifest=json.loads((site/'site.json').read_text(encoding='utf-8'))
    manifest['base_url']=base;manifest['description']={'uk':'Опис "сайту"','en':'Site description'}
    manifest['pages'].insert(0,{'slug':'index','title':{'uk':'Про','en':'About'}})
    for lang in ['uk','en']:(site/lang/'index.md').write_text('# Obscura\n',encoding='utf-8')
    (site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')


@pytest.mark.req('DOCS-SITE')
def test_public_address_gives_canonical_alternates_and_seo_files(tmp_path):
    with_base(make_site(tmp_path));out=tmp_path/'_site'
    build(tmp_path,out)
    uk=(out/'install.html').read_text(encoding='utf-8')
    assert '<link rel="canonical" href="https://obscurawriter.com/install.html">' in uk
    assert '<link rel="alternate" hreflang="uk" href="https://obscurawriter.com/install.html">' in uk
    assert '<link rel="alternate" hreflang="en" href="https://obscurawriter.com/en/install.html">' in uk
    assert '<link rel="alternate" hreflang="x-default" href="https://obscurawriter.com/en/install.html">' in uk
    assert '<meta property="og:url" content="https://obscurawriter.com/install.html">' in uk and 'content="uk_UA"' in uk
    assert '<meta name="description" content="Опис &quot;сайту&quot;">' in uk
    assert 'data-alt="en/install.html"' in uk and 'data-lang="en"' in uk and '<script src="site.js"></script>' in uk
    en=(out/'en/install.html').read_text(encoding='utf-8')
    assert '<link rel="canonical" href="https://obscurawriter.com/en/install.html">' in en and 'content="en_US"' in en
    assert 'data-alt="../install.html"' in en and '<script src="../site.js"></script>' in en
    assert '<link rel="canonical" href="https://obscurawriter.com/">' in (out/'index.html').read_text(encoding='utf-8')
    assert '<link rel="canonical" href="https://obscurawriter.com/en/">' in (out/'en/index.html').read_text(encoding='utf-8')
    assert 'Sitemap: https://obscurawriter.com/sitemap.xml' in (out/'robots.txt').read_text(encoding='utf-8')
    sitemap=(out/'sitemap.xml').read_text(encoding='utf-8')
    for url in ['https://obscurawriter.com/','https://obscurawriter.com/en/','https://obscurawriter.com/install.html','https://obscurawriter.com/en/first-story.html']:
        assert f'<loc>{url}</loc>' in sitemap,url
    missing=(out/'404.html').read_text(encoding='utf-8')
    assert 'noindex' in missing
    links=re.findall(r'(?:href|src)="([^"]+)"',missing)
    assert links and all(link.startswith('https://obscurawriter.com/') for link in links),links
    build(tmp_path,tmp_path/'again')
    for name in ['sitemap.xml','robots.txt','404.html','install.html']:assert (out/name).read_bytes()==(tmp_path/'again'/name).read_bytes(),name


@pytest.mark.req('DOCS-SITE')
@pytest.mark.parametrize('base',['http://obscurawriter.com/','https://obscurawriter.com','https:///','https://obscura writer.com/'])
def test_bad_public_address_stops_the_build(tmp_path,base):
    with_base(make_site(tmp_path),base)
    with pytest.raises(ValueError,match='base_url'):build(tmp_path,tmp_path/'_site')


@pytest.mark.req('DOCS-SITE')
def test_build_without_public_address_has_no_seo_files(tmp_path):
    make_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    assert not any((out/name).exists() for name in ['robots.txt','sitemap.xml','404.html'])
    page=(out/'install.html').read_text(encoding='utf-8')
    assert 'rel="canonical"' not in page and 'og:url' not in page and (out/'site.js').is_file()


@pytest.mark.req('DOCS-SITE')
def test_site_language_choice():
    node=shutil.which('node')
    if not node:pytest.skip('Node required')
    result=subprocess.run([node,str(ROOT/'tests/web/js/site_lang.mjs'),str(ROOT)],capture_output=True,encoding='utf-8',errors='replace',timeout=15)
    assert result.returncode==0,result.stdout+result.stderr


@pytest.mark.req('DOCS-SITE')
def test_privacy_and_report_pages_carry_their_addresses():
    manifest=json.loads((ROOT/'docs/site/site.json').read_text(encoding='utf-8'))
    slugs=[page['slug'] for page in manifest['pages']]
    assert 'privacy' in slugs and 'report' in slugs
    assert manifest['base_url']=='https://obscurawriter.com/'
    for lang in ['uk','en']:
        privacy=(ROOT/f'docs/site/{lang}/privacy.md').read_text(encoding='utf-8')
        report=(ROOT/f'docs/site/{lang}/report.md').read_text(encoding='utf-8')
        assert 'mailto:privacy@obscurawriter.com' in privacy
        assert 'mailto:report@obscurawriter.com' in report and '(privacy.md)' in report
    assert '--report-url https://obscurawriter.com/report.html' in (ROOT/'docs/packaging.md').read_text(encoding='utf-8')
    # WAITLIST-001: the paid page with the form stands right before legal; Privacy describes the waitlist.
    paid=next(page for page in manifest['pages'] if page['slug']=='paid')
    assert paid.get('form')=='waitlist' and slugs[slugs.index('paid')+1]=='legal'
    assert '## Список очікування' in (ROOT/'docs/site/uk/privacy.md').read_text(encoding='utf-8')
    assert '## Waitlist' in (ROOT/'docs/site/en/privacy.md').read_text(encoding='utf-8')
    assert "--waitlist-url 'https://obscurawriter.com/paid.html?utm_source=store_app'" in (ROOT/'docs/packaging.md').read_text(encoding='utf-8')
    # The paid page is the only menu item with an icon, so it stands out.
    assert [page['slug'] for page in manifest['pages'] if page.get('nav_icon')]==['paid'] and paid['nav_icon']=='💰'


NAV_ICON='<span class="nav-icon" aria-hidden="true">💰</span>'


@pytest.mark.req('DOCS-SITE')
def test_nav_icon_marks_one_menu_item_on_every_page(tmp_path):
    site=make_site(tmp_path);out=tmp_path/'_site'
    manifest=json.loads((site/'site.json').read_text(encoding='utf-8'))
    manifest['pages'][1]['nav_icon']='💰'
    (site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    build(tmp_path,out)
    for name in ['install.html','first-story.html','en/install.html','en/first-story.html']:
        page=(out/name).read_text(encoding='utf-8')
        assert page.count(NAV_ICON)==1,name
        assert re.search(r'<a href="first-story\.html"[^>]*>'+re.escape(NAV_ICON)+r' first-story</a>',page),name
        assert re.search(r'<a href="install\.html"[^>]*>install</a>',page),name


@pytest.mark.req('DOCS-SITE')
@pytest.mark.parametrize('icons',[['💰','💰'],['','💰'],['<b>','']])
def test_bad_or_second_nav_icon_stops_the_build(tmp_path,icons):
    site=make_site(tmp_path)
    manifest=json.loads((site/'site.json').read_text(encoding='utf-8'))
    for page,icon in zip(manifest['pages'],icons):
        if icon or icons==['','💰']:page['nav_icon']=icon
    (site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    with pytest.raises(ValueError,match='site.json'):build(tmp_path,tmp_path/'_site')


@pytest.mark.req('DOCS-SITE')
def test_site_icons_match_the_application_icon():
    static=ROOT/'src/storygen/web/static'
    assert (ROOT/'docs/site/favicon.svg').read_bytes()==(static/'favicon.svg').read_bytes()
    assert (ROOT/'docs/site/apple-touch-icon.png').read_bytes()==(static/'app-icon.png').read_bytes()


def with_store(root,value):
    site=root/'docs/site';manifest=json.loads((site/'site.json').read_text(encoding='utf-8'))
    manifest['store']=value;(site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')


@pytest.mark.req('DOCS-SITE')
def test_store_badge_under_the_menu_of_every_page(tmp_path):
    make_site(tmp_path);with_store(tmp_path,{'product_id':'9NQBVZW2SW2X'})
    out=tmp_path/'out';build(tmp_path,out)
    for lang,rel,img in [('uk','install.html','store-badge-uk.svg'),('uk','first-story.html','store-badge-uk.svg'),('en','en/install.html','../store-badge-en.svg')]:
        page=(out/rel).read_text(encoding='utf-8')
        nav=page.split('<nav class="site-nav"',1)[1].split('</nav>',1)[0]
        hl={'uk':'uk-UA','en':'en-US'}[lang]
        assert nav.index('</ul>')<nav.index('class="store-badge"'),rel
        assert f'<a href="https://apps.microsoft.com/detail/9NQBVZW2SW2X?hl={hl}"><img src="{img}"' in nav,rel
        assert ((out/rel).parent/img).resolve().is_file(),rel
        assert 'get.microsoft.com' not in page and 'ms-store-badge' not in page
    assert '>Завантажити з Microsoft Store<' not in (out/'install.html').read_text(encoding='utf-8')
    assert 'alt="Завантажити з Microsoft Store"' in (out/'install.html').read_text(encoding='utf-8')
    assert 'alt="Download from the Microsoft Store"' in (out/'en/install.html').read_text(encoding='utf-8')


@pytest.mark.req('DOCS-SITE')
def test_site_without_store_section_has_no_badge(tmp_path):
    make_site(tmp_path);out=tmp_path/'out';build(tmp_path,out)
    assert 'store-badge' not in (out/'install.html').read_text(encoding='utf-8')
    assert not (out/'store-badge-uk.svg').exists()


@pytest.mark.req('DOCS-SITE')
@pytest.mark.parametrize('value',[{'product_id':'9nqbvzw2sw2x'},{'product_id':'9NQB"><x'},{},'9NQBVZW2SW2X'])
def test_bad_store_section_stops_the_build(tmp_path,value):
    make_site(tmp_path);with_store(tmp_path,value)
    with pytest.raises(ValueError,match='store.product_id'):build(tmp_path,tmp_path/'out')


@pytest.mark.req('WAITLIST-001')
def test_packaging_doc_uses_the_store_label():
    """WAITLIST-001-S20: the Store build opens the waitlist labelled store_app, in the workflow and in the guide."""
    workflow=(ROOT/'.github/workflows/store-build.yml').read_text(encoding='utf-8')
    assert workflow.count("'--waitlist-url', 'https://obscurawriter.com/paid.html?utm_source=store_app'")==1
    assert 'paid.html\'' not in workflow
    guide=(ROOT/'docs/packaging.md').read_text(encoding='utf-8')
    assert guide.count("--waitlist-url 'https://obscurawriter.com/paid.html?utm_source=store_app'")==1


LANDING_UK='# Тримайте серію\n\nПерший абзац.\n\n- [Маю книжки](install.md)\n- [Нова книжка](first-story.md)\n- [Перевірка](#перевірка)\n\n## Перевірка\n\n- [Посібник](guide.md) і ще текст\n- [Інше](install.md)\n\nАбзац.\n\n- [Зовнішнє](https://example.com/)\n- [Встановлення](install.md)\n'
LANDING_EN='# Keep your series\n\nFirst paragraph.\n\n- [I have books](install.md)\n- [New book](first-story.md)\n- [The check](#the-check)\n\n## The check\n\nText.\n'


def landing_site(root,store=True,layout=None):
    site=make_site(root)
    manifest=json.loads((site/'site.json').read_text(encoding='utf-8'))
    manifest['pages'][:0]=[{'slug':'index','title':{'uk':'Про','en':'About'},**(layout or {'layout':'landing'})},{'slug':'guide','title':{'uk':'Посібник','en':'Guide'}}]
    if store:manifest['store']={'product_id':'9NQBVZW2SW2X'}
    for lang,text in (('uk',LANDING_UK),('en',LANDING_EN)):
        (site/lang/'index.md').write_text(text,encoding='utf-8');(site/lang/'guide.md').write_text('# Guide\n',encoding='utf-8')
    (site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    return site,manifest


@pytest.mark.req('DOCS-SITE')
def test_landing_has_no_menu_and_links_the_guide_in_the_header(tmp_path):
    landing_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    en=(out/'en/index.html').read_text(encoding='utf-8')
    assert 'site-nav' not in en
    assert '<div class="site-layout site-landing">' in en
    assert '<a class="site-guide" href="guide.html">Guide</a>\n<nav class="site-lang"' in en


@pytest.mark.req('DOCS-SITE')
def test_landing_puts_the_store_badge_after_the_first_paragraph(tmp_path):
    landing_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    en=(out/'en/index.html').read_text(encoding='utf-8')
    assert '<p>First paragraph.</p>\n<p class="store-badge"><a href="https://apps.microsoft.com/detail/9NQBVZW2SW2X?hl=en-US">' in en
    assert en.count('class="store-badge"')==1


@pytest.mark.req('DOCS-SITE')
def test_landing_without_store_has_no_badge(tmp_path):
    landing_site(tmp_path,store=False);out=tmp_path/'_site'
    build(tmp_path,out)
    en=(out/'en/index.html').read_text(encoding='utf-8')
    assert 'store-badge' not in en
    assert '<p>First paragraph.</p>\n<ul class="actions">' in en


@pytest.mark.req('DOCS-SITE')
def test_landing_list_of_internal_links_becomes_actions(tmp_path):
    landing_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    assert (out/'index.html').read_text(encoding='utf-8').count('<ul class="actions">')==1
    en=(out/'en/index.html').read_text(encoding='utf-8')
    assert '<ul class="actions">\n<li><a href="install.html">I have books</a></li>\n<li><a href="first-story.html">New book</a></li>\n<li><a href="#the-check">The check</a></li>\n</ul>' in en


@pytest.mark.req('DOCS-SITE')
def test_list_with_text_outside_the_link_or_external_link_is_not_actions(tmp_path):
    landing_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    uk=(out/'index.html').read_text(encoding='utf-8')
    assert '<ul>\n<li><a href="guide.html">Посібник</a> і ще текст</li>' in uk
    assert '<ul>\n<li><a href="https://example.com/">Зовнішнє</a></li>' in uk


@pytest.mark.req('DOCS-SITE')
def test_actions_only_on_the_landing(tmp_path):
    site,_=landing_site(tmp_path);out=tmp_path/'_site'
    (site/'uk/guide.md').write_text('# Посібник\n\n- [Встановлення](install.md)\n',encoding='utf-8')
    build(tmp_path,out)
    assert '<ul>\n<li><a href="install.html">Встановлення</a></li>\n</ul>' in (out/'guide.html').read_text(encoding='utf-8')


@pytest.mark.req('DOCS-SITE')
def test_docs_menu_starts_with_the_guide_and_omits_the_landing(tmp_path):
    landing_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    en=(out/'en/install.html').read_text(encoding='utf-8')
    assert '<nav class="site-nav" aria-label="Sections"><ul>\n<li><a href="guide.html">Guide</a></li>\n<li><a href="install.html" aria-current="page">install</a></li>' in en
    assert 'href="index.html">About' not in en
    assert '<a class="site-brand" href="index.html">' in en


@pytest.mark.req('DOCS-SITE')
def test_layout_on_another_page_stops_the_build(tmp_path):
    site,manifest=landing_site(tmp_path)
    manifest['pages'][2]['layout']='landing';(site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    with pytest.raises(ValueError,match='сторінка install: layout "landing" може мати лише index'):build(tmp_path,tmp_path/'_site')


@pytest.mark.req('DOCS-SITE')
def test_unknown_layout_stops_the_build(tmp_path):
    landing_site(tmp_path,layout={'layout':'hero'})
    with pytest.raises(ValueError,match='сторінка index: layout може бути лише "landing"'):build(tmp_path,tmp_path/'_site')


@pytest.mark.req('DOCS-SITE')
def test_landing_without_guide_stops_the_build(tmp_path):
    site,manifest=landing_site(tmp_path)
    manifest['pages']=[page for page in manifest['pages'] if page['slug']!='guide'];(site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    with pytest.raises(ValueError,match='layout "landing" потребує сторінки guide'):build(tmp_path,tmp_path/'_site')
