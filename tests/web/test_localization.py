import json
from tests.onboarding.helpers import dismiss_wizard
from pathlib import Path
import subprocess
import pytest


def test_locale_selection_and_catalog():
    from storygen.web.localization import choose_locale, translate, catalogs
    assert choose_locale(None, 'en-US,en;q=0.8,uk;q=0.7') == 'en'
    assert choose_locale('uk', 'en-US') == 'uk'
    assert choose_locale('../../en', 'fr;q=1,en-GB;q=0.6') == 'en'
    assert choose_locale(None, 'en;q=0,uk;q=0') == 'uk'
    assert choose_locale(None, 'de,fr') == 'uk'
    assert translate('ui.save', 'en') == 'Save'
    assert translate('ui.save', 'uk') == 'Зберегти'
    assert set(catalogs()['uk']) == set(catalogs()['en'])


def test_live_locale_bindings():
    result=subprocess.run(['node',str(Path(__file__).parent/'js/localization.mjs')],capture_output=True,encoding='utf8',timeout=20)
    assert result.returncode == 0,result.stderr


def test_english_library_and_saved_override(tmp_path):
    from fastapi.testclient import TestClient
    from storygen.application.settings import AppSettings
    from storygen.web.app import create_app
    with TestClient(create_app(AppSettings(data_dir=tmp_path)),base_url='http://127.0.0.1:8765') as client:
        dismiss_wizard(client.app.state.repo)  # the empty library shows the library, not the first-run wizard
        page=client.get('/',headers={'accept-language':'en-US,en;q=0.9'}).text
        assert '<html lang="en"' in page
        assert 'Library' in page and 'data-ui-locale="en"' in page
        client.cookies.set('obscura_locale','uk')
        assert '<html lang="uk"' in client.get('/',headers={'accept-language':'en'}).text


def test_cover_description_follows_the_locale(tmp_path):
    from fastapi.testclient import TestClient
    from storygen.application.settings import AppSettings
    from storygen.web.app import create_app
    with TestClient(create_app(AppSettings(data_dir=tmp_path)),base_url='http://127.0.0.1:8765') as client:
        story=client.post('/api/stories',json={'title':'Книга'}).json()
        def cover(locale):
            page=client.get(f"/stories/{story['id']}/publication",headers={'accept-language':locale}).text
            return next(line for line in page.splitlines() if 'id="publication-cover"' in line)
        marked=''' data-i18n-attrs='{"alt": "publication.cover_alt"}' hidden>'''
        assert cover('en')=='<img id="publication-cover" class="publication-cover" alt="Edition cover"'+marked
        assert cover('uk')=='<img id="publication-cover" class="publication-cover" alt="Обкладинка видання"'+marked


def test_diagnostics_do_not_translate_author_parameters():
    from storygen.web.localization import diagnostic
    assert diagnostic('Матеріал не знайдено','en') == 'Material not found'
    assert diagnostic('Вкажіть публічний підпис','en') == 'Enter a public credit'
    assert diagnostic('Джерело <script>author</script>','en') == 'Джерело <script>author</script>'


def test_catalog_parameters_are_not_recursively_substituted():
    from storygen.web.localization import translate,catalogs
    import re
    for key,text in catalogs()['uk'].items():
        assert '__UNTRANSLATED__' not in catalogs()['en'][key]
        assert set(re.findall(r'{p\d+}',text)) == set(re.findall(r'{p\d+}',catalogs()['en'][key]))
    key=next(k for k,v in catalogs()['uk'].items() if v=='{p0}: {p1} · було: {p2}; тепер: {p3}')
    assert translate(key,'en',p0='{p1}',p1='<author>',p2='a',p3='b').startswith('{p1}: <author>')


def test_api_diagnostic_preserves_original(tmp_path):
    from fastapi.testclient import TestClient
    from storygen.application.settings import AppSettings
    from storygen.web.app import create_app
    with TestClient(create_app(AppSettings(data_dir=tmp_path)),base_url='http://127.0.0.1:8765') as client:
        response=client.get('/api/stories/missing',headers={'accept-language':'en-US'})
        assert response.status_code==404
        assert response.json()['detail']=='Material not found'
        assert response.json()['detail_original']=='Матеріал не знайдено'


