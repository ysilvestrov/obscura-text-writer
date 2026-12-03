"""FACT-CHECK: rows of the check in app_settings, without a migration — name tags, the merged names, findings and the
coverage of a scene. Nothing else reads them: no request, staleness or validity depends on a row."""
import hashlib
import json
from collections.abc import Callable, Iterable

from ..domain import RevisionConflict, Story, now
from ..factcheck.models import FactCanon, FactCoverage, FactFinding, FactSide, FindingJudge, Tag
from .context_view import ContextView

TAGS, CANON, FINDING, COVERAGE = 'fact_tags:', 'fact_canon:', 'fact_finding:', 'fact_check:'
NO_FINDING = 'Знахідки немає'
BAD_THRESHOLD = 'Поріг довіри має бути цілим числом від 1 до 99'


def _sha(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode('utf-8')).hexdigest()


def version_key(claim_id: str, text: str) -> str:
    return _sha(claim_id, text)


def finding_key(scene_id: str, own: FactSide, source: str, book: FactSide) -> str:
    """Texts and quotes, not claim ids: a dismissal survives a rebuilt memory with the same facts."""
    return _sha(scene_id, own.text, own.quote, source, book.text, book.quote)


def rows(db, prefix: str) -> list[tuple[str, str]]:
    """(key, payload) of every row under the prefix, which ends with ':'."""
    return db.execute('SELECT key,payload FROM app_settings WHERE key>=? AND key<? ORDER BY key', (prefix, prefix[:-1] + ';')).fetchall()


def _read(db, key: str) -> str | None:
    row = db.execute('SELECT payload FROM app_settings WHERE key=?', (key,)).fetchone()
    return row[0] if row else None


def _write(db, key: str, payload: str) -> None:
    db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', (key, payload))


def load_tags(repo, story_id: str, keys: Iterable[str], model: str, prompt_id: str) -> dict[str, Tag]:
    """Tags of the records made by this model with this prompt."""
    wanted, prefix, out = set(keys), TAGS + story_id + ':', {}
    with repo.db.connection() as db:
        found = rows(db, prefix)
    for key, payload in found:
        if (record := key[len(prefix):]) in wanted:
            data = json.loads(payload)
            if (data['model'], data['prompt_id']) == (model, prompt_id):
                out[record] = Tag(tuple(data['entities']), data['category'])
    return out


def save_tags(repo, story_id: str, tags: dict[str, Tag], model: str, prompt_id: str) -> None:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._active_story(db, story_id)
        for record, tag in tags.items():
            _write(db, f'{TAGS}{story_id}:{record}', json.dumps({
                'entities': list(tag.entities), 'category': tag.category, 'model': model, 'prompt_id': prompt_id}, ensure_ascii=False))


def load_canon(repo, story_id: str) -> FactCanon | None:
    with repo.db.connection() as db:
        payload = _read(db, CANON + story_id)
    return FactCanon.model_validate_json(payload) if payload else None


def save_canon(repo, story_id: str, canon: FactCanon) -> None:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._active_story(db, story_id)
        _write(db, CANON + story_id, canon.model_dump_json())


def load_findings(repo, story_id: str, keys: Iterable[str] | None = None) -> dict[str, FactFinding]:
    prefix = FINDING + story_id + ':'
    with repo.db.connection() as db:
        if keys is None:
            found = rows(db, prefix)
        else:
            found = [(prefix + key, payload) for key in keys if (payload := _read(db, prefix + key))]
    return {key[len(prefix):]: FactFinding.model_validate_json(payload) for key, payload in found}


def load_coverage(repo, story_id: str, scene_id: str | None = None) -> dict[str, FactCoverage]:
    prefix = COVERAGE + story_id + ':'
    with repo.db.connection() as db:
        if scene_id is None:
            found = rows(db, prefix)
        else:
            payload = _read(db, prefix + scene_id)
            found = [(prefix + scene_id, payload)] if payload else []
    return {key[len(prefix):]: FactCoverage.model_validate_json(payload) for key, payload in found}


def publish_scene(repo, coverage: FactCoverage, findings: dict[str, FactFinding], still: Callable[[ContextView], bool] | None = None) -> bool:
    """The result of one scene in one transaction. The author's dismissal comes from the base, so one made while the run
    was working survives; so does a judge decision the run has no newer one for. False, with nothing written, when the
    scene is foreign or in the trash, or `still` says that its material is not the checked one."""
    story_id = coverage.story_id
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._active_story(db, story_id)
        view = ContextView(repo, db, story_id)
        scene = view.scenes.get(coverage.scene_id)
        if scene is None or scene.trashed_at or (still is not None and not still(view)):
            return False
        for key, item in findings.items():
            row = f'{FINDING}{story_id}:{key}'
            payload = _read(db, row)
            if payload:
                old = FactFinding.model_validate_json(payload)
                item = item.model_copy(update={'dismissed_at': old.dismissed_at, 'judge': item.judge or old.judge})
            _write(db, row, item.model_dump_json())
        _write(db, f'{COVERAGE}{story_id}:{coverage.scene_id}', coverage.model_dump_json())
        return True


def _change(db, story_id: str, key: str, **update) -> FactFinding:
    row = f'{FINDING}{story_id}:{key}'
    payload = _read(db, row)
    if payload is None:
        raise ValueError(NO_FINDING)
    item = FactFinding.model_validate_json(payload).model_copy(update=update)
    _write(db, row, item.model_dump_json())
    return item


def set_judge(repo, story_id: str, decisions: dict[str, FindingJudge]) -> None:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._active_story(db, story_id)
        for key, decision in decisions.items():
            _change(db, story_id, key, judge=decision)


def set_dismissed(repo, story_id: str, key: str, dismissed: bool) -> FactFinding:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._active_story(db, story_id)
        return _change(db, story_id, key, dismissed_at=now() if dismissed else None)


def update_fact_threshold(repo, story_id: str, value: int, expected_revision: int) -> Story:
    """The trust threshold of the shown findings; it calls no model and invalidates nothing."""
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 99:
        raise ValueError(BAD_THRESHOLD)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story = repo._active_story(db, story_id)
        if story.revision != expected_revision:
            raise RevisionConflict('Твір уже змінено')
        if story.fact_threshold == value:
            return story
        story = story.model_copy(update={'fact_threshold': value, 'revision': story.revision + 1})
        repo._save_story(db, story)
        return story
