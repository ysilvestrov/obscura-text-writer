"""WAITLIST-001 on the site: the builder renders the waitlist form (S07), the publish gate (S10)."""
import json
import re
import shutil
import subprocess

import pytest

from scripts import check_site
from scripts.build_site import TURNSTILE_SCRIPT, build
from tests.test_docs_site import ROOT, make_site

ACTION='https://waitlist.obscurawriter.com/'
TEST_KEY='1x00000000000000000000AA'
PRIVACY={'uk':'# Приватність\n\nРедакція від 02.01.2027. Текст.\n\n## Список очікування\n\nАдреса.\n',
         'en':'# Privacy\n\nVersion of 02.01.2027. Text.\n\n## Waitlist\n\nAddress.\n'}


def waitlist_site(root,form='waitlist',section=None,privacy=None,extra=None,home=False):
    """make_site plus a `paid` page with the form and a `privacy` page, pairs confirmed."""
    site=make_site(root)
    for lang in ['uk','en']:
        (site/lang/'paid.md').write_text('# Платна версія\n' if lang=='uk' else '# Paid version\n',encoding='utf-8')
        (site/lang/'privacy.md').write_text((privacy or PRIVACY)[lang],encoding='utf-8')
    manifest=json.loads((site/'site.json').read_text(encoding='utf-8'))
    paid={'slug':'paid','title':{'uk':'Платна версія','en':'Paid version'}}
    if form is not None:paid['form']=form
    manifest['pages']+=[paid,{'slug':'privacy','title':{'uk':'Приватність','en':'Privacy'}}]
    if home:
        for lang in ['uk','en']:(site/lang/'index.md').write_text('# Obscura\n',encoding='utf-8')
        manifest['pages'].insert(0,{'slug':'index','title':{'uk':'Головна','en':'Home'}})
    if section!='missing':manifest['waitlist']=section or {'action':ACTION,'sitekey':TEST_KEY}
    manifest.update(extra or {})
    for name in ['waitlist.js','visits.js']:shutil.copyfile(ROOT/'docs/site'/name,site/name)
    (site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    for page in manifest['pages']:check_site.rehash(root,page['slug'])
    return site


def read(path):return path.read_text(encoding='utf-8')


@pytest.mark.req('WAITLIST-001')
def test_s07_form_only_on_the_form_page(tmp_path):
    waitlist_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    for lang,prefix,anchor in [('uk','','список-очікування'),('en','en/','waitlist')]:
        page=read(out/f'{prefix}paid.html')
        assert f'action="{ACTION}"' in page and f'data-sitekey="{TEST_KEY}"' in page and TURNSTILE_SCRIPT in page
        assert f'name="lang" value="{lang}"' in page
        for state in ['ok','invalid','captcha','error']:assert f'id="waitlist-{state}"' in page
        assert f'href="privacy.html#{anchor}"' in page and 'mailto:privacy@obscurawriter.com' in page and '<noscript>' in page
        other=read(out/f'{prefix}install.html')
        assert 'challenges.cloudflare.com' not in other and 'waitlist-form' not in other


@pytest.mark.req('WAITLIST-001')
def test_s07_other_pages_unchanged_by_the_form(tmp_path):
    waitlist_site(tmp_path/'with');waitlist_site(tmp_path/'without',form=None)
    build(tmp_path/'with',tmp_path/'a');build(tmp_path/'without',tmp_path/'b')
    for name in ['install.html','privacy.html','en/install.html','en/privacy.html']:
        assert (tmp_path/'a'/name).read_bytes()==(tmp_path/'b'/name).read_bytes(),name
    assert 'challenges.cloudflare.com' not in read(tmp_path/'b/paid.html')


@pytest.mark.req('WAITLIST-001')
@pytest.mark.parametrize('form,section',[
    ('waitlist','missing'),
    ('waitlist',{'action':'http://waitlist.obscurawriter.com/','sitekey':TEST_KEY}),
    ('waitlist',{'action':ACTION,'sitekey':'a b'}),
    ('other',None),
])
def test_s07_bad_waitlist_section_stops_the_build(tmp_path,form,section):
    waitlist_site(tmp_path,form=form,section=section)
    with pytest.raises(ValueError,match='site.json'):build(tmp_path,tmp_path/'_site')


@pytest.mark.req('WAITLIST-001')
@pytest.mark.parametrize('lang,heading,error',[
    ('en','# Privacy\n\n## Mailing list\n','paid: фрагмент форми посилається на privacy.html#waitlist (en), а такого якоря немає'),
    ('uk','# Приватність\n\n## Розсилка\n','paid: фрагмент форми посилається на privacy.html#список-очікування (uk), а такого якоря немає'),
])
def test_s07_missing_privacy_anchor_fails_the_check(tmp_path,lang,heading,error):
    waitlist_site(tmp_path)
    assert check_site.check(tmp_path)==[]
    (tmp_path/f'docs/site/{lang}/privacy.md').write_text(heading,encoding='utf-8')
    check_site.rehash(tmp_path,'privacy')
    assert check_site.check(tmp_path)==[error]


@pytest.mark.req('WAITLIST-001')
def test_s07_form_without_a_privacy_page_fails_the_check(tmp_path):
    waitlist_site(tmp_path)
    manifest=json.loads(read(tmp_path/'docs/site/site.json'))
    manifest['pages']=[page for page in manifest['pages'] if page['slug']!='privacy']
    (tmp_path/'docs/site/site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    sync=json.loads(read(tmp_path/'docs/site/sync.json'));sync.pop('privacy')
    (tmp_path/'docs/site/sync.json').write_text(json.dumps(sync),encoding='utf-8')
    errors=check_site.check(tmp_path)
    assert any('сторінки privacy немає в маніфесті' in error for error in errors),errors


REAL_KEY='0x4AAAAAAAexampleexample'
DATABASE='01234567-89ab-cdef-0123-456789abcdef'
WRANGLER=(ROOT/'workers/waitlist/wrangler.toml').read_text(encoding='utf-8')


def publishable(root,sitekey=REAL_KEY,database=DATABASE,origins='https://obscurawriter.com'):
    """A waitlist site with base_url and a copy of wrangler.toml carrying the given values."""
    site=waitlist_site(root,section={'action':ACTION,'sitekey':sitekey})
    manifest=json.loads((site/'site.json').read_text(encoding='utf-8'))
    manifest['base_url']='https://obscurawriter.com/'
    (site/'site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    text=re.sub(r'(?m)^database_id = ".*"$',f'database_id = "{database}"',WRANGLER)
    assert f'database_id = "{database}"' in text
    text=text.replace('ALLOWED_ORIGINS = "https://obscurawriter.com"',f'ALLOWED_ORIGINS = "{origins}"')
    (root/'workers/waitlist').mkdir(parents=True,exist_ok=True)
    (root/'workers/waitlist/wrangler.toml').write_text(text,encoding='utf-8')


SITEKEY_PROBLEM='site.json: waitlist.sitekey — заглушка чи тестовий ключ; потрібен публічний ключ віджета Turnstile (0x…)'
DATABASE_PROBLEM='workers/waitlist/wrangler.toml: database_id — заглушка; впишіть id бази з wrangler d1 create'
ORIGIN_PROBLEM='workers/waitlist/wrangler.toml: ALLOWED_ORIGINS має бути рівно "https://obscurawriter.com" (без localhost)'
DOMAIN_PROBLEM='workers/waitlist/wrangler.toml: власний домен Worker не збігається з хостом waitlist.action'


@pytest.mark.req('WAITLIST-001')
def test_s10_placeholders_block_publication(tmp_path):
    publishable(tmp_path,sitekey='REPLACE_WITH_SITEKEY',database='REPLACE_WITH_DATABASE_ID')
    assert check_site.publication_problems(tmp_path)==[SITEKEY_PROBLEM,DATABASE_PROBLEM]
    publishable(tmp_path/'test-key',sitekey=TEST_KEY)
    assert check_site.publication_problems(tmp_path/'test-key')==[SITEKEY_PROBLEM]


@pytest.mark.req('WAITLIST-001')
def test_s10_localhost_origin_blocks_publication(tmp_path):
    publishable(tmp_path,origins='https://obscurawriter.com,http://localhost:8000')
    assert check_site.publication_problems(tmp_path)==[ORIGIN_PROBLEM]


@pytest.mark.req('WAITLIST-001')
def test_s10_action_off_the_worker_domain_blocks_publication(tmp_path):
    publishable(tmp_path)
    toml=tmp_path/'workers/waitlist/wrangler.toml'
    toml.write_text(read(toml).replace('custom_domain = true','custom_domain = false'),encoding='utf-8')
    assert check_site.publication_problems(tmp_path)==[DOMAIN_PROBLEM]


@pytest.mark.req('WAITLIST-001')
def test_s10_bad_form_value_is_a_problem_not_a_crash(tmp_path):
    publishable(tmp_path)
    manifest=json.loads(read(tmp_path/'docs/site/site.json'))
    next(page for page in manifest['pages'] if page['slug']=='paid')['form']='custom'
    (tmp_path/'docs/site/site.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    problems=check_site.publication_problems(tmp_path)
    assert len(problems)==1 and 'form може бути лише "waitlist"' in problems[0],problems


@pytest.mark.req('WAITLIST-001')
def test_s10_site_without_a_form_needs_nothing(tmp_path):
    make_site(tmp_path)
    assert check_site.publication_problems(tmp_path)==[]


@pytest.mark.req('WAITLIST-001')
def test_s10_ready_site_publishes(tmp_path,monkeypatch,capsys):
    publishable(tmp_path)
    assert check_site.publication_problems(tmp_path)==[]
    monkeypatch.setattr(check_site,'ROOT',tmp_path)
    assert check_site.main(['--publish'])==0
    assert 'Сайт готовий до публікації.' in capsys.readouterr().out
    publishable(tmp_path/'bad',sitekey='REPLACE_WITH_SITEKEY')
    monkeypatch.setattr(check_site,'ROOT',tmp_path/'bad')
    assert check_site.main(['--publish'])==1
    assert capsys.readouterr().out==SITEKEY_PROBLEM+'\n'


PRICE={'uk':'$19','en':'$39'}
SURVEY={'uk':'https://forms.example/uk-form','en':'https://forms.example/en-form'}


@pytest.mark.req('WAITLIST-001')
def test_s17_one_price_before_the_form(tmp_path):
    waitlist_site(tmp_path,extra={'price':PRICE});out=tmp_path/'_site'
    build(tmp_path,out)
    lines={'uk':'<p class="price">Запланована ціна: $19 разово. Може змінитися до релізу.</p>',
           'en':'<p class="price">Planned price: $39 one-time. May change before release.</p>'}
    for lang,prefix in [('uk',''),('en','en/')]:
        page=read(out/f'{prefix}paid.html')
        assert page.count('class="price"')==1 and lines[lang] in page
        assert page.index(lines[lang])<page.index('<section class="waitlist"')
        assert 'price-test' not in page and 'name="variant"' not in page and 'data-price' not in page
        assert 'class="price"' not in read(out/f'{prefix}install.html')
    assert not (out/'price-test.js').exists()


@pytest.mark.req('WAITLIST-001')
def test_s17_without_price_there_is_no_price_line(tmp_path):
    waitlist_site(tmp_path/'with',extra={'price':PRICE});waitlist_site(tmp_path/'without')
    build(tmp_path/'with',tmp_path/'a');build(tmp_path/'without',tmp_path/'b')
    for name in ['paid.html','en/paid.html']:
        assert 'class="price"' not in read(tmp_path/'b'/name)
        assert read(tmp_path/'a'/name).replace(re.search(r'<p class="price">[^<]*</p>\n',read(tmp_path/'a'/name))[0],'')==read(tmp_path/'b'/name)


@pytest.mark.req('WAITLIST-001')
@pytest.mark.parametrize('extra,form,error',[
    ({'price':'$19'},'waitlist','price має бути об’єктом'),
    ({'price':{'uk':'$19'}},'waitlist','price.en має бути ціною'),
    ({'price':{'uk':'$19','en':''}},'waitlist','price.en має бути ціною'),
    ({'price':{'uk':'$19','en':'<b>39'}},'waitlist','price.en має бути ціною'),
    ({'price':{'uk':'$19','en':'free'}},'waitlist','price.en має бути ціною'),
    ({'price':{'uk':'$19','en':'$39'+'0'*14}},'waitlist','price.en має бути ціною'),
    ({'price':PRICE},None,'price потребує сторінки з form'),
    ({'price_test':{'uk':{'low':'$19','high':'$29'},'en':{'low':'$39','high':'$49'}}},'waitlist','price_test вилучено'),
    ({'price':PRICE,'price_test':{}},'waitlist','price_test вилучено'),
])
def test_s17_bad_price_or_any_price_test_stops_the_build(tmp_path,extra,form,error):
    waitlist_site(tmp_path,form=form,extra=extra)
    with pytest.raises(ValueError,match=error):build(tmp_path,tmp_path/'_site')


@pytest.mark.req('WAITLIST-001')
def test_s18_source_field_and_script_only_on_the_form_page(tmp_path):
    waitlist_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    for prefix,base in [('',''),('en/','../')]:
        page=read(out/f'{prefix}paid.html')
        assert page.count('<input type="hidden" name="source" value="">')==1
        assert page.index('name="source"')>page.index('<form class="waitlist-form"')
        assert f'<script src="{base}waitlist.js" defer></script>' in page
        other=read(out/f'{prefix}install.html')
        assert 'waitlist.js' not in other and 'name="source"' not in other
    assert (out/'waitlist.js').read_bytes()==(ROOT/'docs/site/waitlist.js').read_bytes()


@pytest.mark.req('WAITLIST-001')
def test_s18_site_without_a_form_has_no_script(tmp_path):
    waitlist_site(tmp_path,form=None);out=tmp_path/'_site'
    build(tmp_path,out)
    assert not (out/'waitlist.js').exists()
    assert 'waitlist.js' not in read(out/'paid.html')


@pytest.mark.req('WAITLIST-001')
def test_s18_source_script():
    node=shutil.which('node')
    if node is None:pytest.fail('Node.js ≥ 22 потрібен для тесту скрипта форми')
    result=subprocess.run([node,'--test-reporter=tap',str(ROOT/'tests/web/js/site_waitlist_source.mjs')],capture_output=True,encoding='utf-8',errors='replace',timeout=60)
    assert result.returncode==0,result.stdout+result.stderr
    assert '# pass 4' in result.stdout and '# fail 0' in result.stdout,result.stdout


@pytest.mark.req('WAITLIST-001')
def test_s19_survey_link_only_in_the_success_block(tmp_path):
    waitlist_site(tmp_path,extra={'survey':SURVEY});out=tmp_path/'_site'
    build(tmp_path,out)
    for lang,prefix,label in [('uk','','Чотири питання про ціну'),('en','en/','Four questions about the price')]:
        page=read(out/f'{prefix}paid.html')
        link=f'<a href="{SURVEY[lang]}" target="_blank" rel="noopener noreferrer">{label}</a>'
        assert page.count(SURVEY[lang])==1 and page.count('forms.example')==1
        ok=re.search(r'<p class="waitlist-result" id="waitlist-ok" role="status">[^\n]*</p>',page)[0]
        assert link in ok


@pytest.mark.req('WAITLIST-001')
def test_s19_without_an_address_the_page_is_unchanged(tmp_path):
    waitlist_site(tmp_path/'one',extra={'survey':{'en':SURVEY['en']}});waitlist_site(tmp_path/'none')
    build(tmp_path/'one',tmp_path/'a');build(tmp_path/'none',tmp_path/'b')
    assert (tmp_path/'a/paid.html').read_bytes()==(tmp_path/'b/paid.html').read_bytes()
    ok='Done: you are on the list. We will write once, when the paid version is released.'
    link=' <a href="https://forms.example/en-form" target="_blank" rel="noopener noreferrer">Four questions about the price</a> — an anonymous form; no email is collected.'
    assert read(tmp_path/'b/en/paid.html').count(ok+'</p>')==1
    assert read(tmp_path/'a/en/paid.html')==read(tmp_path/'b/en/paid.html').replace(ok+'</p>',ok+link+'</p>')


@pytest.mark.req('WAITLIST-001')
@pytest.mark.parametrize('survey,form,error',[
    ('https://forms.example/f','waitlist','survey має бути об’єктом'),
    ({'de':'https://forms.example/f'},'waitlist','survey має бути об’єктом'),
    ({'uk':'https://forms.example/f?usp=sharing'},'waitlist','survey.uk має бути адресою'),
    ({'uk':'https://forms.example/f?'},'waitlist','survey.uk має бути адресою'),
    ({'uk':'https://forms.example/f#x'},'waitlist','survey.uk має бути адресою'),
    ({'uk':'http://forms.example/f'},'waitlist','survey.uk має бути адресою'),
    ({'uk':'https://forms.example/a b'},'waitlist','survey.uk має бути адресою'),
    ({'uk':'https://'},'waitlist','survey.uk має бути адресою'),
    ({'uk':42},'waitlist','survey.uk має бути адресою'),
    ({'uk':'https://user@forms.example/f'},'waitlist','survey.uk має бути адресою'),
    ({'uk':'https://forms.example/f'},None,'survey потребує сторінки з form'),
])
def test_s19_bad_survey_stops_the_build(tmp_path,survey,form,error):
    waitlist_site(tmp_path,form=form,extra={'survey':survey})
    with pytest.raises(ValueError,match=error):build(tmp_path,tmp_path/'_site')


@pytest.mark.req('WAITLIST-001')
def test_s24_visits_script():
    node=shutil.which('node')
    if node is None:pytest.fail('Node.js ≥ 22 потрібен для тесту лічильника відкриттів')
    result=subprocess.run([node,'--test-reporter=tap',str(ROOT/'tests/web/js/site_visits.mjs')],capture_output=True,encoding='utf-8',errors='replace',timeout=60)
    assert result.returncode==0,result.stdout+result.stderr
    assert '# pass 15' in result.stdout and '# fail 0' in result.stdout,result.stdout


@pytest.mark.req('WAITLIST-001')
def test_s25_visits_script_on_the_home_and_form_pages(tmp_path):
    waitlist_site(tmp_path,home=True);out=tmp_path/'_site'
    build(tmp_path,out)
    for prefix,base in [('',''),('en/','../')]:
        tag=f'<script src="{base}visits.js" defer data-endpoint="https://waitlist.obscurawriter.com/visit" data-step="%s"></script>\n'
        assert tag%'home' in read(out/f'{prefix}index.html')
        assert 'challenges.cloudflare.com' not in read(out/f'{prefix}index.html')
        assert tag%'paid'+f'<script src="{base}waitlist.js" defer></script>\n'+TURNSTILE_SCRIPT+'\n' in read(out/f'{prefix}paid.html')
        for other in ['install','privacy']:assert 'visits.js' not in read(out/f'{prefix}{other}.html')
    assert 'async' not in TURNSTILE_SCRIPT
    assert (out/'visits.js').read_bytes()==(ROOT/'docs/site/visits.js').read_bytes()


@pytest.mark.req('WAITLIST-001')
def test_s25_site_without_a_form_counts_nothing(tmp_path):
    waitlist_site(tmp_path,form=None,home=True);out=tmp_path/'_site'
    build(tmp_path,out)
    assert not (out/'visits.js').exists()
    for name in ['index.html','paid.html','en/index.html']:assert 'visits.js' not in read(out/name)


@pytest.mark.req('WAITLIST-001')
def test_s26_form_names_the_privacy_edition(tmp_path):
    waitlist_site(tmp_path);out=tmp_path/'_site'
    build(tmp_path,out)
    for name in ['paid.html','en/paid.html']:assert read(out/name).count('<input type="hidden" name="edition" value="2027-01-02">')==1


@pytest.mark.req('WAITLIST-001')
@pytest.mark.parametrize('english,error',[
    (PRIVACY['en'].replace('02.01.2027','03.01.2027'),'різні дати редакції'),
    (PRIVACY['en'].replace('Version of 02.01.2027. ',''),r'privacy \(en\): форма потребує дати редакції'),
])
def test_s26_unclear_privacy_edition_stops_the_build(tmp_path,english,error):
    waitlist_site(tmp_path,privacy={**PRIVACY,'en':english})
    with pytest.raises(ValueError,match=error):build(tmp_path,tmp_path/'_site')


@pytest.mark.req('WAITLIST-001')
@pytest.mark.parametrize('lang,address',[('uk','https://obscurawriter.com/paid.html?visits=off'),('en','https://obscurawriter.com/en/paid.html?visits=off')])
def test_s25_privacy_page_gives_the_switch(lang,address):
    assert f']({address})' in read(ROOT/f'docs/site/{lang}/privacy.md')
