"""Build the bilingual user-guide site from docs/site into a static directory (#29, DOCS-SITE).

No network and no model calls. Ukrainian pages go to the root, English ones to en/.
Links between pages are relative, so the built tree works from any folder. With `base_url` in the manifest
the pages also carry canonical, hreflang and Open Graph tags, and robots.txt, sitemap.xml and 404.html are written.
The output directory is written over, not emptied: build into a fresh directory (CI does) for an exact tree.
"""
import argparse
import html
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.site_common import IMAGES, LABELS, SITE, WAITLIST_PRIVACY_ANCHOR, heading_id, heading_text, load_manifest, page_path, page_slug

ROOT=Path(__file__).resolve().parents[1]
# Copies of the application icon (src/storygen/web/static/favicon.svg and app-icon.png); a test keeps them equal.
ICONS=('favicon.svg','apple-touch-icon.png')


def is_external(href):return bool(urlsplit(href).scheme) or href.startswith('//')


def rewrite_href(href,slugs):
    """`<slug>.md[#anchor]` inside the manifest becomes `<slug>.html[#anchor]`; everything else is unchanged."""
    if is_external(href) or href.startswith('#'):return href
    path,_,fragment=href.partition("#");path,fragment=unquote(path),unquote(fragment)
    slug=page_slug(path,slugs)
    if slug:return slug+'.html'+(f'#{fragment}' if fragment else '')
    return href


def image_target(root,source,src,lang):
    """Map an image path relative to the markdown file onto the copied images/ directory."""
    if is_external(src):return src
    resolved=(source.parent/src).resolve()
    images=(Path(root)/IMAGES).resolve()
    if not resolved.is_relative_to(images):return src
    prefix='' if lang=='uk' else '../'
    return prefix+'images/'+resolved.relative_to(images).as_posix()


def markdown():
    """CommonMark + tables; raw HTML is escaped, so every link goes through the checker."""
    return MarkdownIt('commonmark',{'html':False}).enable('table')


def is_action_item(tokens,start):
    """A list item that is one paragraph holding exactly one internal link and nothing else."""
    if [t.type for t in tokens[start:start+5]]!=['list_item_open','paragraph_open','inline','paragraph_close','list_item_close']:return False
    children=[c for c in tokens[start+2].children or []]
    if len(children)<3 or children[0].type!='link_open' or children[-1].type!='link_close':return False
    if any(c.type in ('link_open','link_close') for c in children[1:-1]):return False
    return not is_external(children[0].attrGet('href') or '')


def mark_actions(tokens):
    """DOCS-SITE-S13: on the landing a bullet list whose every item is one internal link becomes a row of buttons."""
    for index,token in enumerate(tokens):
        if token.type!='bullet_list_open':continue
        items=[];depth=0;cursor=index+1
        while not (tokens[cursor].type=='bullet_list_close' and depth==0):
            if tokens[cursor].type=='list_item_open' and depth==0:items.append(cursor)
            if tokens[cursor].type in ('bullet_list_open','ordered_list_open'):depth+=1
            if tokens[cursor].type in ('bullet_list_close','ordered_list_close'):depth-=1
            cursor+=1
        if items and all(is_action_item(tokens,item) for item in items):token.attrSet('class','actions')


def render(root,lang,slug,slugs,landing=False):
    md=markdown()
    source=page_path(root,lang,slug)
    tokens=md.parse(source.read_text(encoding='utf-8'))
    seen={}
    for index,token in enumerate(tokens):
        if token.type=='heading_open':token.attrSet('id',heading_id(heading_text(tokens[index+1]),seen))
        for child in token.children or []:
            if child.type=='link_open':child.attrSet('href',rewrite_href(child.attrGet('href') or '',slugs))
            elif child.type=='image':child.attrSet('src',image_target(root,source,child.attrGet('src') or '',lang))
    if landing:mark_actions(tokens)
    return md.renderer.render(tokens,md.options,{})


