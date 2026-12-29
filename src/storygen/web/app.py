from importlib.resources import files
from jinja2 import pass_context
from .localization import request_locale, translate, diagnostic
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ..application.settings import AppSettings
from ..domain import RevisionConflict, StorageCorruption
from .bridge_marker import RUN_OWNER_ONLY, BridgeForbidden, author_only_path, from_bridge
from .routes_library import LIBRARY_OWNER_ONLY, library_write
from ..storage.repository import Repository
from ..book.lineage import lineage_scope
from ..generation.worker import RunCoordinator
from ..roles import ROLES, ROLE_LABEL_KEYS


def create_app(settings: AppSettings, *, gateway_factory=None,evaluator_factory=None) -> FastAPI:
    # BUILD-EDITION-001-S04: an invalid build edition marker stops the start before any data directory is touched.
    from .. import build_edition
    build_edition.current()
    @asynccontextmanager
    async def lifespan(app):
        # EDITOR-IMPORT-S10: kept import files older than 24 hours go at start; a failure only goes to the log.
        from ..application import editor_import
        try:
            editor_import.sweep_temp(app.state.repo)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('Не вдалося прибрати застарілі файли editor-import')
        from ..application import manuscript_import
        try:
            manuscript_import.sweep_temp(app.state.repo)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('Не вдалося прибрати застарілі файли manuscript-import')
        app.state.coordinator.start()
        try:
            yield
        finally:
            app.state.coordinator.stop()

    app=FastAPI(title="Obscura Text Writer",docs_url=None,redoc_url=None,lifespan=lifespan)
    load_dotenv(settings.env_file)
    app.state.settings=settings
    # DESKTOP-001: lets a second launch tell this process from any other program on the same port.
    from uuid import uuid4
    app.state.instance_id=uuid4().hex
    app.state.repo=Repository(settings.data_dir)
    app.state.gateway_factory=gateway_factory
    app.state.openrouter_client=None  # ONBOARDING-WIZARD: a factory of httpx.Client for OpenRouter (tests); None = real
    app.state.tariff_refresh_misses={}  # in-memory negative cache of failed catalog refreshes (billing/stale_refresh.py)
    from ..providers.client import build_openai_client
    app.state.catalog_client_factory=build_openai_client  # tests replace it
    app.state.coordinator=RunCoordinator(app.state.repo,gateway_factory,evaluator_factory)
    root=files("storygen.web")
    app.state.templates=Jinja2Templates(directory=str(root.joinpath("templates")))
    @pass_context
    def ui_translate(context, key, **params):
        return translate(key,request_locale(context['request']),**params)
    def app_links():
        # BUILD-EDITION-001-S07: read on every render; only non-empty addresses, in a fixed order.
        from .. import build_edition
        edition=build_edition.current()
        pairs=[('app.link.support',edition.support_url),('app.link.waitlist',edition.waitlist_url),('app.link.report',edition.report_url)]
        return [{'key':key,'url':url} for key,url in pairs if url]
    def long_prose():
        # SERIES-S07: the series screen and its link exist only in an edition with long prose.
        from .. import build_edition
        return build_edition.current().long_prose
    def series_screen():
        # LONG-PROSE-TRIAL-S07: without long prose the series screen stays while the trial is free or used on a series.
        from .. import build_edition
        if build_edition.current().long_prose:
            return True
        from ..storage.long_prose_trial import trial_state
        state=trial_state(app.state.repo)
        return state['state']=='available' or state['kind']=='series'
    def series_open(series_id):
        from ..book.guard import series_long_prose
        return series_long_prose(app.state.repo,series_id)
    def edition():
        # STORE-MCP-001 S07: the Store form preselects «the chat writes».
        from .. import build_edition
        return build_edition.current().edition
    def evaluator_available():
        # BUILD-EDITION-001-S11: the Store build renders no evaluator settings or preset checkbox.
        from .. import build_edition
        return build_edition.current().evaluator
    def app_window():
        # DESKTOP-001-S08: only the desktop window sends external links to the browser.
        return getattr(app.state,'app_window',None) is not None
    app.state.templates.env.globals.update(t=ui_translate,ui_locale=request_locale,app_links=app_links,long_prose=long_prose,series_screen=series_screen,series_open=series_open,edition=edition,evaluator_available=evaluator_available,app_window=app_window,roles=ROLES,role_label_keys=ROLE_LABEL_KEYS)
    app.mount("/static",StaticFiles(directory=str(root.joinpath("static"))),name="static")

    def error_response(request,detail,status_code):
        localized=diagnostic(detail,request_locale(request))
        return JSONResponse({'detail':localized,'detail_original':detail},status_code=status_code)

    @app.middleware("http")
    async def local_requests(request: Request,call_next):
        hostname=request.url.hostname
        if hostname not in {"127.0.0.1","localhost","::1"}:
            return error_response(request,"Дозволено лише локальний доступ",403)
        origin=request.headers.get("origin")
        if request.method not in {"GET","HEAD","OPTIONS"} and origin:
            parsed=urlparse(origin)
            if parsed.netloc!=request.headers.get("host") or parsed.scheme!=request.url.scheme:
                return error_response(request,"Запит з іншого сайту відхилено",403)
        if from_bridge(request) and author_only_path(request.method,request.url.path):
            return error_response(request,RUN_OWNER_ONLY,403)
        if from_bridge(request) and (request.url.path.startswith('/api/connect/') or request.url.path == '/api/connect/codex'):
            # STORE-MCP-001 S11: the chat may not connect, reconnect or restart Claude itself.
            from .routes_connect import CONNECT_OWNER_ONLY
            if request.url.path == '/api/connect/codex' or request.url.path.startswith('/api/connect/codex/'):
                from .routes_codex_connect import CONNECT_OWNER_ONLY
            return error_response(request,CONNECT_OWNER_ONLY,403)
        if from_bridge(request) and request.url.path.startswith('/api/onboarding/claude/'):
            # ONBOARDING-WIZARD-S15: the chat may not open Claude itself, as it may not connect it.
            from ..onboarding.claude_open import CLAUDE_OPEN_OWNER_ONLY
            return error_response(request,CLAUDE_OPEN_OWNER_ONLY,403)
        if from_bridge(request) and request.url.path == '/api/onboarding/codex/open':
            return error_response(request,'Відкрити Codex може лише автор в Obscura',403)
        if from_bridge(request) and library_write(request.method,request.url.path):
            # LIBRARY-PUBLISH: the chat may read the library state, but publishing, unpublishing and the address are the author's.
            return error_response(request,LIBRARY_OWNER_ONLY,403)
        from .long_prose_guard import blocked
        # PERF-001: lineage maps are memoised for this request only; the scope closes with the response.
        with lineage_scope():
            # BUILD-EDITION-001-S08: a structured book is read-only in an edition without long prose.
            refusal=await blocked(app,request)
            if refusal:
                return error_response(request,"Некоректні дані: "+refusal,400)
            response=await call_next(request)
        # Relative ES module imports must be refreshed together with the document.
        response.headers['Cache-Control']='no-store'
        return response

    @app.exception_handler(RevisionConflict)
    async def conflict(request,exc):
        return error_response(request,str(exc),409)

    @app.exception_handler(BridgeForbidden)
    async def bridge_forbidden(request,exc):
        return error_response(request,str(exc),403)

    @app.exception_handler(StorageCorruption)
    async def corrupt(request,exc):
        return error_response(request,str(exc),409)

    @app.exception_handler(KeyError)
    async def missing(request,exc):
        return error_response(request,"Матеріал не знайдено",404)

    @app.exception_handler(ValueError)
    async def invalid(request,exc):
        return error_response(request,"Некоректні дані: "+str(exc)[:500],400)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request,exc):
        fields=[]
        allowed={'provider','model','base_url','timeout','key_env','include_usage','response_mode','venice_include_system_prompt','venice_disable_thinking','local_disable_thinking','venice_reasoning_effort','openrouter_reasoning_effort','anthropic_effort','openai_reasoning_effort','context_tokens','max_output_tokens','max_input_chars','temperature'}
        for error in exc.errors():
            loc=error.get('loc',())
            if len(loc)>=3 and tuple(loc[:3])==('body','settings','classification'):
                path='.'.join(part for part in loc[3:] if isinstance(part,str) and part in allowed)
                fields.append(path or 'профіль')
        if fields:
            return error_response(request,'Профіль класифікатора: перевірте поля '+', '.join(dict.fromkeys(fields)),422)
        return error_response(request,'Перевірте формат і допустимі значення полів',422)

    from .routes_stories import router
    app.include_router(router)
    from .routes_connect import router as connect_router
    app.include_router(connect_router)
    from .routes_codex_connect import router as codex_connect_router
    app.include_router(codex_connect_router)
    from .routes_structure import router as structure_router
    app.include_router(structure_router)
    from .routes_series import router as series_router
    app.include_router(series_router)
    from .routes_long_prose_trial import router as long_prose_trial_router
    app.include_router(long_prose_trial_router)
    from .routes_timeline_summaries import router as timeline_summaries_router
    app.include_router(timeline_summaries_router)
    from .routes_locations import router as locations_router
    app.include_router(locations_router)
    from .routes_memory_merges import router as memory_merges_router
    app.include_router(memory_merges_router)
    from .routes_settings import router as settings_router
    app.include_router(settings_router)
    from .routes_rating import router as rating_router
    app.include_router(rating_router)
    from .routes_chat_extract import router as chat_extract_router
    app.include_router(chat_extract_router)
    from .routes_memory_entities import router as memory_entities_router
    app.include_router(memory_entities_router)
    from .routes_memory_facts import router as memory_facts_router
    app.include_router(memory_facts_router)
    from .routes_fact_check import router as fact_check_router
    app.include_router(fact_check_router)
    from .routes_literary import router as literary_router
    app.include_router(literary_router)
    from .routes_draft_chain import router as draft_chain_router
    app.include_router(draft_chain_router)
    from .routes_app_info import router as app_info_router
    app.include_router(app_info_router)
    from .routes_app_window import router as app_window_router
    app.include_router(app_window_router)
    from .routes_provider_keys import router as provider_keys_router
    app.include_router(provider_keys_router)
    from .routes_role_profiles import router as role_profiles_router
    app.include_router(role_profiles_router)
    from .routes_onboarding import router as onboarding_router
    app.include_router(onboarding_router)
    from .routes_characters import router as characters_router
    app.include_router(characters_router)
    from .routes_runs import router as runs_router
    from .routes_versions import router as versions_router
    app.include_router(runs_router)
    app.include_router(versions_router)
    from .routes_comments import router as comments_router
    app.include_router(comments_router)
    from .routes_rewrites import router as rewrites_router
    app.include_router(rewrites_router)
    from .routes_evaluation import router as evaluation_router
    app.include_router(evaluation_router)
    from .routes_exports import router as exports_router
    app.include_router(exports_router)
    from .routes_publication import router as publication_router
    app.include_router(publication_router)
    from .routes_editor_import import router as editor_import_router
    app.include_router(editor_import_router)
    from .routes_manuscript_import import router as manuscript_import_router
    app.include_router(manuscript_import_router)
    from .routes_budget import router as budget_router
    app.include_router(budget_router)
    from .routes_statistics import router as statistics_router
    app.include_router(statistics_router)
    from .routes_model_policy import router as model_policy_router
    app.include_router(model_policy_router)
    from .routes_library import router as library_router
    app.include_router(library_router)
    from .routes_link_fix import router as link_fix_router
    app.include_router(link_fix_router)
    return app