@pytest.mark.req('MODEL-003')
def test_model_policy_block_texts_are_translated_with_role_and_parameters():
    from storygen.providers.policy import CONSENT_REQUIRED, REFUSAL_BLOCKED, ROLE_LABELS
    from storygen.web.localization import diagnostic, translate
    for role, label in ROLE_LABELS.items():
        consent = CONSENT_REQUIRED.format(model='vendor/m-1', rating='2/0/1', role=label)
        refusal = REFUSAL_BLOCKED.format(model='vendor/m-1', seen='1/0/0', rating='2/0/0', role=label)
        assert translate(f'policy.block.consent.{role}', 'uk', p0='vendor/m-1', p1='2/0/1') == consent
        assert translate(f'policy.block.refusal.{role}', 'uk', p0='vendor/m-1', p1='1/0/0', p2='2/0/0') == refusal
        assert diagnostic(consent, 'en') == translate(f'policy.block.consent.{role}', 'en', p0='vendor/m-1', p1='2/0/1')
        assert diagnostic('Некоректні дані: ' + refusal, 'en') == 'Invalid data: ' + translate(
            f'policy.block.refusal.{role}', 'en', p0='vendor/m-1', p1='1/0/0', p2='2/0/0')
    assert diagnostic(CONSENT_REQUIRED.format(model='x/y', rating='1/0/0', role=ROLE_LABELS['memory']), 'en') == (
        'Model “x/y” has no Uncensored mark, and this request is rated 1/0/0. Confirm in the “Archivist” role settings '
        'that you agree to calls of this model for adult content, or choose another model.')


def test_text_cover_refusals_are_translated():
    from storygen.web.localization import diagnostic
    assert diagnostic('Невідома палітра обкладинки','en')=='Unknown cover palette'
    assert diagnostic('Для обкладинки потрібна назва: задайте її в картці або у творі','en')==\
        'A cover needs a title: set it in the card or in the story'


def test_character_availability_warning_is_translated():
    # The characters page and run warnings go through diagnostic(); runs saved before the change keep the old text.
    from storygen.characters.projection import unmarked_warning,UNMARKED_SOURCE_WARNING
    from storygen.web.localization import diagnostic
    old='Часову доступність опису не перевірено; він може містити відомості з майбутніх сцен.'
    assert diagnostic(old,'en')=='The timing of this description has not been checked; it may contain details from future scenes.'
    assert diagnostic(unmarked_warning(['Дарина','Микола Іванович']),'uk')==unmarked_warning(['Дарина','Микола Іванович'])
    assert diagnostic(unmarked_warning(['Дарина','Микола Іванович']),'en')==\
        'Details about these characters are not marked: Дарина, Микола Іванович. The scene text may contain spoilers.'
    assert diagnostic(UNMARKED_SOURCE_WARNING,'en')=='Character descriptions are not marked. The scene text may contain spoilers.'


def test_long_unmarked_list_stays_translatable():
    # 100 cards with 60-character names: only ten names reach the text, under the 6000-character pattern limit.
    from storygen.characters.projection import unmarked_warning
    from storygen.web.localization import diagnostic
    names=[f'{i:02d}'+'я'*58 for i in range(100)]
    assert diagnostic(unmarked_warning(names),'en')==('Details about these characters are not marked: '+', '.join(names[:10])+
        ' (+90). The scene text may contain spoilers.')


def test_unmarked_warning_translation_keeps_names_and_stays_bounded():
    # A name that looks like a count stays a name; a 6000-character name is cut, so the warning still translates.
    from storygen.characters.projection import unmarked_warning
    from storygen.web.localization import diagnostic
    assert diagnostic(unmarked_warning(['Anna і ще 1']),'en')==\
        'Details about these characters are not marked: Anna і ще 1. The scene text may contain spoilers.'
    assert diagnostic(unmarked_warning(['A'*6000]),'en')==\
        'Details about these characters are not marked: '+'A'*100+'…. The scene text may contain spoilers.'
    # The page itself (load and preview, with a locale switch) is checked in tests/web/browser/characters-page.spec.mjs.