# WAITLIST-001: a page marked `"form": "waitlist"` in the manifest gets this form after its markdown, and only
# that page loads Turnstile. Raw HTML in markdown is escaped, so the builder owns the fragment and its texts.
# No `async`: deferred scripts run in page order, so visits.js has set the widget's label before this one draws it.
TURNSTILE_SCRIPT='<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" defer></script>'
PRIVACY_MAIL='<a href="mailto:privacy@obscurawriter.com">privacy@obscurawriter.com</a>'
WAITLIST_TEXT={
    'uk':{'title':'Повідомити мене','email':'Електронна пошта',
          'consent':'Погоджуюся, щоб мою адресу зберігали для одного листа про вихід платної версії, як описано в розділі «<a href="{href}">Список очікування</a>» сторінки «Приватність».',
          'submit':'Записатися',
          'ok':'Готово: ви в списку. Ми напишемо один раз, коли вийде платна версія.',
          'invalid':'Перевірте адресу й позначку згоди та надішліть форму ще раз.',
          'captcha':'Перевірка Cloudflare не пройшла або застаріла. Оновіть сторінку й спробуйте ще раз.',
          'error':f'Не вдалося записати адресу. Спробуйте пізніше або напишіть на {PRIVACY_MAIL}.',
          'noscript':'Форма потребує JavaScript: без нього перевірку Cloudflare Turnstile не пройти.'},
    'en':{'title':'Notify me','email':'Email',
          'consent':'I agree that my address is kept for one email about the paid version’s release, as described in the “<a href="{href}">Waitlist</a>” section of the Privacy page.',
          'submit':'Sign up',
          'ok':'Done: you are on the list. We will write once, when the paid version is released.',
          'invalid':'Check the address and the consent box, then send the form again.',
          'captcha':'The Cloudflare check failed or expired. Reload the page and try again.',
          'error':f'The address could not be saved. Try again later or write to {PRIVACY_MAIL}.',
          'noscript':'The form needs JavaScript: the Cloudflare Turnstile check cannot run without it.'},
}
RESULT_ROLES=(('ok','status'),('invalid','alert'),('captcha','alert'),('error','alert'))


def page_form(page):
    """None for an ordinary page, 'waitlist' for the waitlist page; any other value stops the build."""
    form=page.get('form')
    if form is None:return None
    if form!='waitlist':raise ValueError(f'site.json: сторінка {page.get("slug")}: form може бути лише "waitlist"')
    return form


def waitlist_settings(manifest):
    """The manifest's `waitlist` section: an https `action` and a `sitekey` of letters, digits, `_` and `-`."""
    section=manifest.get('waitlist')
    if not isinstance(section,dict):raise ValueError('site.json: сторінка з form потребує розділу waitlist з action і sitekey')
    action,sitekey=section.get('action'),section.get('sitekey')
    if not isinstance(action,str) or not action.startswith('https://') or any(ch.isspace() for ch in action) or not urlsplit(action).hostname:
        raise ValueError('site.json: waitlist.action має бути адресою https://')
    if not isinstance(sitekey,str) or not re.fullmatch(r'[0-9A-Za-z_-]+',sitekey):
        raise ValueError('site.json: waitlist.sitekey має містити лише літери, цифри, _ і -')
    return section


# #408 (WAITLIST-001-S17): one planned price for every visitor. With a `price` section the form page shows the
# price of its language before the form; there is no script and no variant. `price_test` (the two-price test of
# 04.12.2026) was withdrawn: it stops the build, so one JSON edit cannot bring different prices back.
PRICE_TEXT={'uk':'Запланована ціна: {price} разово. Може змінитися до релізу.','en':'Planned price: {price} one-time. May change before release.'}
# WAITLIST-001-S18: waitlist.js writes utm_source into the hidden `source` field when the form is sent.
WAITLIST_SCRIPT='waitlist.js'
# WAITLIST-001-S19: the link to the external anonymous price survey, inside the success block only.
SURVEY_TEXT={'uk':' <a href="{href}" target="_blank" rel="noopener noreferrer">Чотири питання про ціну</a> — анонімна форма, email не збирається.',
             'en':' <a href="{href}" target="_blank" rel="noopener noreferrer">Four questions about the price</a> — an anonymous form; no email is collected.'}


def needs_form_page(manifest,name):
    if not any(page_form(page) for page in manifest['pages']):
        raise ValueError(f'site.json: {name} потребує сторінки з form')


def price_settings(manifest):
    """None without `price`; otherwise one price per site language: 1–16 characters with a digit and without
    <>&", on a site that has a form page. Anything else, and any `price_test`, stops the build."""
    if 'price_test' in manifest:raise ValueError('site.json: price_test вилучено (#408): одна ціна для всіх — розділ price')
    section=manifest.get('price')
    if section is None:return None
    if not isinstance(section,dict):raise ValueError('site.json: price має бути об’єктом {мова: ціна}')
    for lang in manifest['languages']:
        value=section.get(lang)
        if not isinstance(value,str) or not 1<=len(value)<=16 or not re.search(r'[0-9]',value) or re.search(r'[<>&"]',value):
            raise ValueError(f'site.json: price.{lang} має бути ціною з цифрою, 1–16 символів без <>&"')
    needs_form_page(manifest,'price')
    return section


