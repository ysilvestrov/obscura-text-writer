"""ONBOARDING-WIZARD-S15 (spec 2026-12-05 part 2 §4): «Open in Claude». The server prepares the work — the chat search
session over a range, or the chat memory limit with the scene casts — and opens Claude Desktop through the system with a
fixed request that names only the book, its id and the stage; which scenes and in what order, Obscura gives the chat.

The request is the template of the interface language from `resources/claude_queries.json`; the page never builds it, so a
browser «Open Claude?» prompt never shows and no page text reaches the link."""
import json
import os
import sys
from functools import lru_cache
from importlib import resources
from urllib.parse import quote

ACTIONS = ('extract', 'memory', 'rest_extract', 'rest_memory')
LINK = 'claude://claude.ai/new?q='
TITLE_LIMIT = 120  # Cyrillic grows sixfold in the link; a long title must not push the request off its end
ASSOCF_IS_PROTOCOL = 0x1000
ASSOCSTR_FRIENDLYAPPNAME = 4
NO_REST = 'Після перших розділів у книзі немає сцен'
CLAUDE_MISSING = 'Claude Desktop не знайдено: встановіть його з claude.ai/download або скопіюйте запит'
CLAUDE_OPEN_OWNER_ONLY = 'Відкрити Claude може лише автор в Obscura'
CHAT_MEMORY_OBSCURA = ("Твір у режимі «пише Obscura»: щоб пам'ять будував Claude, виберіть у налаштуваннях твору "
                       "режим «пише чат» або «Пишу сам»")


@lru_cache(maxsize=1)
def _templates() -> dict:
    return json.loads(resources.files(__package__).joinpath('resources/claude_queries.json').read_text(encoding='utf-8'))


def _stage(action: str) -> str:
    return 'character_extract' if action.endswith('extract') else 'memory'


def query(story, action: str, locale: str) -> str:
    """The request for Claude: the template of the stage in `locale` (uk otherwise), with the capped title and the id."""
    title = story.title if len(story.title) <= TITLE_LIMIT else story.title[:TITLE_LIMIT - 1] + '…'
    templates = _templates()
    return templates.get(locale, templates['uk'])[_stage(action)].format(title=title, story_id=story.id)


def link(text: str) -> str:
    return LINK + quote(text, safe='')


def _assoc_query(scheme: str) -> int:
    """`AssocQueryStringW` for the app that handles `scheme://`: 0 when one is registered (Claude from the Store too)."""
    import ctypes
    from ctypes import wintypes
    size = wintypes.DWORD(260)
    buffer = ctypes.create_unicode_buffer(260)
    result = ctypes.windll.shlwapi.AssocQueryStringW(ASSOCF_IS_PROTOCOL, ASSOCSTR_FRIENDLYAPPNAME, scheme, None, buffer,
                                                     ctypes.byref(size))
    return result & 0xFFFFFFFF


def claude_registered(assoc=None, platform: str | None = None) -> bool:
    """Claude Desktop handles `claude://` links on this Windows; other systems are not supported for opening."""
    if (platform or sys.platform) != 'win32':
        return False
    try:
        return (assoc or _assoc_query)('claude') == 0
    except OSError:
        return False


def open_link(url: str) -> None:
    os.startfile(url)  # noqa: S606 — a claude:// link built from a fixed template on the server


def _ranges(repo, story_id: str):
    from .first_scenes import first_scenes
    view = repo.context_view(story_id)
    scenes = sorted((s for s in view.list_scenes(story_id) if not s.trashed_at), key=lambda s: s.position)
    chosen = first_scenes(view)
    rest = [scene.id for scene in scenes if scene.id not in set(chosen)]
    return view, chosen, rest


def prepare(repo, story_id: str, action: str, restart: bool = False) -> dict:
    """Open or continue the chat search over the first chapters or the rest (`session`), or set the memory limit to the last
    first chapter or the end of the book, filling the scene casts (`limit`)."""
    from ..application.chat_extract import open_session
    from ..application.chat_memory import load_limit, set_limit
    from ..characters.extract_plan import DEFAULT_GROUP_WORDS, extract_plan
    from .wizard import NO_SCENES
    view, chosen, rest = _ranges(repo, story_id)
    if not chosen:
        raise ValueError(NO_SCENES)
    if action.startswith('rest_') and not rest:
        raise ValueError(NO_REST)
    if _stage(action) == 'character_extract':
        span = (chosen[0], chosen[-1]) if action == 'extract' else (rest[0], rest[-1])
        plan = extract_plan(repo, story_id, DEFAULT_GROUP_WORDS, view, span, executor='chat')
        if not plan['ready']:
            raise ValueError(plan['reason'])
        return {'session': open_session(repo, story_id, from_scene_id=span[0], until_scene_id=span[1],
                                        plan_fingerprint=plan['plan_fingerprint'], restart=restart)}
    if repo.get_story(story_id).writing_mode == 'obscura':  # the bridge refuses the chat's memory tasks in this mode
        raise ValueError(CHAT_MEMORY_OBSCURA)
    until = chosen[-1] if action == 'memory' else None
    return {'limit': set_limit(repo, story_id, until, load_limit(repo, story_id).revision)}