def test_failed_retry_run_errors_translate():
    # RUN-AUTO-RETRY: `Run.error` after a failed automatic retry; the text before the sentence is translated on its own.
    from storygen.web.localization import diagnostic
    from storygen.generation.worker import retry_failed_text
    assert diagnostic('Повтор після паузи теж не вдався.','en') == 'The retry after a pause failed too.'
    assert retry_failed_text('Матеріал не знайдено') == 'Матеріал не знайдено. Повтор після паузи теж не вдався.'
    assert diagnostic('Матеріал не знайдено. Повтор після паузи теж не вдався.','en') == 'Material not found. The retry after a pause failed too.'
    assert diagnostic('Матеріал не знайдено Повтор після паузи теж не вдався.','en') == 'Material not found The retry after a pause failed too.'
    http=retry_failed_text('HTTP 504: Перевищено час очікування відповіді провайдера. Автоматичного повтору немає.')
    assert http == 'HTTP 504: Перевищено час очікування відповіді провайдера. Повтор після паузи теж не вдався.'
    assert diagnostic(http,'en') == 'HTTP 504: Provider response timed out. The retry after a pause failed too.'
    assert diagnostic('HTTP 503: Джерело <b>x</b>. Повтор після паузи теж не вдався.','en') == 'HTTP 503: Джерело <b>x</b>. The retry after a pause failed too.'
    assert diagnostic('Повтор після паузи теж не вдався.','uk') == 'Повтор після паузи теж не вдався.'
    assert diagnostic('Матеріал не знайдено Повтор після паузи теж не вдався','en') == 'Матеріал не знайдено Повтор після паузи теж не вдався'  # no full stop: not the suffix
    stopped=retry_failed_text('Етап зупинено. Перевірте контекст, конфігурацію й збережені спроби; автоматичного повтору немає.')
    assert stopped == 'Етап зупинено. Перевірте контекст, конфігурацію й збережені спроби; повтор після паузи теж не вдався.'
    assert diagnostic(stopped,'en') == 'Stage stopped. Check context, configuration and saved attempts; the retry after a pause failed too.'
    assert diagnostic('Вичерпано вихідний ліміт (10 токенів): провайдер витратив 20 токенів на reasoning і не повернув тексту. '
                      'Це не переповнення вхідного контексту. Для сумісної моделі вимкніть або зменште reasoning у налаштуваннях; '
                      'повтор після паузи теж не вдався.','en') == (
        'Output limit exhausted (10 tokens): the provider spent 20 tokens on reasoning and returned no text. This is not input '
        'context overflow. For a compatible model, disable or reduce reasoning in settings; the retry after a pause failed too.')
    assert diagnostic('Контекст 9 перевищує ліміт вибраної моделі 8 токенів. Змініть налаштування; повтор після паузи теж не вдався.','en') == \
        'Context 9 exceeds the selected model limit of 8 tokens. Change the settings; the retry after a pause failed too.'
    assert diagnostic('Вихідний ліміт 9 перевищує ліміт вибраної моделі 8 токенів. Змініть налаштування; повтор після паузи теж не вдався.','en') == \
        'Output limit 9 exceeds the selected model limit of 8 tokens. Change the settings; the retry after a pause failed too.'
    # The memory, copyeditor and plotter errors of stages.py: a failed retry changes their tail; the head is translated on its own.
    assert retry_failed_text('Помилка пам’яті: Порушено схему пам’яті. Оригінальну відповідь збережено; автоматичного повтору немає.') == 'Помилка пам’яті: Порушено схему пам’яті. Оригінальну відповідь збережено; повтор після паузи теж не вдався.'
    assert diagnostic('Помилка пам’яті: Порушено схему пам’яті. Оригінальну відповідь збережено; повтор після паузи теж не вдався.','en') == 'Memory error: The memory schema is violated. The original response was kept; the retry after a pause failed too.'
    assert diagnostic('Помилка пам’яті: Порушено схему пам’яті. Оригінальну відповідь збережено; автоматичного повтору немає.','en') == 'Memory error: The memory schema is violated. The original response was kept; there is no automatic retry.'
    assert diagnostic('Помилка Стиліста: JSON містить повтор ключа. Оригінальну відповідь збережено; повтор після паузи теж не вдався.','en') == 'Copyeditor error: JSON contains a duplicate key. The original response was kept; the retry after a pause failed too.'
    assert diagnostic('Помилка Драматурга: Некоректний JSON: рядок 1, стовпець 2; потрібен один JSON-об’єкт без пояснень. Оригінальну відповідь збережено; повтор після паузи теж не вдався.','en') == \
        'Plotter error: Invalid JSON: line 1, column 2; one JSON object without commentary is required. The original response was kept; the retry after a pause failed too.'
    assert diagnostic('Помилка Драматурга: Некоректний JSON: рядок 1, стовпець 2; потрібен один JSON-об’єкт без пояснень. Оригінальну відповідь збережено; автоматичного повтору немає.','en') == \
        'Plotter error: Invalid JSON: line 1, column 2; one JSON object without commentary is required. The original response was kept; there is no automatic retry.'