def survey_settings(manifest):
    """{} without `survey`; otherwise {lang: url} for the languages given. Each url is https with a host, without
    whitespace, a query or a fragment: the link must carry nothing that could tie an answer to a signup."""
    section=manifest.get('survey')
    if section is None:return {}
    if not isinstance(section,dict) or any(lang not in manifest['languages'] for lang in section):
        raise ValueError('site.json: survey має бути об’єктом {мова сайту: адреса}')
    for lang,url in section.items():
        parts=urlsplit(url) if isinstance(url,str) and url.startswith('https://') and not any(ch.isspace() for ch in url) else None
        if not parts or not parts.hostname or '@' in parts.netloc or parts.query or parts.fragment or '?' in url or '#' in url:
            raise ValueError(f'site.json: survey.{lang} має бути адресою https:// без параметрів і фрагмента')
    needs_form_page(manifest,'survey')
    return section


# WAITLIST-001-S25: visits.js counts opens; only the home page and the form page carry it.
VISITS_SCRIPT='visits.js'


def visits_script(manifest,lang,step):
    endpoint=waitlist_settings(manifest)['action'].rstrip('/')+'/visit'
    return (f'<script src="{"" if lang=="uk" else "../"}{VISITS_SCRIPT}" defer data-endpoint="{html.escape(endpoint,quote=True)}" '
            f'data-step="{step}"></script>\n')


# WAITLIST-001-S26: the form names the Privacy edition its page showed, so the Worker need not guess it by time.
EDITION={'uk':re.compile(r'^Редакція від (\d{2})\.(\d{2})\.(\d{4})\.',re.MULTILINE),'en':re.compile(r'^Version of (\d{2})\.(\d{2})\.(\d{4})\.',re.MULTILINE)}


def privacy_edition(root,manifest):
    dates={}
    for lang in manifest['languages']:
        path=page_path(root,lang,'privacy');found=EDITION[lang].search(path.read_text(encoding='utf-8')) if path.is_file() else None
        if not found:raise ValueError(f'privacy ({lang}): форма потребує дати редакції ДД.ММ.РРРР на початку сторінки')
        dates[lang]='-'.join(reversed(found.groups()))
    if len(set(dates.values()))!=1:raise ValueError(f'privacy: різні дати редакції: {dates}')
    return dates[lang]


def price_line(manifest,lang):
    prices=price_settings(manifest)
    return f'<p class="price">{html.escape(PRICE_TEXT[lang].replace("{price}",prices[lang]))}</p>\n' if prices else ''


def waitlist_form(manifest,lang,edition):
    esc=lambda value:html.escape(value,quote=True)
    settings=waitlist_settings(manifest);text=WAITLIST_TEXT[lang]
    consent=text['consent'].replace('{href}',esc(f'privacy.html#{WAITLIST_PRIVACY_ANCHOR[lang]}'))
    survey=survey_settings(manifest).get(lang)
    extra={'ok':SURVEY_TEXT[lang].replace('{href}',esc(survey))} if survey else {}
    results=''.join(f'<p class="waitlist-result" id="waitlist-{state}" role="{role}">{text[state]}{extra.get(state,"")}</p>\n' for state,role in RESULT_ROLES)
    return (f'<section class="waitlist" aria-labelledby="waitlist-form">\n<h2 id="waitlist-form">{text["title"]}</h2>\n{results}'
            f'<form class="waitlist-form" method="post" action="{esc(settings["action"])}">\n'
            f'<input type="hidden" name="lang" value="{lang}">\n'
            '<input type="hidden" name="source" value="">\n'
            f'<input type="hidden" name="edition" value="{edition}">\n'
            f'<label for="waitlist-email">{text["email"]}</label>\n'
            '<input id="waitlist-email" type="email" name="email" required autocomplete="email" maxlength="254">\n'
            f'<label class="waitlist-consent"><input type="checkbox" name="consent" value="yes" required> <span>{consent}</span></label>\n'
            f'<div class="cf-turnstile" data-sitekey="{esc(settings["sitekey"])}"></div>\n'
            f'<button type="submit">{text["submit"]}</button>\n</form>\n'
            f'<noscript><p>{text["noscript"]}</p></noscript>\n</section>\n')


