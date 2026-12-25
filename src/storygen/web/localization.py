"""Presentation locale; never translate author content or mutate domain state."""
from functools import lru_cache
from importlib.resources import files
import json
import re

SUPPORTED = {'uk', 'en'}


def choose_locale(preference=None, accept_language=''):
    if preference in SUPPORTED:
        return preference
    candidates=[]
    for index, item in enumerate((accept_language or '').split(',')):
        pieces=item.strip().lower().split(';')
        primary=pieces[0].split('-')[0]
        try:
            quality=next((float(p.strip()[2:]) for p in pieces[1:] if p.strip().startswith('q=')),1.0)
        except ValueError:
            continue
        if primary in SUPPORTED and 0 < quality <= 1:
            candidates.append((-quality,index,primary))
    return min(candidates)[2] if candidates else 'uk'


@lru_cache(maxsize=1)
def catalogs():
    return json.loads(files('storygen.web').joinpath('static','i18n.json').read_text(encoding='utf8'))


def translate(key, locale='uk', **params):
    messages=catalogs().get(locale,catalogs()['uk'])
    text=messages.get(key,catalogs()['uk'].get(key,key))
    import re
    return re.sub(r'{(p\d+)}',lambda match:str(params[match[1]]) if match[1] in params else match[0],text)


def request_locale(request):
    return choose_locale(request.cookies.get('obscura_locale'),request.headers.get('accept-language',''))


@lru_cache(maxsize=1)
def _diagnostic_catalog():
    import re
    exact={value:key for key,value in catalogs()['uk'].items() if not re.search(r'{p\d+}',value)}
    patterns=[]
    for key,value in catalogs()['uk'].items():
        names=re.findall(r'{(p\d+)}',value)
        if not names or len(re.sub(r'{p\d+}','',value))<8:
            continue
        parts=re.split(r'{p\d+}',value)
        pattern='^'+r'([\s\S]*?)'.join(re.escape(part) for part in parts)+'$'
        patterns.append((sum(map(len,parts)),re.compile(pattern),key,names))
    return exact,sorted(patterns,key=lambda row:-row[0])


# Catalog parameters that hold a "; "-joined list of other catalog diagnostics.
_LIST_PARAMS={'rating.guard.participants':('p1',r'; (?=персонаж «|вік персонажа «|і ще \d+$)')}
# Catalog parameters that hold another application diagnostic (a place in the editor DOCX, a scene's failure reason).
def _nested_params(key):
    if key.startswith('editor_import.server.reader.at.'):return ('p0',)
    if key=='editor_import.server.scene.not_imported':return ('p1',)
    if key=='memory_facts.server.skipped_reason':return ('p0',)
    if key=='place_setting.server.scene_warning':return ('p1',)  # the stage's failure text after the scene title
    if key=='editor.stopped_failed':return ('p3',)  # EDIT-LOOP-STOP-S06: why the last pass failed
    if key in {'generation.no_retry_tail','generation.retry_failed_tail','generation.original_kept','literary.server.too_large','link_fix.server.saved'}:return ('p0',)  # RUN-AUTO-RETRY: a stage error before its tail
    return ()


# `{p0}: {p1}` keys (too short for the generic patterns): p0 is author text, p1 one of the listed exact diagnostics.
_SUFFIX_PARAMS={'manuscript_import.server.scene_warning':('manuscript_import.server.long_paragraph','manuscript_import.server.does_not_fit')}


def _suffixed(text,locale):
    for key,inner in _SUFFIX_PARAMS.items():
        for name in inner:
            tail=': '+catalogs()['uk'][name]
            if text.endswith(tail) and len(text)>len(tail):
                return translate(key,locale,p0=text[:-len(tail)],p1=translate(name,locale))
    return None


# Short list items below the generic pattern length threshold.
_LIST_ITEMS={'rating.guard.more':re.compile(r'і ще (\d+)')}


def _list_item(item,locale):
    for key,pattern in _LIST_ITEMS.items():
        match=pattern.fullmatch(item)
        if match:return translate(key,locale,p0=match[1])
    return diagnostic(item,locale)


def _retried_body(text,locale):
    """The text before «Повтор після паузи теж не вдався.»: `retry_failed_text` ends a diagnostic without a stop with one."""
    translated=diagnostic(text,locale)
    if translated==text and text.endswith('.') and len(text)>1:
        return diagnostic(text[:-1],locale)+'.'
    return translated


def diagnostic(text,locale='uk'):
    """Only call for application diagnostics, never author fields/documents."""
    if locale=='uk' or not isinstance(text,str):
        return text
    http=re.fullmatch(r'HTTP (\d{3}): ([\s\S]+) Автоматичного повтору немає\.',text) if len(text)<=6000 else None
    if http:return translate('generation.http_failure',locale,p0=http[1],p1=diagnostic(http[2],locale))
    retry=re.fullmatch(r'([\s\S]+) Автоматичного повтору немає\.',text) if len(text)<=6000 else None
    if retry:return translate('generation.no_retry',locale,p0=diagnostic(retry[1],locale))
    # RUN-AUTO-RETRY: a failed automatic retry ends the run error with its own sentence (`worker.py::retry_failed_text`).
    http=re.fullmatch(r'HTTP (\d{3}): ([\s\S]+) Повтор після паузи теж не вдався\.',text) if len(text)<=6000 else None
    if http:return translate('generation.http_retry_failed',locale,p0=http[1],p1=_retried_body(http[2],locale))
    retry=re.fullmatch(r'([\s\S]+) Повтор після паузи теж не вдався\.',text) if len(text)<=6000 else None
    if retry:return translate('generation.retry_failed_after',locale,p0=_retried_body(retry[1],locale))
    exact,patterns=_diagnostic_catalog()
    if text in exact:
        return translate(exact[text],locale)
    if len(text)<=6000:
        for _,pattern,key,names in patterns:
            match=pattern.fullmatch(text)
            if match:
                params=dict(zip(names,match.groups()))
                if key in _LIST_PARAMS:
                    # Application-built list of diagnostics; character names inside stay untranslated.
                    param,separator=_LIST_PARAMS[key]
                    params[param]='; '.join(_list_item(item,locale) for item in re.split(separator,params[param]))
                for name in _nested_params(key):
                    params[name]=diagnostic(params[name],locale)
                return translate(key,locale,**params)
    suffixed=_suffixed(text,locale) if len(text)<=6000 else None
    if suffixed is not None:return suffixed
    for prefix,translated in [('Некоректні дані: ','Invalid data: '),('Помилка Стиліста: ','Copyeditor error: '),('Помилка Драматурга: ','Plotter error: '),('Помилка пам’яті: ','Memory error: ')]:
        if text.startswith(prefix):
            return translated+diagnostic(text[len(prefix):],locale)
    return text
