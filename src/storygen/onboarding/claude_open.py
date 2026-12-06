"""ONBOARDING-WIZARD-S15 (spec 2026-12-05 part 2 §4): «Open in Claude». The server prepares the work — the chat search
session over a range, or the chat memory limit with the scene casts — and opens Claude Desktop through the system with a
fixed request that names only the book, its id and the stage; which scenes and in what order, Obscura gives the chat.

The request is the template of the interface language from `resources/claude_queries.json`; the page never builds it, so a
browser «Open Claude?» prompt never shows and no page text reaches the link."""
import json
from functools import lru_cache
from importlib import resources
from urllib.parse import quote

from . import chat_open
from .chat_open import NO_REST as NO_REST
from .chat_protocol import open_link as open_link, registered

LINK = 'claude://claude.ai/new?q='
TITLE_LIMIT = 120  # Cyrillic grows sixfold in the link; a long title must not push the request off its end
CLAUDE_MISSING = 'Claude Desktop не знайдено: встановіть його з claude.ai/download або скопіюйте запит'
CLAUDE_OPEN_OWNER_ONLY = 'Відкрити Claude може лише автор в Obscura'
CHAT_MEMORY_OBSCURA = ("Твір у режимі «пише Obscura»: щоб пам'ять будував Claude, виберіть у налаштуваннях твору "
                       "режим «пише чат» або «Пишу сам»")


@lru_cache(maxsize=1)
def _templates() -> dict:
    return json.loads(resources.files(__package__).joinpath('resources/claude_queries.json').read_text(encoding='utf-8'))


def query(story, action: str, locale: str) -> str:
    """The request for Claude: the template of the stage in `locale` (uk otherwise), with the capped title and the id."""
    title = story.title if len(story.title) <= TITLE_LIMIT else story.title[:TITLE_LIMIT - 1] + '…'
    templates = _templates()
    return templates.get(locale, templates['uk'])[chat_open.stage(action)].format(title=title, story_id=story.id)


def link(text: str) -> str:
    return LINK + quote(text, safe='')


def claude_registered(assoc=None, platform: str | None = None) -> bool:
    return registered('claude', assoc, platform)


def prepare(repo, story_id: str, action: str, restart: bool = False) -> dict:
    return chat_open.prepare(repo, story_id, action, restart, memory_mode_error=CHAT_MEMORY_OBSCURA)