LOCALES={'uk':'uk_UA','en':'en_US'}

# DOCS-SITE-S11: Google Ads and GA4 ids of the `ads` section; consent.js loads the Google tag only after consent.
ADS_FORMATS={'google_ads':re.compile(r'AW-[0-9]{4,20}'),'conversion_label':re.compile(r'[A-Za-z0-9_-]{1,64}'),'ga4':re.compile(r'G-[A-Z0-9]{4,20}')}
CONSENT_LABEL={'uk':'Налаштування cookies','en':'Cookie settings'}


def ads_settings(manifest):
    """None without an `ads` section; otherwise its three ids, each of its exact format, or the build stops."""
    section=manifest.get('ads')
    if section is None:return None
    if not isinstance(section,dict):raise ValueError('site.json: ads має бути об’єктом з google_ads, conversion_label і ga4')
    for name,pattern in ADS_FORMATS.items():
        value=section.get(name)
        if not isinstance(value,str) or not pattern.fullmatch(value):
            raise ValueError(f'site.json: ads.{name} має формат {pattern.pattern}')
    return {name:section[name] for name in ADS_FORMATS}


# DOCS-SITE: the official dark Microsoft Store badge, a local copy per language, under the menu of every page.
STORE_ID=re.compile(r'[0-9A-Z]{12}')
STORE_HL={'uk':'uk-UA','en':'en-US'}
STORE_ALT={'uk':'Завантажити з Microsoft Store','en':'Download from the Microsoft Store'}


def store_settings(manifest):
    """None without a `store` section; otherwise its product id, or the build stops."""
    section=manifest.get('store')
    if section is None:return None
    value=section.get('product_id') if isinstance(section,dict) else None
    if not isinstance(value,str) or not STORE_ID.fullmatch(value):raise ValueError('site.json: store.product_id має формат [0-9A-Z]{12}')
    return value


def store_badge(manifest,lang,base):
    product=store_settings(manifest)
    if not product:return ''
    return (f'<p class="store-badge"><a href="https://apps.microsoft.com/detail/{product}?hl={STORE_HL[lang]}">'
            f'<img src="{base}store-badge-{lang}.svg" alt="{STORE_ALT[lang]}" width="161" height="44"></a></p>\n')


def consent_script(ads,base):
    return (f'<script src="{base}consent.js" defer data-ads="{ads["google_ads"]}" data-conversion="{ads["conversion_label"]}" '
            f'data-ga4="{ads["ga4"]}" data-privacy="privacy.html"></script>\n')


def consent_button(ads,lang):
    return f'<button type="button" class="site-consent-open" data-consent-open>{CONSENT_LABEL[lang]}</button>\n' if ads else ''


def site_base_url(manifest):
    """The public address of the site (`base_url`), or None for a build without one (tests, local previews)."""
    url=manifest.get('base_url')
    if url is None:return None
    if not isinstance(url,str) or not url.startswith('https://') or not url.endswith('/') or any(ch.isspace() for ch in url) or not urlsplit(url).hostname:
        raise ValueError('site.json: base_url має бути адресою https://<хост>/ зі скісною рискою в кінці')
    return url


def public_url(base,lang,slug):
    """Absolute address of a page; the index of each language is its folder."""
    return base+('' if lang=='uk' else 'en/')+('' if slug=='index' else f'{slug}.html')


def head_meta(manifest,lang,slug,title):
    """Description, canonical, hreflang alternates (x-default: English) and Open Graph tags, one per line."""
    esc=lambda value:html.escape(value,quote=True)
    description=(manifest.get('description') or {}).get(lang)
    base=site_base_url(manifest);lines=[]
    if description:lines.append(f'<meta name="description" content="{esc(description)}">')
    if base:
        other='en' if lang=='uk' else 'uk'
        lines+=[f'<link rel="canonical" href="{esc(public_url(base,lang,slug))}">',
                *(f'<link rel="alternate" hreflang="{code}" href="{esc(public_url(base,code,slug))}">' for code in ('uk','en')),
                f'<link rel="alternate" hreflang="x-default" href="{esc(public_url(base,"en",slug))}">',
                '<meta property="og:type" content="website">','<meta property="og:site_name" content="Obscura Text Writer">',
                f'<meta property="og:title" content="{esc(title)}">',f'<meta property="og:url" content="{esc(public_url(base,lang,slug))}">',
                f'<meta property="og:locale" content="{LOCALES[lang]}">',f'<meta property="og:locale:alternate" content="{LOCALES[other]}">']
        if description:lines.append(f'<meta property="og:description" content="{esc(description)}">')
    return ''.join(line+'\n' for line in lines)


