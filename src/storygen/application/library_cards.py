"""LIBRARY-CARDS: what the cards of the library list show. Read-only: nothing is stored, no model is called."""
import json
import logging
from dataclasses import dataclass

from ..storage import library_settings, publication_store
from ..storage.shared_snapshot import read_view

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CardFacts:
    """What the page shows at once, without reading prose."""
    cover_id: str | None = None
    published: bool = False


def _is_record(story_id: str, payload: str) -> bool:
    """The rule of library/service._record: a publication record is a JSON object."""
    try:
        return isinstance(json.loads(payload), dict)
    except ValueError:
        logger.warning('library_card unreadable publication record story_id=%s', story_id)
        return False


def card_facts(repo) -> dict[str, CardFacts]:
    """Facts by story id for every active story; one query per table, whatever the number of books."""
    covers = publication_store.cover_ids(repo)
    records = library_settings.story_payloads(repo)
    return {story.id: CardFacts(cover_id=covers.get(story.id),
                                published=story.id in records and _is_record(story.id, records[story.id]))
            for story in repo.list_stories()}


def _card(repo, story_id: str) -> dict:
    from ..generation.audit_run import book_pending
    from .statistics import story_totals
    with repo.db.connection() as db:
        db.execute('BEGIN')
        view = read_view(repo, db, story_id, publish=False)
    prose = [bool(scene.heads.get('prose')) for scene in view.list_scenes(story_id)]
    # An empty `book_pending` alone proves nothing: a book without prose has no links to check.
    return {'story_id': story_id, 'words': story_totals(view, story_id)['prose_words'],
            'complete': bool(prose) and all(prose), 'valid': any(prose) and not book_pending(view)}


def _trashed(repo, story_id: str) -> bool:
    try:
        repo.get_story(story_id)
    except KeyError:
        return True
    return False


def library_cards(repo) -> list[dict]:
    """Words and marks of every active story, newest first. A story that cannot be read answers `error` and the rest are
    counted; one moved to the trash meanwhile is left out."""
    cards = []
    for story in repo.list_stories():
        try:
            cards.append(_card(repo, story.id))
        except Exception:  # one damaged book must not hide the marks of the others
            if _trashed(repo, story.id):
                continue
            logger.exception('library_card failed story_id=%s', story.id)
            cards.append({'story_id': story.id, 'error': True})
    return cards
