"""Synthetic UI fixture. Never opens production data, dotenv or real gateways."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
# The checkout's own sources first: in a worktree the virtualenv's editable install points at another checkout.
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'src'))

import uvicorn

from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate, SceneCreate
from storygen.web.app import create_app
from tests.link_helpers import marker_of


def forbidden_gateway(*args, **kwargs):
    from storygen.providers.streaming import GenerationEvent
    class Fake:
        def stream(self,context,cancel):
            if context.settings.provider.model=='synthetic-slow':  # any stage: holds the run until it is cancelled
                cancel.wait(15)
                yield GenerationEvent(type='cancelled')
                return
            if context.settings.provider.model in CHAIN_ANSWERS:
                yield GenerationEvent(type='delta',text=CHAIN_ANSWERS[context.settings.provider.model][context.stage])
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage=='publication_suggest' and context.settings.provider.model=='synthetic-card-writer':
                # R16-SUGGEST-S07: a card proposal for the long book (neutral text).
                import json
                yield GenerationEvent(type='delta',text=json.dumps({'title':None,'annotation':'Доглядачка маяка шукає брата.',
                    'genres':['short_story'],'keywords':['маяк']},ensure_ascii=False))
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage=='literary' and context.settings.provider.model=='synthetic-thinking':
                # LITERARY-EDITOR-S08: reasoning took the whole answer limit and left no text.
                yield GenerationEvent(type='terminal',finish_reason='length',usage={'completion_tokens':8000,'completion_tokens_details':{'reasoning_tokens':8000}})
                return
            if context.stage=='literary' and context.settings.provider.model=='synthetic-literary':
                # LITERARY-EDITOR: the same two notes on every review of the second scene (neutral text).
                import json
                if context.fragments['literary_target']=='book':  # the whole book at once, or its overview
                    yield GenerationEvent(type='delta',text=json.dumps({'notes':[{'title':'Човен зник','quotes':[{'scene':1,'text':'Човен стояв біля пірса'}],
                        'comment':'Далі про нього не згадано.'}]},ensure_ascii=False))
                    yield GenerationEvent(type='terminal',finish_reason='stop')
                    return
                yield GenerationEvent(type='delta',text=json.dumps({'notes':[
                    {'title':'Повтор образу','quotes':[{'scene':2,'text':'Світло лягло на воду'},{'scene':1,'text':'Світло лягло на воду'}],'comment':'Той самий образ у двох сценах.'},
                    {'title':'Зайве пояснення','quotes':[{'scene':2,'text':'бо було темно'}],'comment':'Читач це вже знає.'}]},ensure_ascii=False))
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage=='edit' and context.settings.provider.model=='synthetic-no-changes':
                yield GenerationEvent(type='delta',text='{"edits":[]}')
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage=='edit' and context.settings.provider.model=='synthetic-two-edits':
                # The same answer on every pass: the first changes one word in each sentence, the second finds nothing.
                yield GenerationEvent(type='delta',text='Лєра помітила **зорі**.\n\nВечір був _теплим_.')
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage=='edit' and context.settings.provider.model=='synthetic-prose-editor':
                # The same answer on every pass: the first pass edits the text, the second finds nothing to change.
                yield GenerationEvent(type='delta',text=EDITED_BEHIND_CARRY)
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage=='draft' and context.settings.provider.model=='synthetic-writer':
                # A long draft: the page is taller than the window, so where the workspace scrolls is visible.
                yield GenerationEvent(type='delta',text='\n\n'.join(f'Абзац {n}: Лєра йшла парком і рахувала ліхтарі, поки вечір густішав над озером.' for n in range(1,61)))
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage.startswith('audit_') and context.settings.provider.model=='synthetic-auditor':
                # VALID-LINKS: the auditor sees two discrepancies with quotes (neutral text).
                import json
                yield GenerationEvent(type='delta',text=json.dumps({'confidence':35,'summary':'Завдання може розходитися з планом',
                    'discrepancies':[{'text':'Місце дії не збігається з планом','quote':'Світло на воді'},
                                     {'text':'Немає кроку про човен','quote':'Маяк'}]},ensure_ascii=False))
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage.startswith('audit_') and context.settings.provider.model=='synthetic-book-auditor':
                # R-44 book validation: only a brief that names «Світло на воді» disagrees; everything else is valid.
                import json
                wrong=context.stage=='audit_brief' and 'Світло на воді' in context.user_text
                yield GenerationEvent(type='delta',text=json.dumps({'confidence':40,'summary':'Завдання може розходитися з планом',
                    'discrepancies':[{'text':'Місце дії не збігається з планом','quote':'Світло на воді'}]} if wrong else
                    {'confidence':95,'summary':'Узгоджено','discrepancies':[]},ensure_ascii=False))
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage=='brief' and context.settings.provider.model=='synthetic-fix-planner':
                # CONSISTENCY-FIX: the Plotter fixes one beat, adds a constraint and proposes nothing (neutral text).
                import json
                yield GenerationEvent(type='delta',text=json.dumps({'objective':'Лєра дивиться на зорі','beats':['Лєра в парку','Лєра бачить сузір’я'],
                    'constraints':['Без дощу'],'proposed_changes':[]},ensure_ascii=False))
                yield GenerationEvent(type='terminal',finish_reason='stop')
                return
            if context.stage!='rewrite' or context.settings.provider.model!='synthetic-rewrite':raise AssertionError('Only synthetic rewrite is allowed')
            # EDIT-SENTENCE-GROUPS-S06: a rewrite that joins the two paragraphs of the draft into one.
            joined='Злий абзаци.' in context.user_text
            yield GenerationEvent(type='delta',text='Лєра побачила. Вечір був _спокійним_.' if joined else 'Лєра побачила **сузір’я**.\n\nВечір був _спокійним_.')
            yield GenerationEvent(type='terminal',finish_reason='stop')
    return Fake()


EDITED_BEHIND_CARRY='Олена тихо увійшла до нової бібліотеки.'
CORE_PROSE1='Анна в халаті.\nУ кишені ключ.\nХто стукав у двері?'
CORE_PROSE2='Анна вдягла пальто.\nСтукав сусід.'


def core_review_fixture(repo,story):
    """Two scenes; scene 2 memory comes from a captured v5 answer: clothing changed, carried unknown, thread closed."""
    import threading
    from storygen.domain import SceneCreate
    from storygen.generation.context import build_context
    from storygen.generation.stages import execute_stage
    from storygen.memory.journal import MemoryJournal,_add_event
    from storygen.providers.models import ProviderSettings,RoleSettings
    from storygen.providers.streaming import GenerationEvent
    from tests.memory.wire_helpers import core_unchanged,v4_response,v4_to_v5
    from tests.storage.test_memory_core_selectors import cards
    repo.publish_story_material(story.id,'characters_version_id',cards(repo,story.id,'A'),repo.get_story(story.id).revision)
    s1,s2=(repo.create_scene(story.id,SceneCreate(title=title,beats='Анна.',character_ids=['A'])) for title in ('Ранок','Гість'))
    p1=repo.save_version(story.id,s1.id,'manual',CORE_PROSE1,[])
    repo.set_head(s1.id,'prose',p1.id,repo.get_scene(s1.id).revision)
    thread=_add_event('open_threads','Хто стукав?',p1.id,'Хто стукав у двері?',0)
    journal=MemoryJournal(schema_version=3,source_prose_ids=[p1.id],events=[
        _add_event('character_states','Халат',p1.id,'Анна в халаті.',0,['A'],slot='clothing'),
        _add_event('character_states','Ключ',p1.id,'У кишені ключ.',0,['A'],slot='carried'),thread])
    memory=repo.save_version(story.id,s1.id,'memory',journal.model_dump_json(),[p1.id])
    repo.set_head(s1.id,'memory',memory.id,repo.get_scene(s1.id).revision)
    from tests.link_helpers import approve_links
    approve_links(repo,story.id)  # VALID-LINKS: hand-made memory stands for confirmed
    p2=repo.save_version(story.id,s2.id,'manual',CORE_PROSE2,[])
    repo.set_head(s2.id,'prose',p2.id,repo.get_scene(s2.id).revision)
    core=core_unchanged('A')
    core['A']['clothing']={'status':'changed','text':'Пальто','evidence_ids':['f000001'],'reason':''}
    core['A']['carried']={'status':'unknown','text':'','evidence_ids':[],'reason':'Ключ більше не згадано'}
    raw=v4_to_v5(v4_response(core,{thread.claim_id:{'status':'closed','resolution':'Стукав сусід','evidence_ids':['f000002']}}))
    class Gateway:
        def stream(self,*_):
            yield GenerationEvent(type='delta',text=raw)
            yield GenerationEvent(type='terminal',finish_reason='stop')
    role=RoleSettings(provider=ProviderSettings(model='synthetic'),memory_mode='evidence_delta',context_tokens=32768)
    attempt=execute_stage(repo,s2.id,'memory',build_context(repo,s2.id,'memory',role),Gateway(),threading.Event(),lambda _:None)
    assert attempt.state=='completed',attempt.error
    return {'story_id':story.id,'scene_id':s2.id,'first_scene_id':s1.id}


# DRAFT-CHAIN: what the models of the chain answer at each step (neutral text about a park walk).
CHAIN_FINAL='Лєра йшла алеєю.\n\nЛіхтарі ледь блимали. Вона не поспішала додому.'
CHAIN_ANSWERS={
    'chain-writer':{'draft':'Лєра йшла алеєю.\n\nЛіхтарі горіли. Вона не поспішала до дому.','rewrite':CHAIN_FINAL},
    'chain-editor':{'edit':'Лєра йшла алеєю.\n\nЛіхтарі горіли. Вона не поспішала додому.'},
    'chain-literary':{'literary':'{"notes":[{"title":"Пласко","quotes":[{"scene":1,"text":"Ліхтарі горіли"}],"comment":"Оживіть образ."},'
                                 '{"title":"Чуже місце","quotes":[{"scene":1,"text":"Цього в сцені немає"}],"comment":"Перевірте."}]}'},
    'chain-silent':{'literary':'{"notes":[]}'},
    'chain-unusable':{'literary':'{"notes":['},
}


# ONBOARDING-WIZARD: the fake OpenRouter. «sk-or-v1-good» is a paid key, «sk-or-v1-free» a free-tier one, anything else
# is refused (401); the catalog lists every model of the built-in bundles with a small tariff.
def fake_openrouter():
    import httpx
    from storygen.onboarding.bundles import load_bundles
    models = sorted({c.model for b in load_bundles().bundles for cs in b.roles.values() for c in cs})

    def handle(request):
        key = request.headers.get('Authorization', '').removeprefix('Bearer ')
        if request.url.path.endswith('/key'):
            if key not in ('sk-or-v1-good', 'sk-or-v1-free'):
                return httpx.Response(401, json={'error': {'message': 'No auth credentials found'}})
            return httpx.Response(200, json={'data': {'label': 'test', 'is_free_tier': key == 'sk-or-v1-free',
                                                      'limit_remaining': None}})
        return httpx.Response(200, json={'data': [{'id': m, 'name': m, 'context_length': 131072,
            'top_provider': {'max_completion_tokens': 32768},
            'pricing': {'prompt': '0.0000001', 'completion': '0.0000004'}} for m in models]})
    return httpx.Client(transport=httpx.MockTransport(handle))


def main():
    import os
    configured = os.environ.get('OBSCURA_BROWSER_TEST_ROOT')
    test_root = Path(configured) if configured else Path(r'C:\tmp\browser') if os.name == 'nt' else None
    if test_root is not None:
        test_root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='obscura-browser-', dir=test_root) as directory:
        root = Path(directory)
        profile = root/'home'
        profile.mkdir()
        for key in ('HOME', 'USERPROFILE'):
            os.environ[key] = str(profile)
        # STORE-MCP-001 / ONBOARDING-WIZARD-S15: «Connect to Claude» finds Claude Desktop through these folders; specs never
        # touch this machine's Claude settings (a spec creates claude_desktop_config.json here when it needs one).
        for key, name in (('LOCALAPPDATA', 'local'), ('APPDATA', 'roaming')):
            os.environ[key] = str(profile/'AppData'/name)
            (profile/'AppData'/name).mkdir(parents=True)
        os.environ['CODEX_HOME'] = str(root/'codex')
        port = int(sys.argv[1]) if len(sys.argv)>1 else 8976
        app = create_app(AppSettings(data_dir=root/'data', env_file=root/'absent.env', port=port),
                         gateway_factory=forbidden_gateway, evaluator_factory=forbidden_gateway)
        repo = app.state.repo
        # ONBOARDING-WIZARD: specs that open an empty library expect the library; welcome.spec.mjs reopens the wizard.
        from tests.onboarding.helpers import dismiss_wizard
        dismiss_wizard(repo)
        # SECURITY-002: specs never touch the real OS credential store or the keys of this machine.
        import os
        from storygen.providers import secrets
        for name in ('OPENROUTER_API_KEY','VENICE_API_KEY'):os.environ.pop(name,None)

        class MemorySecretStore:
            def __init__(self):self.items={}
            def get(self,name):return self.items.get(name)
            def set(self,name,value):self.items[name]=value
            def delete(self,name):self.items.pop(name,None)
        secrets.set_backend(MemorySecretStore())

        # ONBOARDING-WIZARD-S15: «Open in Claude» never starts Claude Desktop or kills its processes; the links are recorded.
        from storygen import claude_connect
        from storygen.onboarding import claude_open
        claude_state = {'registered': True, 'opened': []}
        claude_open.claude_registered = lambda *args, **kwargs: claude_state['registered']
        claude_open.open_link = claude_state['opened'].append
        claude_connect.restart_desktop = lambda *args, **kwargs: True

        @app.post('/test-claude-open')
        def claude_open_fixture(body: dict):
            # {"registered": false} — a machine without Claude Desktop; the answer lists the links opened since the last call.
            if 'registered' in body:
                claude_state['registered'] = bool(body['registered'])
            opened, claude_state['opened'][:] = list(claude_state['opened']), []
            return {'opened': opened}

        @app.post('/test-claude-desktop')
        def claude_desktop_fixture(body: dict):
            # A Claude Desktop installed from the installer: an empty settings file in the spec's own AppData;
            # {"present": false} — no settings file (Claude Desktop never started).
            path = Path(os.environ['APPDATA'])/'Claude'/'claude_desktop_config.json'
            if body.get('present') is False:
                path.unlink(missing_ok=True)
                return {'path': None}
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"mcpServers": {}}', encoding='utf-8')
            (Path(os.environ['LOCALAPPDATA'])/'AnthropicClaude').mkdir(exist_ok=True)
            return {'path': str(path)}

        @app.post('/test-secret-store')
        def reset_secret_store(body: dict):
            # Empties the in-memory store; {"available": false} simulates a machine without one,
            # {"env": {"NAME": "value"}} sets or (null) clears environment variables of the server.
            secrets.set_backend(MemorySecretStore() if body.get('available',True) else None)
            for name,value in (body.get('env') or {}).items():
                if value is None:os.environ.pop(name,None)
                else:os.environ[name]=value
            return {'available': secrets.store_available()}
        def rated_story(title):
            # Generation is blocked for an unrated story; browser fixtures start rated like conftest stories.
            from storygen.domain import ContentRating
            story = repo.create_story(StoryCreate(title=title))
            return repo.update_story_rating(story.id, ContentRating(sexual=0, violence=0, themes=0), story.revision)
        def make_fixture():
            story = rated_story('Нічний каталог')
            scene = repo.create_scene(story.id, SceneCreate(title='Зорі над парком', beats='Сцена 1: Зорі над парком\nДії: Лєра дивиться на зорі.'))
            draft = repo.save_version(story.id, scene.id, 'draft', 'Лєра побачила **зорі**.\n\nВечір був _тихим_.', [], content_format='markdown')
            scene = repo.set_head(scene.id, 'draft', draft.id, scene.revision)
            prose = repo.save_version(story.id, scene.id, 'manual', 'Літеральні *зірочки* та &amp;.', [])
            repo.set_head(scene.id, 'prose', prose.id, scene.revision)
            from storygen.authoring.blueprints import save_role_settings
            from storygen.providers.models import RoleSettings,ProviderSettings
            save_role_settings(repo,story.id,'writer',RoleSettings(provider=ProviderSettings(model='synthetic-rewrite')),repo.get_story(story.id).revision)
            return {'story_id': story.id, 'scene_id': scene.id}

        initial = make_fixture()

        @app.get('/test-fixture')
        def fixture():
            return initial

        @app.post('/test-fixture')
        def new_fixture():
            return make_fixture()

        @app.post('/test-series-prequel')
        def series_prequel_fixture():
            # SERIES-S11: a series with a finished book 1 and a fresh prequel 2 (every record future); a second series with
            # book 1, a finished prequel 2 (records past, Anna's clothing changed) and book 3 after it (neutral text).
            import uuid
            from storygen.storage import series as store
            from tests.series.helpers import book, finished_book, into_series
            from tests.series.test_series_prequel_merge import enter, write_prequel
            tag = uuid.uuid4().hex[:6]
            item = store.create_series(repo, f'Сага приквела {tag}')
            first, _, cloth = finished_book(repo)
            into_series(repo, first, item.id, 1)
            prequel, _ = book(repo, 'Приквел', cast=['A'])
            prequel = enter(repo, prequel, item, 2, ('Рік -10', 1))
            other = store.create_series(repo, f'Сага джерел {tag}')
            book1, _, cloth = finished_book(repo, 'Перша книга')
            into_series(repo, book1, other.id, 1)
            write_prequel(repo, other, 2, ('Рік -10', 1), cloth)
            third, _ = book(repo, 'Третя книга', cast=['A'])
            enter(repo, third, other, 3, ('Рік 2', 1))
            return {'series_id': item.id, 'prequel_id': prequel.id, 'sources_series_id': other.id, 'third_id': third.id}

        @app.post('/test-series-choice')
        def series_choice_fixture():
            # SERIES-S15: two finished books of their own and book 3 with an automatic snapshot of book 2 (neutral texts).
            import uuid
            from storygen.storage import series as store
            from tests.series.helpers import book
            from tests.series.test_series_source_choice import lone_book, put
            item = store.create_series(repo, f'Сага вибору {uuid.uuid4().hex[:6]}')
            first = put(repo, lone_book(repo, 'Перша', hero='A', clothes='Халат', fact='Йде дощ'), item, 1)
            second = put(repo, lone_book(repo, 'Друга', hero='B', clothes='Плащ', fact='Маяк згас'), item, 2, sources=[])
            third = put(repo, book(repo, 'Третя', written=False)[0], item, 3)
            return {'series_id': item.id, 'first_id': first.id, 'second_id': second.id, 'third_id': third.id}

        @app.post('/test-series-calendar')
        def series_calendar_fixture():
            # SERIES-S18: book 2 on the axis whose snapshot was taken before the calendar (neutral texts).
            import uuid
            from storygen.storage import series as store
            from tests.series.helpers import book
            from tests.series.test_series_calendar import put, without, written
            item = store.create_series(repo, f'Сага часу {uuid.uuid4().hex[:6]}')
            put(repo, written(repo, 'Перша', ('день 1', 'день 5')), item, 1)
            second = without(repo, put(repo, book(repo, 'Друга', written=False)[0], item, 2, 'Рік 1'), 'times', 'calendar')
            return {'series_id': item.id, 'second_id': second.id}

        @app.post('/test-series-card-layers')
        def series_card_layers_fixture():
            # SERIES-S19, S21: book 2 whose hero was copied before the layers (neutral texts).
            import uuid
            from storygen.domain import SceneCreate, StoryCreate
            from storygen.storage import series as store
            from tests.series.test_series_calendar import put, written
            from tests.series.test_series_card_layers import entry, give, old_copy
            item = store.create_series(repo, f'Сага карток {uuid.uuid4().hex[:6]}')
            first = put(repo, written(repo, 'Перша', ('день 1', 'день 5')), item, 1)
            give(repo, first, entry('e1', 'Вік: 30\nСтосунки: чужинець\nІнше ім\'я: Незнайомець'))
            second = repo.create_story(StoryCreate(title='Друга'))
            repo.create_scene(second.id, SceneCreate(title='Сцена 1', beats='План.', character_ids=['A']))
            second = put(repo, second, item, 2)
            old_copy(repo, second)
            return {'second_id': second.id}

        @app.post('/test-series-cards-outside')
        def series_cards_outside_fixture():
            # CHARACTER-TIME-S05: book 2 has the hero «Герой A» in its scene; «Марко» and «Ніна» of book 1 are outside its plan.
            import uuid
            from storygen.domain import SceneCreate, StoryCreate
            from storygen.storage import series as store
            from tests.series.helpers import card, publish_cards
            from tests.series.test_series_calendar import put, written
            from tests.series.test_series_card_layers import entry
            item = store.create_series(repo, f'Сага плану {uuid.uuid4().hex[:6]}')
            first = put(repo, written(repo, 'Перша', ('день 1', 'день 5')), item, 1)
            publish_cards(repo, first, [
                card('A', 'Герой A', [entry('e1', 'Вік: 30\nХарактер: спокійний,\nале впертий\n\nЖиве біля моря.')]),
                card('M', 'Марко', [entry('e2', 'Вік: 40')]), card('N', 'Ніна', [entry('e3', 'Вік: 50')])])
            second = repo.create_story(StoryCreate(title='Друга'))
            repo.create_scene(second.id, SceneCreate(title='Сцена 1', beats='План.', character_ids=['A']))
            second = put(repo, second, item, 2)
            return {'second_id': second.id}

        @app.post('/test-series-places')
        def series_places_fixture():
            # SERIES-S13: book 2 with a fresh snapshot taken before book 1 got its places; both have «Дім» (neutral text).
            import uuid
            from storygen.storage import series as store
            from tests.series.helpers import book, finished_book, into_series
            from tests.series.test_series_locations import add
            item = store.create_series(repo, f'Сага місць {uuid.uuid4().hex[:6]}')
            first, _, _ = finished_book(repo)
            first = into_series(repo, first, item.id, 1)
            second, _ = book(repo, 'Книга 2', cast=['A'])
            second = into_series(repo, second, item.id, 2)
            add(repo, first, 'Дім', ('walls', 'білі'), ('furniture', 'стіл'))
            add(repo, first, 'Дім / Кухня', ('furniture', 'піч'))
            add(repo, second, 'Дім', ('walls', 'чорні'))
            return {'series_id': item.id, 'first_id': first.id, 'second_id': second.id}

        @app.post('/test-series-bible-prequel')
        def series_bible_prequel_fixture():
            # SERIES-BIBLE: a series with a finished world bible, a finished book 1 and a prequel 2 (neutral texts).
            import uuid
            from storygen.series_models import SeriesStart
            from storygen.storage import series as store
            from tests.series.helpers import book
            from tests.series.test_series_bible_snapshot import write_bible, write_book_one
            item = store.create_series(repo, f'Сага біблії {uuid.uuid4().hex[:6]}')
            write_bible(repo, item)
            write_book_one(repo, item)
            prequel, _ = book(repo, 'Приквел', written=False, cast=['A'])
            prequel = store.set_story_series(repo, prequel.id, item.id, 2, SeriesStart(offset='Рік -10', anchor=1),
                                             prequel.revision)
            return {'series_id': item.id, 'prequel_id': prequel.id}

        @app.post('/test-brief-proposal')
        def brief_proposal():
            import json,threading
            from storygen.generation.context import build_context
            from storygen.generation.stages import execute_stage
            from storygen.providers.models import RoleSettings,ProviderSettings
            from storygen.providers.streaming import GenerationEvent
            fixture=make_fixture();scene=repo.get_scene(fixture['scene_id'])
            plan=repo.save_version(scene.story_id,scene.id,'scene_plan','Прогулянка парком.',[])
            scene=repo.set_head(scene.id,'plan',plan.id,scene.revision)
            old=repo.save_version(scene.story_id,scene.id,'brief',json.dumps(dict(objective='Старе завдання',beats=['Парк'],constraints=[],proposed_changes=[])),[plan.id])
            repo.set_head(scene.id,'brief',old.id,scene.revision);repo.invalidate_dependents([plan.id])
            class Proposal:
                def stream(self,*_):
                    yield GenerationEvent(type='delta',text=json.dumps(dict(objective='Нове завдання для перегляду',beats=['Парк'],constraints=[],proposed_changes=['Уточнити емоційний акцент.'])))
                    yield GenerationEvent(type='terminal',finish_reason='stop')
            role=RoleSettings(provider=ProviderSettings(model='synthetic'))
            attempt=execute_stage(repo,scene.id,'brief',build_context(repo,scene.id,'brief',role),Proposal(),threading.Event(),lambda _:None)
            return dict(**fixture,proposal_id=attempt.result_version_id,old_brief_id=old.id)

        @app.post('/test-edit-split')
        def edit_split_fixture():
            """EDIT-SENTENCE-GROUPS-S04: an editor proposal with two separate edits in one sentence (name + wording)."""
            import threading
            from storygen.authoring.blueprints import save_role_settings
            from storygen.generation.context import build_context
            from storygen.generation.stages import execute_stage
            from storygen.providers.models import RoleSettings,ProviderSettings
            from storygen.providers.streaming import GenerationEvent
            story=rated_story('Станція')
            scene=repo.create_scene(story.id,SceneCreate(title='Жилет',beats='Борис знімає жилет.'))
            draft=repo.save_version(story.id,scene.id,'draft','Boris скинув важкий робочий жилет на стілець та розстібнув комір комбінезона, що з тихим шелестом відійшов від шкіри.',[],content_format='markdown')
            repo.set_head(scene.id,'draft',draft.id,scene.revision)
            role=RoleSettings(provider=ProviderSettings(model='synthetic-editor'),edit_mode='diff')
            save_role_settings(repo,story.id,'editor',role,repo.get_story(story.id).revision)
            class Editor:
                def stream(self,*_):
                    yield GenerationEvent(type='delta',text='Борис скинув важкий робочий жилет на стілець і розстебнув комір комбінезона; тканина з тихим шелестом відійшла від шкіри.')
                    yield GenerationEvent(type='terminal',finish_reason='stop')
            execute_stage(repo,scene.id,'edit',build_context(repo,scene.id,'edit',role),Editor(),threading.Event(),lambda _:None)
            return {'story_id':story.id,'scene_id':scene.id}

        @app.post('/test-brief-link')
        def brief_link_fixture():
            import json
            story=rated_story('Знайомства в парку')
            cards=[dict(schema_version=2,id=cid,name=name,entries=[dict(id='e'+cid,text=text,availability='timeless',origin='author')])
                for cid,name,text in [('lera','Лєра','Протагоністка'),('marko','Марко','Сусід'),('nina','Ніна','Бариста')]]
            ref=repo.save_version(story.id,None,'character_cards',json.dumps(cards,ensure_ascii=False),[])
            repo.publish_story_material(story.id,'characters_version_id',ref.id,repo.get_story(story.id).revision)
            ids=[]
            for title,cast in [('Ранок у парку',['lera','marko','nina']),('Кав’ярня',['lera','nina'])]:
                scene=repo.create_scene(story.id,SceneCreate(title=title,character_ids=cast))
                brief=repo.save_version(story.id,scene.id,'brief',json.dumps(dict(objective=f'{title}: нейтральне завдання',beats=['Прогулянка'],constraints=[],proposed_changes=[]),ensure_ascii=False),[])
                scene=repo.set_head(scene.id,'brief',brief.id,scene.revision)
                prose=repo.save_version(story.id,scene.id,'manual','Тиха сцена.',[])
                repo.set_head(scene.id,'prose',prose.id,scene.revision);ids.append(scene.id)
            return {'story_id':story.id,'scene_ids':ids}

        @app.post('/test-ghost-mode')
        def ghost_mode_fixture(format: str = 'markdown'):
            import json
            story=rated_story('Маяк на березі')
            scene=repo.create_scene(story.id,SceneCreate(title='Вечір біля маяка'))
            brief=repo.save_version(story.id,scene.id,'brief',json.dumps(dict(objective='Нейтральне завдання',beats=['Вечір'],constraints=[],proposed_changes=[]),ensure_ascii=False),[])
            scene=repo.set_head(scene.id,'brief',brief.id,scene.revision)
            text=('Над морем повільно сідало сонце, і **маяк** уже світив першим променем, хоча небо ще було світле. '
                  'Хвилі билися об каміння, а вітер приносив запах солі й водоростей.\n\n'
                  '— Ще рано, — сказала доглядачка.\n\n— Ні, саме час.\n\n***\n\n'
                  'Вона піднялася сходами нагору, рахуючи сходинки, як робила щовечора, і зупинилася біля вікна, '
                  'звідки було видно всю затоку й далекі вогні рибальського селища.')
            if format=='plain':text=text.replace('**маяк**','маяк')
            draft=repo.save_version(story.id,scene.id,'draft',text,[brief.id],source_run_id='synthetic',content_format=format)
            repo.set_head(scene.id,'draft',draft.id,scene.revision)
            return {'story_id':story.id,'scene_id':scene.id,'draft_id':draft.id}

        @app.post('/test-draft-writer')
        def draft_writer_fixture():
            import json
            from storygen.authoring.blueprints import save_role_settings
            from storygen.providers.models import RoleSettings,ProviderSettings
            story=rated_story('Вечірній парк')
            scene=repo.create_scene(story.id,SceneCreate(title='Ліхтарі',beats='Лєра йде парком.'))
            brief=repo.save_version(story.id,scene.id,'brief',json.dumps(dict(objective='Прогулянка',beats=[f'Крок {n}: Лєра проходить ще одну алею парку й зупиняється біля ліхтаря.' for n in range(1,26)],constraints=[],proposed_changes=[]),ensure_ascii=False),[])
            repo.set_head(scene.id,'brief',brief.id,scene.revision)
            save_role_settings(repo,story.id,'writer',RoleSettings(provider=ProviderSettings(model='synthetic-writer'),context_tokens=32768),repo.get_story(story.id).revision)
            return {'story_id':story.id,'scene_id':scene.id}

        @app.post('/test-scene-outline')
        def scene_outline_fixture():
            """SCENE-OUTLINE: a scene whose draft head is an outline (neutral text about a park walk)."""
            import json
            story=rated_story('Вечірній парк')
            scene=repo.create_scene(story.id,SceneCreate(title='Ліхтарі',beats='Лєра йде парком.'))
            brief=repo.save_version(story.id,scene.id,'brief',json.dumps(dict(objective='Прогулянка',beats=['Лєра йде алеєю.'],constraints=[],proposed_changes=[]),ensure_ascii=False),[])
            repo.set_head(scene.id,'brief',brief.id,repo.get_scene(scene.id).revision)
            outline=repo.save_version(story.id,scene.id,'draft','Лєра виходить у парк.\n\nОписати ліхтарі вздовж алеї.\n\nЛєра зупиняється біля ставка.',[brief.id],source_run_id='synthetic',draft_form='outline')
            repo.set_head(scene.id,'draft',outline.id,repo.get_scene(scene.id).revision)
            return {'story_id':story.id,'scene_id':scene.id,'draft_id':outline.id}

        @app.post('/test-author-mode')
        def author_mode_fixture(mode: str = 'author', roles: bool = False):
            """R-49: a scene with a brief and a draft, in the given writing mode. Neutral text about a park walk.
            WRITING-MODE-S11: `roles` sets every core role to a synthetic model, else the story has none."""
            import json
            story=rated_story('Вечірній парк')
            scene=repo.create_scene(story.id,SceneCreate(title='Ліхтарі',beats='Лєра йде парком.'))
            brief=repo.save_version(story.id,scene.id,'brief',json.dumps(dict(objective='Прогулянка',beats=['Лєра йде алеєю.'],constraints=[],proposed_changes=[]),ensure_ascii=False),[])
            repo.set_head(scene.id,'brief',brief.id,repo.get_scene(scene.id).revision)
            draft=repo.save_version(story.id,scene.id,'draft','Лєра йшла алеєю повз ліхтарі.',[brief.id])
            repo.set_head(scene.id,'draft',draft.id,repo.get_scene(scene.id).revision)
            if mode!='chat':repo.update_writing_mode(story.id,mode,repo.get_story(story.id).revision)
            if roles:
                from storygen.authoring.blueprints import save_role_settings
                from storygen.providers.models import RoleSettings,ProviderSettings
                for role in ('planner','writer','editor','memory'):
                    save_role_settings(repo,story.id,role,RoleSettings(provider=ProviderSettings(model=f'synthetic-{role}')),repo.get_story(story.id).revision)
            return {'story_id':story.id,'scene_id':scene.id}

        @app.post('/test-editor-no-changes')
        def editor_no_changes():
            from storygen.authoring.blueprints import save_role_settings
            from storygen.providers.models import RoleSettings,ProviderSettings
            fixture=make_fixture()
            save_role_settings(repo,fixture['story_id'],'editor',RoleSettings(provider=ProviderSettings(model='synthetic-no-changes'),edit_mode='patches'),repo.get_story(fixture['story_id']).revision)
            return fixture

        @app.post('/test-editor-edits')
        def editor_edits():
            from storygen.authoring.blueprints import save_role_settings
            from storygen.providers.models import RoleSettings,ProviderSettings
            fixture=make_fixture()
            save_role_settings(repo,fixture['story_id'],'editor',RoleSettings(provider=ProviderSettings(model='synthetic-two-edits'),edit_mode='diff',edit_pass_limit=5),repo.get_story(fixture['story_id']).revision)
            return fixture

        @app.post('/test-editor-carry')
        def editor_carry_fixture(old_draft: bool = False):
            """Five scenes «Сцена 0»…«Сцена 4»; the memory carry stopped at «Сцена 1» and the author approved the briefs and
            prose behind it, so the prose editor of the last two scenes needs the consent to the old memory.
            `old_draft`: the draft of «Сцена 3» was written before drafts recorded their sources, so earlier prose never
            makes it stale (every draft of the story this feature was made for is like that)."""
            from storygen.authoring.blueprints import save_role_settings
            from storygen.providers.models import RoleSettings,ProviderSettings
            from storygen.storage.link_decisions import decide_link
            from storygen.storage.links import scene_links
            from tests.memory.test_memory_carry import failed_book, run_carries
            story=rated_story('Книжка на столі')
            with app.state.coordinator.condition:  # the live worker must not take the carry runs this fixture executes
                _,_,scenes=failed_book(None,5,repo=repo,story=story)
                run_carries(repo,story.id)
            if old_draft:
                ref=repo.save_version(story.id,scenes[3].id,'draft','Олена прийшла у нову бібліотеку.',[])
                repo.set_head(scenes[3].id,'draft',ref.id,repo.get_scene(scenes[3].id).revision)
            for scene in scenes[1:4]:
                for link in ('brief','prose'):
                    decide_link(repo,scene.id,link,'approve',scene_links(repo.context_view(story.id),scene.id)[link].fingerprint,marker_of(repo,scene.id,link))
            save_role_settings(repo,story.id,'editor',RoleSettings(provider=ProviderSettings(model='synthetic-prose-editor'),
                edit_mode='prose',edit_pass_limit=2),repo.get_story(story.id).revision)
            return {'story_id':story.id,'scene_ids':[scene.id for scene in scenes]}

        @app.post('/test-rebuild-range')
        def rebuild_range_fixture():
            """VALID-MEMORY-S10: the memory carry stopped at «Сцена 1» of three written scenes; then come «Лише план» (no
            prose) and «Далека» (prose). The memory model holds its run until it is cancelled."""
            from storygen.authoring.blueprints import save_role_settings
            from storygen.generation.dependencies import save_manual_prose
            from storygen.providers.models import RoleSettings,ProviderSettings
            from tests.memory.test_memory_carry import failed_book, run_carries
            story=rated_story('Книжка на столі')
            with app.state.coordinator.condition:  # the live worker must not take the carry runs this fixture executes
                _,_,scenes=failed_book(None,3,repo=repo,story=story)
                run_carries(repo,story.id)
            repo.create_scene(story.id,SceneCreate(title='Лише план',beats='Студія'))
            later=repo.create_scene(story.id,SceneCreate(title='Далека',beats='Студія'))
            save_manual_prose(repo,later.id,'Олена повернулася.',later.revision)
            save_role_settings(repo,story.id,'memory',RoleSettings(provider=ProviderSettings(model='synthetic-slow'),
                context_tokens=32768),repo.get_story(story.id).revision)
            return {'story_id':story.id,'scene_ids':[scene.id for scene in scenes]}

        @app.post('/test-timeline-summaries')
        def timeline_summaries_fixture():
            # MEMORY-SUMMARY-S07: 22 scenes, memory up to scene 21, a published summary of scenes 1-10.
            from tests.memory.summary_helpers import seed_long_story
            from storygen.memory.summary_blocks import summary_blocks
            from storygen.storage.timeline_summaries import publish_summary, save_summary_version
            story = seed_long_story(repo, 22, 21, title='Довга дорога')
            from tests.link_helpers import approve_links
            approve_links(repo, story.id)  # VALID-LINKS: hand-made memory stands for confirmed
            scenes = repo.list_scenes(story.id)
            block = summary_blocks(story, scenes)[0]
            ref = save_summary_version(repo, story.id, block, [s.heads['memory'] for s in scenes[:10]], 'Анна приїхала до міста.', 'model', 'uk')
            publish_summary(repo, story.id, block.key, ref.id, story.revision)
            return {'story_id': story.id, 'scene_id': scenes[21].id}

        @app.post('/test-locations')
        def locations_fixture(model: bool = False, glue: bool = False, entries: bool = False):
            # MEMORY-LOCATIONS-S07: two scenes with a typo look-alike («Квартира Джорджа» / «Квартира Джоржа») and a nested
            # room; scene 1 has prose and a memory fact, so the memory table can change an entry type (neutral text).
            # `model` (MEMORY-LOCATIONS-S08): a third scene «Ніч» without a plan place holds «двір», a place a prose
            # search gave it (`location_source='model'`).
            # `entries` (LOCATION-ENTRIES): «Квартира Джорджа / вітальня» holds «покриття: плитка» with an open
            # conflicts «лінолеум» (from scene 1, whose prose says the quote: one no scene says is not shown) and «кахель» (imported) and an entry whose text carries markup; «двір» holds an entry «зі сцени» of a third scene
            # «Ніч», which then goes to the trash, and the two-line description «Тісний двір. / Липа біля воріт.» moved into
            # `general` by migration 008.
            from storygen.domain import SceneCreate, StoryCreate
            from storygen.memory.journal import MemoryJournal, _add_event
            story = repo.create_story(StoryCreate(title='Пристань'))
            first = repo.create_scene(story.id, SceneCreate(title='Ранок', beats='Локація: Квартира Джорджа / вітальня', character_ids=[]))
            repo.create_scene(story.id, SceneCreate(title='Вечір', beats='Локація: Квартира Джоржа, двір', character_ids=[]))
            prose = repo.save_version(story.id, first.id, 'manual', 'Чайник закипів на плиті.' + (' Стілець стоїть на лінолеумі.' if entries else ''), [])
            repo.set_head(first.id, 'prose', prose.id, repo.get_scene(first.id).revision)
            places = repo.get_scene(first.id).location_ids
            events = [_add_event('facts', 'Чайник закипів', prose.id, 'Чайник закипів на плиті.', 0, location_ids=places)]
            journal = MemoryJournal(schema_version=3, source_prose_ids=[prose.id], events=events)
            memory = repo.save_version(story.id, first.id, 'memory', journal.model_dump_json(), [prose.id])
            repo.set_head(first.id, 'memory', memory.id, repo.get_scene(first.id).revision)
            if model:
                import json as _json
                from storygen.locations import location_id, normalize
                night = repo.create_scene(story.id, SceneCreate(title='Ніч', beats='Дії: тиша.', character_ids=[]))
                with repo.db.connection() as db:
                    row = _json.loads(db.execute('SELECT payload FROM scenes WHERE id=?', (night.id,)).fetchone()[0])
                    row.update(location_ids=[location_id(story.id, normalize(('двір',)))], location_source='model')
                    db.execute('UPDATE scenes SET payload=? WHERE id=?', (_json.dumps(row, ensure_ascii=False), night.id))
                repo.db.bump_generation()
            if entries:
                from storygen.location_entries import LocationConflict
                from storygen.storage import locations as store
                night = repo.create_scene(story.id, SceneCreate(title='Ніч', beats='Дії: тиша.', character_ids=[]))
                cards = {c['path']: c['id'] for c in store.locations_view(repo, story.id)['locations']}
                room, yard = cards['Квартира Джорджа / вітальня'], cards['двір']
                def seed(db):
                    floor = store.add_entry(db, story.id, room, 'floor', 'плитка', 'timeless', None)
                    store.add_entry(db, story.id, room, 'general', 'Напис <img> на дверях', 'timeless', None)
                    store.add_entry(db, story.id, yard, 'furniture', 'лавка під липою', 'from_scene', night.id)
                    # Conflicts are written as the store keeps them: one from a scene's memory, one from an imported file.
                    card = store.load_locations(db, story.id)[room]
                    store._write(db, card.model_copy(update={'conflicts': [LocationConflict(
                        id='lc_floor', aspect='floor', entry_id=floor, text='лінолеум', quote='на лінолеумі',
                        scene_id=first.id, origin='memory'),
                        # The same entry also has a conflict from an imported file, which has no scene.
                        LocationConflict(id='lc_file', aspect='floor', entry_id=floor, text='кахель', quote='',
                                         scene_id=None, origin='imported')]}))
                    # A description written before LOCATION-ENTRIES, two lines, which migration 008 moves into `general`.
                    store._write(db, store.load_locations(db, story.id)[yard].model_copy(
                        update={'description': 'Тісний двір.\nЛипа біля воріт.'}))
                    store.backfill_entries(db)
                store.change_locations(repo, story.id, repo.get_story(story.id).revision, seed)
                repo.set_scene_trashed(story.id, night.id, repo.get_scene(night.id).revision, restore=False)
            if glue:
                # MEMORY-LOCATIONS-S11: scene «Кава» names one place with a comma inside, which the parse cuts in two.
                repo.create_scene(story.id, SceneCreate(title='Кава', beats='Локація: Бар, в якому пахне кавою, вулиця', character_ids=[]))
            return {'story_id': story.id, 'scene_id': first.id}

        @app.post('/test-memory-merge')
        def memory_merge_fixture():
            # MEMORY-MERGE-S04: part 1 — arc Z; part 2 — arcs A and B interleave, scene 4 is their meeting. Scenes 2 and 3
            # dress Anna differently, so the merge has one conflict (neutral text).
            from storygen.authoring.blueprints import save_role_settings
            from storygen.domain import ContentRating
            from storygen.providers.models import ProviderSettings, RoleSettings
            from tests.memory.merge_helpers import arc_book
            from tests.storage.test_memory_merges import coat_events
            _, story, scenes = arc_book(None, 'Z A B A+B', [['Z'], ['A', 'B']], coat_events, repo=repo)
            story = repo.update_story_rating(story.id, ContentRating(sexual=0, violence=0, themes=0), story.revision)
            save_role_settings(repo, story.id, 'planner', RoleSettings(provider=ProviderSettings(model='planner')), story.revision)
            return {'story_id': story.id, 'scene_ids': [s.id for s in scenes]}

        @app.post('/test-core-review')
        def core_review_scene():
            return core_review_fixture(repo,rated_story('Ключ і пальто'))

        @app.post('/test-language-lock/{story_id}')
        def language_lock(story_id: str):
            # STORY-LANGUAGE: a version with source_run_id stands for model material and locks the story language.
            scene = repo.list_scenes(story_id)[0]
            repo.save_version(story_id, scene.id, 'brief', '{}', [], 'browser-run')
            return {'story_id': story_id, 'scene_id': scene.id}

        @app.post('/test-reset-trial')
        def reset_trial():
            # LONG-PROSE-TRIAL-S07: the trial is one per data folder; each Store spec starts with it free.
            with app.state.repo.db.connection() as db:
                db.execute("DELETE FROM app_settings WHERE key='long_prose_trial'")
            return {'state': 'available'}

        @app.post('/test-build-edition')
        def switch_build_edition(body: dict):
            # BUILD-EDITION-001: the fixture server runs as the full edition; a spec switches it and must switch back.
            from storygen import build_edition
            original=getattr(build_edition,'_fixture_original',None) or build_edition.current
            build_edition._fixture_original=original
            if body.get('edition')=='store':
                edition=build_edition.BuildEdition(edition='store',report_url='https://example.test/report',support_url='https://example.test/thanks',waitlist_url=body.get('waitlist_url',''))
                build_edition.current=lambda:edition
            else:
                build_edition.current=original
            return {'edition': build_edition.current().edition}

        @app.post('/test-app-window')
        def switch_app_window(body: dict):
            # DESKTOP-001-S08: the fixture server is not a desktop launch; a spec turns the window on, reads what it was
            # asked to open and turns it off again.
            class Window:
                def __init__(self):
                    self.external=[]

                def open_external(self,url):
                    self.external.append(url)
            if body.get('on') is True:
                app.state.app_window=Window()
            elif body.get('on') is False and hasattr(app.state,'app_window'):
                del app.state.app_window
            window=getattr(app.state,'app_window',None)
            return {'on': window is not None, 'external': window.external if window else []}

        @app.post('/test-force-story-rating/{story_id}')
        def force_story_rating(story_id: str, body: dict):
            # Data rated in the full edition arrives in a store build unchanged; the API cannot create it there.
            import json
            with repo.db.connection() as db:
                raw=json.loads(db.execute('SELECT payload FROM stories WHERE id=?',(story_id,)).fetchone()[0])
                raw['content_rating']=raw['initial_content_rating']=body
                db.execute('UPDATE stories SET payload=? WHERE id=?',(json.dumps(raw),story_id))
            return {'ok': True}

        @app.post('/test-model-refusal')
        def model_refusal(body: dict):
            # MODEL-004: a refusal mark as the gateway records it, for the consent and refusal block spec.
            from storygen.providers.models import ProviderSettings
            from storygen.providers.policy import endpoint
            settings=ProviderSettings(provider=body['provider'],model=body['model'],base_url=body.get('base_url'))
            entry={'rating':body['rating'],'at':'2026-11-12T10:00:00+00:00','story_id':initial['story_id'],'scene_id':initial['scene_id'],'attempt_id':None,'category':'refusal_content'}
            repo.model_policy('add_refusal',entry=entry,role=body['role'],provider=settings.provider,base_url=endpoint(settings),model=settings.model)
            return {'ok': True}

        @app.post('/test-unrated')
        def unrated_story():
            # Unrated like a story created through the application; used by the rating settings spec.
            story = repo.create_story(StoryCreate(title='Без рейтингу'))
            scene = repo.create_scene(story.id, SceneCreate(title='Сцена', beats='Сцена 1: Сцена\nДії: Лєра дивиться на зорі.'))
            from storygen.authoring.blueprints import save_role_settings
            from storygen.providers.models import RoleSettings,ProviderSettings
            save_role_settings(repo,story.id,'planner',RoleSettings(provider=ProviderSettings(model='synthetic')),repo.get_story(story.id).revision)
            return {'story_id': story.id, 'scene_id': scene.id}

        @app.post('/test-budget-history')
        def budget_history_fixture(running: bool = False):
            """Two scenes: a repeated draft above the catalog price, two lost calls that wait for a check. `running`
            keeps their run active, so the server refuses a manual check."""
            from datetime import datetime, timedelta, timezone
            from storygen.billing.models import Tariff
            from storygen.billing.service import mark_sent, reserve, save_tariff, set_limit, settle
            from storygen.domain import StageAttempt
            from storygen.run_models import Run, RunRequest
            story = repo.create_story(StoryCreate(title='Витрати'))
            scenes = [repo.create_scene(story.id, SceneCreate(title=title, beats='')) for title in ('Перша <b>сцена</b>', 'Друга')]
            scope, url = 'story:' + story.id, 'https://openrouter.ai/api/v1'
            set_limit(repo, scope, '10', expected_revision=0)
            save_tariff(repo, Tariff(provider='openrouter', model='m', base_url=url, input_per_million='1', output_per_million='2',
                source='fixture', kind='manual', expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat()))
            lost = 'running' if running else 'failed'
            calls = [('one', 'completed', 0, 'draft', 'completed', '0.0012'), ('two', 'completed', 0, 'draft', 'completed', '0.00216'),
                     ('three', lost, 1, 'edit', 'failed', None), ('three', lost, 1, 'memory', 'failed', None)]
            for run_id, run_state, index, stage, state, usd in calls:
                run_key, call = f'{story.id}-{run_id}', f'{story.id}-{run_id}-{stage}'
                run = Run(id=run_key, story_id=story.id, request_id=run_key, state=run_state, tasks=[],
                          request=RunRequest(story_id=story.id, mode='stage', stage='draft', scene_id=scenes[index].id))
                attempt = StageAttempt(id=call, run_id=run_key, story_id=story.id, scene_id=scenes[index].id, stage=stage,
                                       state=state, context={}, partial_path='')
                with repo.db.connection() as db:
                    db.execute('INSERT OR IGNORE INTO runs VALUES(?,?,?,?,?)', (run_key, story.id, run_key, run_state, run.model_dump_json()))
                    db.execute('INSERT INTO stage_attempts VALUES(?,?,?,?,?,?)', (call, run_key, story.id, scenes[index].id, state, attempt.model_dump_json()))
                reserve(repo, scope=scope, run_id=run_key, call_id=call, attempt_id=call, provider='openrouter', model='m', base_url=url,
                        request_hash=call, input_tokens=1000, output_tokens=1000)
                mark_sent(repo, call)
                settle(repo, call, usage={'prompt_tokens': 1000, 'completion_tokens': 100} if usd else {}, reported_usd=usd, complete=bool(usd))
            return {'story_id': story.id}

        @app.post('/test-editor-slow')
        def editor_slow():
            from storygen.authoring.blueprints import save_role_settings
            from storygen.providers.models import RoleSettings,ProviderSettings
            fixture=make_fixture()
            save_role_settings(repo,fixture['story_id'],'editor',RoleSettings(provider=ProviderSettings(model='synthetic-slow'),edit_mode='patches'),repo.get_story(fixture['story_id']).revision)
            return fixture

        @app.post('/test-book')
        def book_fixture():
            """Two scenes; the first scene's prose changed after the second was written (neutral text)."""
            from storygen.generation.dependencies import save_manual_prose
            story=rated_story('Лист у бібліотеці')
            first=repo.create_scene(story.id,SceneCreate(title='План'))
            second=repo.create_scene(story.id,SceneCreate(title='Вечір'))
            save_manual_prose(repo,first.id,'Марія знає про лист.',0)
            prose=save_manual_prose(repo,second.id,'Марія згадала лист.',0)
            save_manual_prose(repo,first.id,'Марія не знає про лист.',repo.get_scene(first.id).revision)
            return dict(story_id=story.id,scene_id=second.id,prose_id=prose.id)

        @app.post('/test-card-invalidation')
        def card_invalidation_fixture():
            """A finished scene the author approved (brief, prose, own memory): «Валідна»; Олена is in its cast."""
            import json
            from storygen.characters.service import save_character_material
            from storygen.generation.dependencies import save_manual_prose
            from storygen.memory.journal import MemoryJournal, _add_event
            from storygen.memory.service import save_scene_memory
            from storygen.storage.link_decisions import decide_link
            from storygen.storage.links import scene_links
            story=rated_story('Маяк на пагорбі')
            scene=repo.create_scene(story.id,SceneCreate(title='Ранок',beats='Маяк\nЛокація: Пагорб'))
            entry={'id':None,'text':'Доглядачка маяка.','availability':'timeless','available_from_scene_id':None,'origin':'author','sources':[]}
            cards=save_character_material(repo,story.id,[{'id':None,'schema_version':2,'name':'Олена','entries':[entry]}],repo.get_story(story.id).revision)
            repo.update_scene_metadata(scene.id,{'character_ids':[cards['cards'][0]['id']]},repo.get_scene(scene.id).revision)
            brief=json.dumps({'objective':'Світло на воді','beats':['Маяк'],'constraints':[],'proposed_changes':[]},ensure_ascii=False)
            ref=repo.save_version(story.id,scene.id,'brief',brief,[])
            repo.set_head(scene.id,'brief',ref.id,repo.get_scene(scene.id).revision)
            prose=save_manual_prose(repo,scene.id,'Олена запалила маяк.',repo.get_scene(scene.id).revision)
            journal=MemoryJournal(source_prose_ids=[prose.id],events=[_add_event('facts','Олена запалила маяк',prose.id,'Олена запалила маяк',0)])
            save_scene_memory(repo,scene.id,journal.model_dump_json(),repo.get_scene(scene.id).revision)
            for link in ('brief','prose'):
                decide_link(repo,scene.id,link,'approve',scene_links(repo.context_view(story.id),scene.id)[link].fingerprint,marker_of(repo,scene.id,link))
            return dict(story_id=story.id,scene_id=scene.id)

        @app.post('/test-memory-decision')
        def memory_decision_fixture(previous_memory: bool = True):
            """Two approved scenes with memory; the first scene's prose changed after its memory (Z3 unchecked), so the
            second scene's stages wait for the author. previous_memory=false: the first scene has no memory at all."""
            import json
            from storygen.authoring.blueprints import save_role_settings
            from storygen.generation.dependencies import save_manual_prose
            from storygen.memory.journal import MemoryJournal, _add_event
            from storygen.memory.service import save_scene_memory
            from storygen.providers.models import RoleSettings,ProviderSettings
            from storygen.storage.link_decisions import decide_link
            from storygen.storage.links import scene_links
            story=rated_story('Маяк і човен')
            for role in ('planner','writer','editor','memory'):
                save_role_settings(repo,story.id,role,RoleSettings(provider=ProviderSettings(model='synthetic-'+role)),repo.get_story(story.id).revision)
            def scene_with(title,text,previous,memory=True):
                scene=repo.create_scene(story.id,SceneCreate(title=title,beats=title))
                brief=json.dumps({'objective':title,'beats':[title],'constraints':[],'proposed_changes':[]},ensure_ascii=False)
                ref=repo.save_version(story.id,scene.id,'brief',brief,[])
                repo.set_head(scene.id,'brief',ref.id,repo.get_scene(scene.id).revision)
                prose=save_manual_prose(repo,scene.id,text,repo.get_scene(scene.id).revision)
                journal=None
                if memory:
                    base=previous or MemoryJournal()
                    event=_add_event('facts',text.rstrip('.'),prose.id,text.rstrip('.'),len(base.events))
                    journal=MemoryJournal(source_prose_ids=base.source_prose_ids+[prose.id],events=base.events+[event])
                    save_scene_memory(repo,scene.id,journal.model_dump_json(),repo.get_scene(scene.id).revision)
                for link in ('brief','prose'):
                    state=scene_links(repo.context_view(story.id),scene.id)[link]
                    if state.status=='unchecked':decide_link(repo,scene.id,link,'approve',state.fingerprint,marker_of(repo,scene.id,link))
                return scene,journal
            first,journal=scene_with('Ранок','Олена запалила маяк.',None,previous_memory)
            if not previous_memory:
                second=repo.create_scene(story.id,SceneCreate(title='Вечір',beats='Вечір'))
                brief=json.dumps({'objective':'Вечір','beats':['Вечір'],'constraints':[],'proposed_changes':[]},ensure_ascii=False)
                ref=repo.save_version(story.id,second.id,'brief',brief,[])
                repo.set_head(second.id,'brief',ref.id,repo.get_scene(second.id).revision)
                return dict(story_id=story.id,first_id=first.id,second_id=second.id)
            second,_=scene_with('Вечір','Олена погасила маяк.',journal)
            save_manual_prose(repo,first.id,'Олена запалила старий маяк.',repo.get_scene(first.id).revision)
            return dict(story_id=story.id,first_id=first.id,second_id=second.id)

        @app.post('/test-scene-audit')
        def scene_audit_fixture(memory: bool = False):
            """A scene with an unchecked brief and prose and an auditor of its own (synthetic, local: no budget).
            `memory` adds the scene's memory, so its memory link is valid instead of unavailable."""
            import json
            from storygen.authoring.blueprints import save_role_settings
            from storygen.generation.dependencies import save_manual_prose
            from storygen.providers.models import RoleSettings,ProviderSettings
            story=rated_story('Маяк і човен')
            save_role_settings(repo,story.id,'auditor',RoleSettings(provider=ProviderSettings(model='synthetic-auditor'),temperature=0.2,
                context_tokens=200000,max_input_chars=400000,max_output_tokens=4096),repo.get_story(story.id).revision)
            scene=repo.create_scene(story.id,SceneCreate(title='Ранок',beats='Маяк і човен'))
            brief=json.dumps({'objective':'Світло на воді','beats':['Маяк'],'constraints':[],'proposed_changes':[]},ensure_ascii=False)
            ref=repo.save_version(story.id,scene.id,'brief',brief,[])
            repo.set_head(scene.id,'brief',ref.id,repo.get_scene(scene.id).revision)
            prose=save_manual_prose(repo,scene.id,'Ранок: світло на воді.',repo.get_scene(scene.id).revision)
            if memory:
                from storygen.memory.journal import MemoryJournal, _add_event
                import json
                from storygen.memory.service import save_scene_memory
                event=_add_event('facts','Світло на воді',prose.id,'світло на воді',0)
                journal=MemoryJournal(source_prose_ids=[prose.id],events=[event])
                save_scene_memory(repo,scene.id,journal.model_dump_json(),repo.get_scene(scene.id).revision)
            return dict(story_id=story.id,scene_id=scene.id)

        @app.post('/test-book-validation')
        def book_validation_fixture(slow_planner: bool = False, slow_auditor: bool = False):
            """Two scenes with a brief, prose and memory, all links unchecked; the first brief disagrees with the plan.
            The auditor is synthetic and local (no budget). `slow_planner` adds a planner whose brief runs until cancelled; `slow_auditor` makes the auditor hold the run until cancelled."""
            import json
            from storygen.authoring.blueprints import save_role_settings
            from storygen.generation.dependencies import save_manual_prose
            from storygen.memory.journal import MemoryJournal, _add_event
            from storygen.memory.service import save_scene_memory
            from storygen.providers.models import RoleSettings,ProviderSettings
            story=rated_story('Маяк і човен')
            save_role_settings(repo,story.id,'auditor',RoleSettings(provider=ProviderSettings(model='synthetic-book-auditor'),temperature=0.2,
                context_tokens=200000,max_input_chars=400000,max_output_tokens=4096),repo.get_story(story.id).revision)
            journal=MemoryJournal()
            ids=[]
            for title,objective,text in (('Ранок','Світло на воді','Олена запалила маяк.'),('Вечір','Човен біля берега','Олена погасила маяк.')):
                scene=repo.create_scene(story.id,SceneCreate(title=title,beats=title))
                brief=json.dumps({'objective':objective,'beats':[title],'constraints':[],'proposed_changes':[]},ensure_ascii=False)
                ref=repo.save_version(story.id,scene.id,'brief',brief,[])
                repo.set_head(scene.id,'brief',ref.id,repo.get_scene(scene.id).revision)
                prose=save_manual_prose(repo,scene.id,text,repo.get_scene(scene.id).revision)
                event=_add_event('facts',text.rstrip('.'),prose.id,text.rstrip('.'),len(journal.events))
                journal=MemoryJournal(source_prose_ids=journal.source_prose_ids+[prose.id],events=journal.events+[event])
                save_scene_memory(repo,scene.id,journal.model_dump_json(),repo.get_scene(scene.id).revision)
                ids.append(scene.id)
            if slow_auditor:
                save_role_settings(repo,story.id,'auditor',RoleSettings(provider=ProviderSettings(model='synthetic-slow'),temperature=0.2,
                    context_tokens=200000,max_input_chars=400000,max_output_tokens=4096),repo.get_story(story.id).revision)
            if slow_planner:
                save_role_settings(repo,story.id,'planner',RoleSettings(provider=ProviderSettings(model='synthetic-slow')),repo.get_story(story.id).revision)
            return dict(story_id=story.id,first_id=ids[0],second_id=ids[1])

        @app.post('/test-long-book')
        def long_book_fixture():
            """R16-SUGGEST-S07: a plan with an idea and three scenes; the writer's character limit fits the first two."""
            import json
            from storygen.authoring.blueprints import save_role_settings
            from storygen.authoring.imports import SourceFile, import_sources
            from storygen.generation.dependencies import save_manual_prose
            from storygen.generation.publication_metadata import build_publication_context
            from storygen.providers.models import RoleSettings,ProviderSettings
            story=rated_story('Маяк над затокою')
            plan='Задум: доглядачка маяка шукає зниклого брата.\n\n'+''.join(f'## Сцена {n}: {title}\nОпис\n' for n,title in enumerate(('Ранок','Шторм','Човен'),1))
            import_sources(repo,story.id,[SourceFile(name='plan.md',raw=plan.encode())])
            for scene in repo.list_scenes(story.id):
                save_manual_prose(repo,scene.id,f'{scene.title}. '+'Хвилі билися об каміння, і ліхтар світив крізь туман. '*30,repo.get_scene(scene.id).revision)
            def writer(limit):
                save_role_settings(repo,story.id,'writer',RoleSettings(provider=ProviderSettings(model='synthetic-card-writer'),
                    context_tokens=400000,max_input_chars=limit,max_output_tokens=4096),repo.get_story(story.id).revision)
            writer(4000000)
            full=build_publication_context(repo,story.id)
            whole=len(json.dumps(full.api_request,ensure_ascii=False,separators=(',',':')))
            writer(whole-1200)  # one scene (~1.7k characters) short of the whole book
            return dict(story_id=story.id)

        @app.post('/test-editor-import')
        def editor_import_fixture():
            """EDITOR-IMPORT UI: three scenes exported to DOCX; the editor changed scene 1 (tracked), left a comment on
            scene 2, and scene 3's prose changed after the export, so the summary needs the author's choice."""
            import base64
            from storygen.application.exports import export_story
            from storygen.generation.dependencies import save_manual_prose
            from tests.publication.editor_import_helpers import edit, ranged, run, split, tracked
            story=rated_story('Маяк на пірсі')
            ids=[]
            for title,text in (('Ранок','Ранок на пірсі був тихий.'),('Хвилі','Хвилі билися об старі палі.'),('Вечір','Увечері маяк засвітився.')):
                scene=repo.create_scene(story.id,SceneCreate(title=title,beats=title))
                save_manual_prose(repo,scene.id,text,repo.get_scene(scene.id).revision,content_format='markdown')
                ids.append(scene.id)
            content=export_story(repo,story.id,'docx').read_bytes()
            def change(xml):
                xml=split(xml,'тихий',tracked('тихий','ясний'))
                return split(xml,'старі палі',ranged(7,run('старі палі')))
            docx=edit(content,change,[(7,'Редакторка','Які саме палі?')])
            save_manual_prose(repo,ids[2],'Увечері маяк спалахнув.',repo.get_scene(ids[2]).revision,content_format='markdown')
            return {'story_id':story.id,'docx_base64':base64.b64encode(docx).decode('ascii'),'scene_ids':ids}

        @app.post('/test-manuscript-import')
        def manuscript_import_fixture(parts: bool = False):
            """MANUSCRIPT-IMPORT UI: the same small manuscript as DOCX and Markdown (neutral text about a pier lighthouse):
            a book title, a short dedication (front matter), chapter 1 split by a separator, and a long chapter 2 with one
            proposed boundary — four scenes: «Пірс (1)», «Пірс (2)», «Шторм (1)», «Шторм (2)» (proposed). `parts`: the
            Markdown also opens each chapter with a part heading («Частина 1. Берег», «Частина 2. Море»; LONG-PROSE-TRIAL)."""
            import base64
            from tests.publication.manuscript_fixtures import docx, para, style
            prose=lambda n,seed:' '.join(f'Хвиля {seed}{i} била об старий пірс' for i in range(n//6))+'.'
            chapter1=[prose(60,'а'),prose(60,'б'),'* * *',prose(60,'в')]
            chapter2=[prose(120,f'г{k}-') for k in range(26)]
            body=para('Маяк на пірсі','Title')+para('Присвячую доглядачам маяків.')+para('Глава 1. Пірс')
            body+=''.join(para(text) for text in chapter1)+para('Глава 2. Шторм')+''.join(para(text) for text in chapter2)
            first,second=('Частина 1. Берег\n\n','Частина 2. Море\n\n') if parts else ('','')
            md='# Маяк на пірсі\n\nПрисвячую доглядачам маяків.\n\n'+first+'Глава 1. Пірс\n\n'+'\n\n'.join(chapter1)
            md+='\n\n'+second+'Глава 2. Шторм\n\n'+'\n\n'.join(chapter2)+'\n'
            return {'docx_base64':base64.b64encode(docx(body,[style('Title','title')])).decode('ascii'),
                    'md_base64':base64.b64encode(md.encode('utf-8')).decode('ascii')}

        @app.post('/test-character-extract')
        def character_extract_fixture(proposal: bool = False, places_only: bool = False):
            """R-51 «Знайти персонажів і місця у прозі» (spec §6): a book imported from a manuscript (two scenes of prose, no
            memory) with card «Олена»; the memory role is local (the cost is unknown) and slow, so a started search waits
            until it is cancelled. `proposal`: a finished search left a proposal — new card «Марко» (other names «Марк»,
            suggested, and «сторож», not suggested), the name «Оленка» for «Олена», «Олена» as the main character and
            both scene casts; places (spec 2 §5): «Пірс» (new) and «Маяк / ліхтарна» (new, not named in the prose, not
            suggested) for scene 1, «Маяк» (new) for scene 2. `places_only`: the same proposal with places and nothing
            else. Neutral text about a pier lighthouse."""
            from datetime import datetime, timezone
            from storygen.authoring.blueprints import save_role_settings
            from storygen.domain import ContentRating, ManuscriptImportOrigin, new_id
            from storygen.generation.extract_run import proposal_fingerprint
            from storygen.providers.models import RoleSettings, ProviderSettings
            from storygen.run_models import Run, RunRequest
            from storygen.storage.manuscript_store import publish_manuscript
            from tests.series.helpers import card, publish_cards
            origin = ManuscriptImportOrigin(file_name='mayak.docx', file_sha256='b'*64, imported_at=datetime.now(timezone.utc))
            story, scenes = publish_manuscript(repo, StoryCreate(title='Маяк і човен', content_rating=ContentRating(sexual=0, violence=0, themes=0)),
                                               [('Пірс', 'Олена стояла на пірсі. Марко махнув їй з човна.', 'markdown', None, 8),
                                                ('Шторм', 'Уночі Марко запалив маяк, і той світив до ранку.', 'markdown', None, 9)],
                                               origin, False)
            publish_cards(repo, story, [card('A', 'Олена')])
            save_role_settings(repo, story.id, 'memory', RoleSettings(provider=ProviderSettings(model='synthetic-slow'), context_tokens=131072),
                               repo.get_story(story.id).revision)
            scenes = [repo.get_scene(scene.id) for scene in scenes]
            if proposal:
                quote = lambda scene, text: {'version_id': scene.heads['prose'], 'scene_id': scene.id, 'quote': text}
                body = {'cards': [{'key': 'n1', 'name': 'Марко', 'other_names': [{'name': 'Марк', 'suggested': True}, {'name': 'сторож', 'suggested': False}],
                                   'quotes': [quote(scenes[0], 'Марко махнув їй з човна'), quote(scenes[1], 'Уночі Марко запалив маяк')],
                                   'first_scene_id': scenes[0].id}],
                        'name_updates': [{'card_id': 'A', 'names': [{'name': 'Оленка', 'suggested': True}]}],
                        'protagonist': {'ref': 'A', 'scores': [1.0]},
                        'casts': [{'scene_id': scenes[0].id, 'mode': 'set', 'participants': ['A', 'n1']},
                                  {'scene_id': scenes[1].id, 'mode': 'set', 'participants': ['n1']}],
                        'locations': [{'scene_id': scenes[0].id, 'mode': 'set', 'places': [
                                          {'ref': 'l1', 'path': 'Пірс', 'new': True, 'suggested': True},
                                          {'ref': 'l2', 'path': 'Маяк / ліхтарна', 'new': True, 'suggested': False}]},
                                      {'scene_id': scenes[1].id, 'mode': 'set', 'places': [
                                          {'ref': 'l3', 'path': 'Маяк', 'new': True, 'suggested': True}]}],
                        'skipped_scenes': [], 'calls': 1, 'partial': False, 'cost_usd': None,
                        'source': {'scenes': {s.id: {'version_id': s.heads['prose'], 'sha256': repo.get_version(s.heads['prose']).sha256} for s in scenes},
                                   'start_cards_version_id': repo.get_story(story.id).characters_version_id, 'group_words': 5000}}
                if places_only:
                    body.update(cards=[], name_updates=[], protagonist=None, casts=[])
                body['fingerprint'] = proposal_fingerprint(body)
                repo.enqueue_run(Run(id=new_id(), story_id=story.id, request_id='extract-'+new_id(), state='completed', tasks=[],
                                     request=RunRequest(story_id=story.id, mode='character_extract', group_words=5000),
                                     checkpoint={'phase': 'done', 'proposal': body}))
            return {'story_id': story.id, 'scene_ids': [scene.id for scene in scenes]}

        @app.post('/test-link-fix')
        def link_fix_fixture(link: str = 'prose', author: bool = False):
            """CONSISTENCY-FIX: the auditor found two discrepancies in the prose or in the brief of a scene (neutral text, no budget)."""
            import json
            from storygen.authoring.blueprints import save_role_settings
            from storygen.generation.dependencies import save_manual_prose
            from storygen.providers.models import RoleSettings,ProviderSettings
            from tests.application.test_link_fix_prose import verdict
            story=rated_story('Зорі над парком')
            for role,model in (('writer','synthetic-rewrite'),('planner','synthetic-fix-planner')):
                save_role_settings(repo,story.id,role,RoleSettings(provider=ProviderSettings(model=model)),repo.get_story(story.id).revision)
            scene=repo.create_scene(story.id,SceneCreate(title='Вечір',beats='Лєра в парку бачить сузір’я.'))
            brief=json.dumps({'objective':'Лєра дивиться на зорі','beats':['Лєра в парку','Лєра бачить місяць'],'constraints':[],'proposed_changes':[]},ensure_ascii=False)
            ref=repo.save_version(story.id,scene.id,'brief',brief,[])
            scene=repo.set_head(scene.id,'brief',ref.id,scene.revision)
            save_manual_prose(repo,scene.id,'Лєра побачила зорі.\n\nВечір був тихим.',scene.revision)
            verdict(repo,story,scene,link,({'text':'За планом Лєра бачить сузір’я','quote':'зорі' if link=='prose' else 'місяць'},
                                          {'text':'Немає дощу','quote':None}))
            if author:
                repo.update_writing_mode(story.id,'author',repo.get_story(story.id).revision)
            return dict(story_id=story.id,scene_id=scene.id,brief_id=ref.id)

        @app.post('/test-literary')
        def literary_fixture(series: bool = False, tight: bool = False, thinking: bool = False):
            """LITERARY-EDITOR: two scenes with prose and a local literary editor (neutral text, no budget).
            `series`: the book is number 2 of a series and has the start snapshot of its finished book 1.
            `tight`: the limit of the role has room for both scenes and not for the records of book 1.
            `thinking`: the model spends the whole answer limit on reasoning."""
            from storygen.authoring.blueprints import save_role_settings
            from storygen.generation.dependencies import save_manual_prose
            from storygen.providers.models import RoleSettings,ProviderSettings
            story=rated_story('Маяк і човен')
            save_role_settings(repo,story.id,'literary',RoleSettings(provider=ProviderSettings(model='synthetic-thinking' if thinking else 'synthetic-literary')),repo.get_story(story.id).revision)
            ids=[]
            for title,text in (('Ранок','Світло лягло на воду. Човен стояв біля пірса.'),
                               ('Вечір','Світло лягло на воду. Олена запалила лампу, бо було темно.')):
                scene=repo.create_scene(story.id,SceneCreate(title=title,beats='Маяк'))
                save_manual_prose(repo,scene.id,text,scene.revision)
                ids.append(scene.id)
            if series:
                import uuid
                from storygen.storage import series as store
                from tests.series.helpers import finished_book,into_series
                item=store.create_series(repo,f'Сага човна {uuid.uuid4().hex[:6]}')
                into_series(repo,finished_book(repo,'Перша книга')[0],item.id,1)
                into_series(repo,story,item.id,2)
                store.refresh_snapshot(repo,story.id,repo.get_story(story.id).revision)
            if tight:
                from storygen.generation.literary_context import build_literary_context
                from storygen.generation.literary_series import series_block
                settings=RoleSettings(provider=ProviderSettings(model='synthetic-literary'))
                view=repo.context_view(story.id);scene=view.get_scene(ids[1])
                full=build_literary_context(repo,scene.id,settings)
                size=len(full.system_text)+len(full.user_text)-len(series_block(view,view.story,scene,limit=settings.max_input_chars).text)
                save_role_settings(repo,story.id,'literary',settings.model_copy(update={'max_input_chars':size}),repo.get_story(story.id).revision)
            return dict(story_id=story.id,first_id=ids[0],second_id=ids[1])

        @app.post('/test-draft-chain')
        def draft_chain_fixture(editor: str = 'chain-editor', literary: str = 'chain-literary', prose: bool = False):
            """DRAFT-CHAIN: a scene with a brief and the three roles of the chain, all local (neutral text, no budget).
            `editor`, `literary`: the models of the roles; `synthetic-slow` holds a step, `chain-unusable` fails the review."""
            import json
            from storygen.generation.dependencies import save_manual_prose
            story=rated_story('Вечірній парк')
            scene=repo.create_scene(story.id,SceneCreate(title='Ліхтарі',beats='Лєра йде парком.'))
            repo.create_scene(story.id,SceneCreate(title='Міст',beats='Лєра чекає на мосту.'))
            brief=repo.save_version(story.id,scene.id,'brief',json.dumps(dict(objective='Прогулянка',beats=['Лєра йде алеєю.'],constraints=[],proposed_changes=[]),ensure_ascii=False),[])
            repo.set_head(scene.id,'brief',brief.id,repo.get_scene(scene.id).revision)
            if prose:save_manual_prose(repo,scene.id,'Стара проза.',repo.get_scene(scene.id).revision)
            for role,model in (('writer','chain-writer'),('editor',editor),('literary',literary)):chain_role(story.id,role,model)
            return dict(story_id=story.id,scene_id=scene.id)

        @app.post('/test-draft-chain/role')
        def chain_role(story_id: str, role: str, model: str):
            from storygen.authoring.blueprints import save_role_settings
            from storygen.providers.models import RoleSettings,ProviderSettings
            values={'edit_mode':'diff','edit_pass_limit':3} if role=='editor' else {}
            save_role_settings(repo,story_id,role,RoleSettings(provider=ProviderSettings(model=model),context_tokens=32768,**values),repo.get_story(story_id).revision)
            return {'ok':True}

        @app.post('/test-memory-build')
        def memory_build_fixture(series: bool = False, narrow: bool = False):
            """R-48 «Побудувати пам'ять» (spec §5): a book imported from a manuscript (two scenes of prose, no plan, no
            memory) with card «Олена», named in scene 1. The memory role is local (no tariff: the cost is unknown) and slow,
            so a started run waits until it is cancelled. `narrow`: the default role limits, which neither scene fits.
            `series`: the book is number 2 of a series whose finished book 1 has memory, without a start snapshot and
            without cards of its own. Neutral text about a pier lighthouse."""
            import uuid
            from datetime import datetime, timezone
            from storygen.authoring.blueprints import save_role_settings
            from storygen.domain import ContentRating, ManuscriptImportOrigin
            from storygen.providers.models import RoleSettings, ProviderSettings
            from storygen.storage.manuscript_store import publish_manuscript
            from tests.series.helpers import card, finished_book, into_series, publish_cards
            origin = ManuscriptImportOrigin(file_name='mayak.docx', file_sha256='a'*64, imported_at=datetime.now(timezone.utc))
            slot = None
            if series:
                from storygen.storage import series as store
                item = store.create_series(repo, f'Сага маяка {uuid.uuid4().hex[:6]}')
                first, _, _ = finished_book(repo, 'Перша книга')
                into_series(repo, first, item.id, 1)
                slot = (item.id, 2)
            story, scenes = publish_manuscript(repo, StoryCreate(title='Маяк на пірсі', content_rating=ContentRating(sexual=0, violence=0, themes=0)),
                                               [('Пірс', 'Олена стояла на пірсі й дивилася на воду.', 'markdown', None, 8),
                                                ('Шторм', 'Уночі почався шторм, і маяк світив до ранку.', 'markdown', None, 9)],
                                               origin, False, series=slot)
            if not series:
                publish_cards(repo, story, [card('A', 'Олена')])
            role = RoleSettings(provider=ProviderSettings(model='synthetic-slow')) if narrow else \
                RoleSettings(provider=ProviderSettings(model='synthetic-slow'), context_tokens=131072)
            save_role_settings(repo, story.id, 'memory', role, repo.get_story(story.id).revision)
            return {'story_id': story.id, 'scene_ids': [scene.id for scene in scenes]}

        @app.post('/test-editor-import-touch/{scene_id}')
        def editor_import_touch(scene_id: str):
            # Changes a scene's prose between the summary and the save: the save then answers 409.
            from storygen.generation.dependencies import save_manual_prose
            save_manual_prose(repo,scene_id,'Ранок на пірсі був зовсім інший.',repo.get_scene(scene_id).revision,content_format='markdown')

        # ONBOARDING-WIZARD: a fake OpenRouter for the wizard's key check and catalog (welcome.spec.mjs); never the network.
        app.state.openrouter_client = fake_openrouter
        os.environ.pop('OBSCURA_CODEX_ONBOARDING', None)

        @app.post('/test-welcome')
        def welcome_fixture(body: dict):
            # {"open": true} — no route, no wizard record, an empty key store: the wizard starts over;
            # {"open": false} — the same, but the wizard is closed again (as every other spec expects);
            # {"env_key": "..."} also sets OPENROUTER_API_KEY in the server's environment.
            from storygen.storage.onboarding_store import ROUTE_KEY, STATE_KEY
            from storygen.onboarding.route import BASE_ROLES, _preset_roles, load_route
            from storygen.providers.models import RoleSettings
            from storygen.providers.policy import endpoint
            route = load_route(repo)
            if route is not None and route.kind == 'openrouter':  # the consent records go with the route; a Claude route has none
                for name, raw in _preset_roles(repo, route).items():
                    if name in BASE_ROLES:
                        provider = RoleSettings.model_validate(raw).provider
                        repo.model_policy('delete_consent', role=name, provider=provider.provider,
                                          base_url=endpoint(provider), model=provider.model)
            with repo.db.connection() as db:
                db.execute('DELETE FROM app_settings WHERE key IN (?,?)', (ROUTE_KEY, STATE_KEY))
            if not body.get('open', True):
                dismiss_wizard(repo)
            secrets.set_backend(MemorySecretStore())
            os.environ.pop('OBSCURA_CODEX_ONBOARDING', None)
            os.environ.pop('OPENROUTER_API_KEY', None)
            if body.get('env_key'):
                os.environ['OPENROUTER_API_KEY'] = body['env_key']
            return {'ok': True}

        @app.post('/test-welcome-first')
        def welcome_first_fixture(body: dict):
            """ONBOARDING-WIZARD step 6 (welcome.spec.mjs; call after a saved route): the wizard's book — two chapters of prose
            with the route's roles — in one of the states {"state": "extract" | "review" | "ages" | "minors" | "topup" | "result"}.
            No model is called: a run the page starts meets the forbidden gateway and fails. Neutral text about a pier.
            ONBOARDING-WIZARD-S16: {"route": "claude"} saves the Claude route (mode «Пише Claude») and the wizard's choice of it
            first; {"rating": 1} gives the book sexual content without the OpenRouter consent. ONBOARDING-WIZARD-S17 states of
            the Claude way: "chat" — the search session over the first chapters is open; "build" — the cards and the casts;
            "rejected" — "build", the memory limit and three rejected answers; "obscura_mode" — "build" in «пише Obscura».
            LOCATION-ENTRIES §5: {"places": true} adds the book's pending proposal of a pass over places."""
            from storygen.domain import StageAttempt, new_id
            from storygen.onboarding.wizard import load_record, save_record
            from storygen.run_models import Run, RunRequest
            from storygen.storage.scene_cast import apply_cast
            from tests.onboarding.helpers import current_memory, imported_book, proposal_run
            from tests.series.helpers import card, publish_cards
            state = body['state']
            adult = state in ('ages', 'minors')
            provider = body.get('route')
            chat_way = provider in ('claude', 'codex')
            if chat_way:
                from storygen.onboarding.route import ClaudeChatRoute, CodexChatRoute, load_route as saved_route, save_route
                from storygen.onboarding.wizard import load_record as wizard_record, save_record as keep_record
                current = saved_route(repo)
                kind = 'codex_chat' if provider == 'codex' else 'claude_chat'
                model = CodexChatRoute if provider == 'codex' else ClaudeChatRoute
                save_route(repo, model(kind=kind, revision=0, writing_mode='chat'),
                           None if current is None else current.revision)
                record = wizard_record(repo)
                keep_record(repo, record.model_copy(update={'route_kind': kind}), record.revision)
            story, scenes = imported_book(repo, [('Пірс', 'Олена стояла на пірсі. Марко махнув їй з човна.', 8000 if state == 'result' else 9),
                                                 ('Шторм', 'Уночі Марко запалив маяк, і той світив до ранку.', 9)]
                                          + ([('Ранок', 'Зранку човен повернувся до пірса.', 6)] if state == 'result' else []),
                                          rating=1 if adult else body.get('rating', 0))
            if adult and not chat_way:  # step 6 opens only with the consent (MODEL-003); step 5 covers giving it
                from storygen.onboarding.consent import grant_route_consent
                grant_route_consent(repo, repo.get_story(story.id))
            if state not in ('extract', 'chat'):
                entries = [{'id': 'a1', 'text': 'Вік: 16', 'availability': 'timeless', 'origin': 'author'}] if state == 'minors' else []
                if state == 'result':  # an accepted card: its first entry is the quote of the first mention
                    entries = [{'id': 'q1', 'text': '«Олена стояла на пірсі»', 'availability': 'from_scene', 'available_from_scene_id': scenes[0].id,
                                'origin': 'model', 'sources': [{'version_id': scenes[0].heads['prose'], 'quote': 'Олена стояла на пірсі'}]}]
                publish_cards(repo, story, [card('A', 'Олена', entries)])
            if state in ('ages', 'minors', 'topup', 'result', 'build', 'rejected', 'obscura_mode'):
                apply_cast(repo, story.id, {scene.id: ['A'] for scene in scenes}, repo.get_story(story.id).revision)
            scenes = [repo.get_scene(scene.id) for scene in scenes]
            if state == 'result':  # the first chapters' memory is current: the wizard opens at step 7
                from storygen.memory.journal import _add_event, load_memory
                from storygen.memory.service import publish_memory_journal
                first = current_memory(repo, scenes[0])
                journal = load_memory(repo.read_text(first.heads['memory']))
                # MEMORY-SELECT-S09: the hero's clothing slot, for the label of a record of a constant field.
                journal.events.append(_add_event('character_states', 'Синя сукня', first.heads['prose'], 'Олена стояла на пірсі',
                                                 len(journal.events), ['A'], slot='clothing'))
                publish_memory_journal(repo, first.id, journal, first.revision)
                scenes = [repo.get_scene(scene.id) for scene in scenes]
            if state == 'chat':
                from storygen.onboarding.claude_open import prepare
                prepare(repo, story.id, 'extract')
            if state == 'rejected':
                from storygen.application.chat_memory import note_memory_answer, set_limit
                set_limit(repo, story.id, scenes[-1].id, 0)
                for _ in range(3):
                    note_memory_answer(repo, story.id, accepted=False)
            if state == 'obscura_mode':
                repo.update_writing_mode(story.id, 'obscura', repo.get_story(story.id).revision)
            run_id = None
            if state == 'review':
                run_id = proposal_run(repo, repo.get_story(story.id), scenes).id
            if body.get('places'):
                proposal_run(repo, repo.get_story(story.id), scenes, cards=[], casts=[], scope='places')
            if state == 'topup':
                run, _ = repo.enqueue_run(Run(id=new_id(), story_id=story.id, request_id='memory-'+new_id(), state='failed', tasks=[],
                                              request=RunRequest(story_id=story.id, mode='rebuild_memory', scene_id=scenes[0].id)))
                repo.save_attempt(StageAttempt(id=new_id(), run_id=run.id, story_id=story.id, scene_id=scenes[0].id, stage='memory',
                                               state='failed', context={'generation_failure': {'category': 'quota', 'http_status': 402}},
                                               partial_path='partial.txt', error='HTTP 402'))
                run_id = run.id
            record = load_record(repo)
            save_record(repo, record.model_copy(update={'story_id': story.id}), record.revision)
            if body.get('codex_off'):
                os.environ['OBSCURA_CODEX_ONBOARDING'] = '0'
            return {'story_id': story.id, 'scene_ids': [scene.id for scene in scenes], 'run_id': run_id}

        @app.post('/test-codex-sample-answer')
        def codex_sample_answer(body: dict):
            from storygen.application.chat_extract import extract_result, extract_task
            from storygen.application.chat_memory import memory_task
            from storygen.domain import ExternalOrigin
            from storygen.onboarding.wizard import load_record
            from tests.application.test_chat_extract_task import answer
            from storygen.memory.journal import MemoryJournal
            from storygen.memory.service import manual_memory_context, save_memory_journal
            story_id = load_record(repo).story_id
            if body['stage'] == 'extract':
                task = extract_task(repo, story_id)
                return extract_result(repo, story_id, task['task_fingerprint'],
                                      answer(task, 'Марта Ковальчук', 'Марта Ковальчук помітила це першою'),
                                      ExternalOrigin(client='Codex'))
            task = memory_task(repo, story_id)
            for _ in range(task['remaining']):
                scene = repo.get_scene(task['scene_id'])
                context = manual_memory_context(repo, scene.id, scene.revision)
                journal = MemoryJournal(schema_version=3, source_prose_ids=list(context.sources))
                save_memory_journal(repo, scene.id, journal, scene.revision, context)
                task = memory_task(repo, story_id)
            return task

        @app.post('/test-route-failed')
        def test_route_failed():
            """ONBOARDING-ROUTE: a story whose route was not applied (the kept reason), while the route itself is whole now."""
            story = repo.create_story(StoryCreate(title='Без типових моделей'))
            repo.onboarding('failure_set', story_id=story.id, reason='Пресет типової дороги не знайдено')
            return {'story_id': story.id}

        uvicorn.run(app, host='127.0.0.1', port=port, log_level='warning')


if __name__ == '__main__':
    main()
