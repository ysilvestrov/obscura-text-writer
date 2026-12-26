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
        if key.startswith('composed.'):continue  # only `_composed` reads them: as patterns they fit foreign texts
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


# R24-MESSAGES-S03: messages built from several reasons joined with «; » or from a nested one; as in i18n.js.
_NUMBER=r'(\d+)'
_WORD=r'([^\s;]+)'  # an open-ended last parameter
_ELEMENT_LIMIT=1500  # the longest real element is four titles of 200 characters and its own words
_CAST_START=re.compile('; (?=Невідомий персонаж: |Неоднозначне ім’я: )')
_ORDER_ITEMS=(('composed.order.no_arc',{'p0':_NUMBER}),('composed.order.meeting',{'p0':_NUMBER}),
              ('composed.order.backwards',{'p0':_NUMBER,'p3':_NUMBER}))
_LABELS=(('memory.violation.path.response',{}),*((key,{'p0':_NUMBER}) for key in (
    'memory.violation.path.operation','composed.edit','memory.violation.path.add','memory.violation.path.change',
    'memory.violation.path.core','memory.violation.path.threads')),
    ('memory.violation.path.element',{'p0':r'([!-~]+)','p1':_NUMBER}))
# Evaluator reasons with parameters.
_EVALUATOR_ITEMS=(('d_2f8697e21c8a',{'p0':_WORD}),('d_8fc19c62f5b9',{'p0':_WORD}),('d_9a23916bd681',{'p0':_WORD}),
                  ('d_cd521c298351',{'p0':_WORD}),('d_f9bc86445267',{}),('models.missing_in_catalog',{}),('models.not_uncensored',{}))
_ROLE_ERRORS=(('Помилка Стиліста: ','Copyeditor error: '),('Помилка Драматурга: ','Plotter error: '),('Помилка пам’яті: ','Memory error: '))


@lru_cache(maxsize=None)
def _template(key,shapes,tail=''):
    """The Ukrainian catalog text as a pattern; `shapes` narrows single parameters."""
    shapes=dict(shapes)
    parts=re.split(r'{(p\d+)}',catalogs()['uk'][key])
    return re.compile(''.join(shapes.get(part,r'([\s\S]*?)') if i%2 else re.escape(part) for i,part in enumerate(parts))+tail),parts[1::2]


def _match(key,shapes,text):
    pattern,names=_template(key,tuple(shapes.items()))
    match=pattern.fullmatch(text)
    return dict(zip(names,match.groups())) if match else None


def _any_of(items,text,locale):
    for key,shapes in items:
        params=_match(key,shapes,text)
        if params is not None:return translate(key,locale,**params)
    return None


def _exact(text,locale):
    exact,_=_diagnostic_catalog()
    return translate(exact[text],locale) if text in exact else None


def _reason(text,locale):
    """[label: ][path: ]reason, where the reason is a whole catalog text and the path a word of the answer's schema."""
    head=''
    for key,shapes in _LABELS:
        pattern,names=_template(key,tuple(shapes.items()),': ')
        match=pattern.match(text)
        if match:
            head=translate(key,locale,**dict(zip(names,match.groups())))+': ';text=text[match.end():]
            break
    path=re.match(r'[!-~]+: ',text)
    if path:head+=path[0];text=text[path.end():]
    reason=_exact(text,locale)
    return None if reason is None else head+reason


def _elements(text,element,*,strict,span=None):
    """Translate a «; » list element by element: the shortest run of fragments that is a known element, so a separator
    inside a title does not break it. An unknown fragment refuses the whole text (strict) or stays as it is."""
    fragments=text.split('; ');result=[];known=False;start=0
    while start<len(fragments):
        candidate=fragments[start];end=start+1;translated=element(candidate)
        while translated is None and end<len(fragments) and end-start<(span or len(fragments)):
            candidate+='; '+fragments[end];end+=1
            if len(candidate)>_ELEMENT_LIMIT:break
            translated=element(candidate)
        if translated is not None:result.append(translated);known=True;start=end
        elif strict:return None
        else:result.append(fragments[start]);start+=1
    return '; '.join(result) if known else None


def _composed(text,locale):
    cast=_match('composed.cast',{},text)
    if cast:
        items=[_any_of((('composed.cast.unknown',{}),('composed.cast.ambiguous',{})),item,locale) for item in _CAST_START.split(cast['p0'])]
        return None if None in items else translate('composed.cast',locale,p0='; '.join(items))
    for key,shapes,items in (('composed.violations.one',{},'p0'),('composed.violations.few',{'p0':_NUMBER},'p1'),
                             ('composed.violations.many',{'p0':_NUMBER},'p1')):
        params=_match(key,shapes,text)
        if params:
            listed=_elements(params[items],lambda item:_reason(item,locale),strict=True)
            return None if listed is None else translate(key,locale,**{**params,items:listed})
    for prefix,translated in _ROLE_ERRORS:
        if text.startswith(prefix):
            body=text[len(prefix):]
            body=_composed(body,locale) or _elements(body,lambda item:_reason(item,locale),strict=True)
            return None if body is None else translated+body
    unconfirmed=_match('d_c0b6c0b698bc',{},text)
    if unconfirmed:
        listed=_elements(unconfirmed['p0'],lambda item:_exact(item,locale) or _any_of(_EVALUATOR_ITEMS,item,locale),strict=False,span=5)
        return translate('d_c0b6c0b698bc',locale,p0=diagnostic(unconfirmed['p0'],locale) if listed is None else listed)
    failed=_match('composed.evaluator',{'p0':r'(\w+)'},text)
    if failed:return translate('composed.evaluator',locale,p0=failed['p0'],p1=_retried_body(failed['p1'],locale))
    if re.match(r'Сцена \d+ «',text):
        more=_match('composed.order.more',{'p1':_NUMBER},text)
        listed=_elements(more['p0'] if more else text,lambda item:_any_of(_ORDER_ITEMS,item,locale),strict=True)
        if listed is not None:return translate('composed.order.more',locale,p0=listed,p1=more['p1']) if more else listed
    return None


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
    composed=_composed(text,locale) if len(text)<=6000 else None
    if composed is not None:return composed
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
    for prefix,translated in (('Некоректні дані: ','Invalid data: '),*_ROLE_ERRORS):
        if text.startswith(prefix):
            return translated+diagnostic(text[len(prefix):],locale)
    return text