def landing_slug(manifest):
    """DOCS-SITE-S13: None without `layout`; 'index' when only the index page has `layout: "landing"`; else the build stops."""
    marked=[page for page in manifest['pages'] if 'layout' in page]
    for page in marked:
        if page['layout']!='landing':raise ValueError(f'site.json: сторінка {page["slug"]}: layout може бути лише "landing"')
        if page['slug']!='index':raise ValueError(f'site.json: сторінка {page["slug"]}: layout "landing" може мати лише index')
    if not marked:return None
    if 'guide' not in {page['slug'] for page in manifest['pages']}:raise ValueError('site.json: layout "landing" потребує сторінки guide')
    return 'index'


def after_first_paragraph(content,fragment):
    """Insert fragment after the first paragraph that follows the page heading."""
    heading=content.find('</h1>');end=content.find('</p>',max(heading,0))
    if end<0:return fragment+content
    end+=len('</p>\n') if content.startswith('</p>\n',end) else len('</p>')
    return content[:end]+fragment+content[end:]


def nav_icons(manifest):
    """{slug: icon} from `nav_icon`: one short symbol (an emoji), and on one menu item only, so it stands out."""
    icons={page['slug']:page['nav_icon'] for page in manifest['pages'] if 'nav_icon' in page}
    for slug,icon in icons.items():
        if not isinstance(icon,str) or not 1<=len(icon)<=4 or any(ch.isspace() or ch in '<>&"\'' for ch in icon):
            raise ValueError(f'site.json: сторінка {slug}: nav_icon має бути одним символом-емодзі')
    if len(icons)>1:raise ValueError(f'site.json: nav_icon може мати лише одна сторінка, а має {len(icons)}: {", ".join(icons)}')
    return icons


def page_html(template,manifest,lang,slug,content,scripts=''):
    pages=manifest['pages'];base='' if lang=='uk' else '../'
    ads=ads_settings(manifest)
    if ads:scripts=consent_script(ads,base)+scripts
    titles={page['slug']:page['title'][lang] for page in pages};icons=nav_icons(manifest)
    landing=landing_slug(manifest);is_landing=slug==landing
    label=lambda name:(f'<span class="nav-icon" aria-hidden="true">{icons[name]}</span> ' if name in icons else '')+html.escape(titles[name])
    nav='\n'.join(f'<li><a href="{page["slug"]}.html"'+(' aria-current="page"' if page['slug']==slug else '')+f'>{label(page["slug"])}</a></li>' for page in pages if page['slug']!=landing)
    store=store_badge(manifest,lang,base)
    sidebar='' if is_landing else f'<nav class="site-nav" aria-label="{LABELS[lang]["nav"]}"><ul>\n{nav}\n</ul>\n{store}</nav>\n'
    if is_landing:content=after_first_paragraph(content,store)
    guide=f'<a class="site-guide" href="guide.html">{html.escape(titles["guide"])}</a>\n' if is_landing else ''
    other='en' if lang=='uk' else 'uk'
    switch_href=f'en/{slug}.html' if lang=='uk' else f'../{slug}.html'
    # data-lang: site.js remembers a language picked here, so it wins over the browser languages.
    switch=f'<span>{LABELS[lang]["name"]}</span><a href="{switch_href}" hreflang="{other}" lang="{other}" data-lang="{other}">{LABELS[other]["name"]}</a>'
    home='index.html' if 'index' in titles else f'{pages[0]["slug"]}.html'
    values={'lang':lang,'title':html.escape(titles[slug]),'base':base,'home':home,'switch':switch,'alt':switch_href,
            'meta':head_meta(manifest,lang,slug,f'{titles[slug]} · Obscura Text Writer'),
            'scripts':scripts,'consent':consent_button(ads,lang),'sidebar':sidebar,'guide':guide,
            'layout':'site-layout site-landing' if is_landing else 'site-layout','content':content,'lang_label':LABELS[lang]['lang']}
    content=values.pop('content');out=template
    for key,value in values.items():out=out.replace('{'+key+'}',value)
    return out.replace('{content}',content)  # last: page text may contain literal {placeholders}


def build(root=ROOT,out=None):
    root=Path(root);out=Path(out) if out else root/'_site'
    if out.resolve()==root.resolve() or (out/'.git').exists():raise ValueError(f'не той каталог виходу: {out}')
    manifest=load_manifest(root);slugs={page['slug'] for page in manifest['pages']}
    template=(root/SITE/'template.html').read_text(encoding='utf-8')
    written=[];price_settings(manifest);survey_settings(manifest);landing=landing_slug(manifest)
    forms=any(page_form(page) for page in manifest['pages'])
    for lang in manifest['languages']:
        folder=out if lang=='uk' else out/lang
        folder.mkdir(parents=True,exist_ok=True)
        for page in manifest['pages']:
            target=folder/f'{page["slug"]}.html'
            content=render(root,lang,page['slug'],slugs,landing=page['slug']==landing);scripts=''
            if page_form(page):
                visits=visits_script(manifest,lang,'paid')
                content+=price_line(manifest,lang)+waitlist_form(manifest,lang,privacy_edition(root,manifest))
                scripts=visits+f'<script src="{"" if lang=="uk" else "../"}{WAITLIST_SCRIPT}" defer></script>\n'+TURNSTILE_SCRIPT+'\n'
            elif forms and page['slug']=='index':scripts=visits_script(manifest,lang,'home')
            target.write_text(page_html(template,manifest,lang,page['slug'],content,scripts),encoding='utf-8',newline='\n')
            written.append(target)
    badges=tuple(f'store-badge-{lang}.svg' for lang in manifest['languages']) if store_settings(manifest) else ()
    for name in ('site.css','site.js')+ICONS+badges+(('consent.js',) if ads_settings(manifest) else ())+((WAITLIST_SCRIPT,VISITS_SCRIPT) if forms else ()):shutil.copyfile(root/SITE/name,out/name);written.append(out/name)
    images=root/IMAGES
    if images.is_dir():
        for image in sorted(p for p in images.rglob('*') if p.is_file()):
            target=out/'images'/image.relative_to(images);target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(image,target);written.append(target)
    (out/'.nojekyll').write_text('',encoding='utf-8')
    base=site_base_url(manifest)
    if base:
        for name,text in (('robots.txt',robots_txt(base)),('sitemap.xml',sitemap_xml(manifest,base)),('404.html',not_found_html(base))):
            (out/name).write_text(text,encoding='utf-8',newline='\n');written.append(out/name)
    return written


def robots_txt(base):return f'User-agent: *\nAllow: /\n\nSitemap: {base}sitemap.xml\n'


def sitemap_xml(manifest,base):
    """Every page in both languages with its hreflang alternates; no dates, so equal sources give equal bytes."""
    esc=lambda value:html.escape(value,quote=True);rows=[]
    for page in manifest['pages']:
        alternates=''.join(f'<xhtml:link rel="alternate" hreflang="{code}" href="{esc(public_url(base,code,page["slug"]))}"/>' for code in ('uk','en'))
        for lang in manifest['languages']:rows.append(f'<url><loc>{esc(public_url(base,lang,page["slug"]))}</loc>{alternates}</url>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
            +'\n'.join(rows)+'\n</urlset>\n')


def not_found_html(base):
    """Bilingual page for any missing address. Pages serves it at that address, so every link is absolute."""
    esc=html.escape(base,quote=True)
    return f'''<!doctype html>
<html lang="uk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Сторінку не знайдено · Page not found · Obscura Text Writer</title>
<link rel="icon" href="{esc}favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{esc}apple-touch-icon.png">
<link rel="stylesheet" href="{esc}site.css">
</head>
<body>
<header class="site-header"><a class="site-brand" href="{esc}">Obscura Text Writer</a></header>
<main class="site-main">
<h1>Сторінку не знайдено</h1>
<p>Такої сторінки немає. Перейдіть на <a href="{esc}">головну сторінку інструкцій</a>.</p>
<h2 lang="en">Page not found</h2>
<p lang="en">This page does not exist. Go to the <a href="{esc}en/">user guide home page</a>.</p>
</main>
</body>
</html>
'''


def main(argv=None):
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')  # Windows consoles default to a legacy code page
    parser=argparse.ArgumentParser(description='Зібрати сайт інструкцій із docs/site.')
    parser.add_argument('--out',default='_site')
    args=parser.parse_args(argv)
    written=build(ROOT,ROOT/args.out)
    print(f'Сайт зібрано: {len(written)} файлів у {args.out}/')
    return 0


if __name__=='__main__':sys.exit(main())
