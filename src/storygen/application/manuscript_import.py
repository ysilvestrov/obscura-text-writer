"""MANUSCRIPT-IMPORT: the preview of an author's manuscript (spec §4.1–4.2, §3.5) and the file kept between preview and import.

The preview never creates a book: it reads the file, proposes chapters, parts and scenes and keeps the file in
`<data_dir>/manuscript-import/{import_id}.<ext>` (with the original name in `{import_id}.name`) until the import, a cancel or
24 hours pass. Backups and fsck skip the folder (`NOT_DATA`). The settings of the latest preview are kept in `{import_id}.settings.json`:
the import re-parses the file with them and compares the fingerprint.
"""
import hashlib
import json
import logging
import os
import re
import threading
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import model_validator, BaseModel, ConfigDict, Field

from .. import build_edition
from ..book.structure import MAX_PARTS, MAX_TITLE
from ..domain import ContentRating, ManuscriptImportOrigin, RevisionConflict, StoryCreate, new_id
from ..publication.docx_text import serialize
from ..providers.models import ProviderSettings, RoleSettings
from ..publication.manuscript_read import ManuscriptError, read_manuscript
from ..publication.manuscript_structure import ParseSettings, ProposedScene, detect, words
from ..storage.integrity import MANUSCRIPT_IMPORT_DIR

logger = logging.getLogger(__name__)
TEMP_DIR = MANUSCRIPT_IMPORT_DIR
TEMP_TTL = timedelta(hours=24)
# An import claims the kept file by renaming it to `{import_id}.<ext>.applying` (a second submit of the same import is a
# conflict); a claim older than this is left over from a crash mid-import and is swept.
CLAIM_SUFFIX = '.applying'
CLAIM_TTL = timedelta(minutes=10)
MAX_FILE = 20 * 1024 * 1024  # every format; the DOCX reader adds its own unpacked-size limit
MAX_PARAGRAPHS = 2000
HEAD_CHARS = 160
EXTENSIONS = ('docx', 'md', 'txt')
NOT_FOUND = 'Імпорт не знайдено'
# §3.5: the upper bound of the previous memory and the settings of a memory request is this share of the role's
# `max_input_chars` (the same 1/8 the pipeline reserves for the series' future-books block, `context.py`: `max_input_chars//8`).
RESERVE_SHARE = 8
# Windows refuses to delete or rename a file somebody reads: a cancel during a paragraph read would fail and leave the
# manuscript behind. Reads of the kept files, their removal and the claim take turns.
_KEPT_FILES = threading.Lock()
_IMPORT_ID = re.compile('[0-9a-f]{32}')
SETTINGS_SUFFIX = '.settings.json'


class ManuscriptTooLarge(ValueError):
    def __init__(self):
        super().__init__(f'Файл має бути до {MAX_FILE / (1024 * 1024):g} MiB')


def default_memory_role() -> RoleSettings:
    """The memory role the preview measures against when no book exists yet: what an unconfigured stage uses in chat
    (`chat_stages.chat_role_settings`: 131 072 context tokens, 8 192 output tokens) with the default 80 000-character input limit."""
    from .chat_stages import CHAT_CONTEXT_TOKENS, CHAT_MAX_OUTPUT_TOKENS
    return RoleSettings(provider=ProviderSettings(model='external-chat'), memory_mode='evidence_delta',
                        context_tokens=CHAT_CONTEXT_TOKENS, max_output_tokens=CHAT_MAX_OUTPUT_TOKENS)


def memory_fits(repo, role: RoleSettings | None = None, *, language: str = 'uk', system: str | None = None, wire: int = 5):
    """`fits(text)` for `detect` and the memory-build preview: does the memory request of a scene with this prose stay within
    the memory role's limits.

    The request is the one the memory stage builds for a first scene (`memory_build.prose_memory_request`: the memory
    prompt, the empty catalog, the prose once as numbered fragments) plus a reserve of `max_input_chars // 8` characters for
    the previous memory. It must pass both checks `context._finish_context` applies before `ContextOverflow`:
    `max_input_chars` and the token budget (`context_tokens - max_output_tokens`), tokens by the existing `token_estimate`."""
    from ..generation.memory_build import prose_memory_request
    from ..providers.requests import generation_request
    from ..token_budget.service import token_estimate
    role = role or default_memory_role()
    budget = role.context_tokens - role.max_output_tokens
    filler = 'а' * (role.max_input_chars // RESERVE_SHARE)

    def fits(text: str) -> bool:
        prompt, user, fragments = prose_memory_request(role, text, language=language, system=system, wire=wire)
        user = user + '\n\n' + filler
        if len(prompt) + len(user) > role.max_input_chars:
            return False
        request = generation_request('memory', role, prompt, user, fragments)
        provider = role.provider
        return token_estimate(repo, provider.provider, provider.base_url, request)['input_tokens'] <= budget
    return fits


@dataclass(frozen=True)
class ManuscriptPreview:
    import_id: str
    fingerprint: str
    file_name: str
    title_suggestion: str | None
    chapter_source: str
    scenes: list[ProposedScene]
    parts: list[dict]
    front_matter: list[int]
    dropped: list[dict]
    warnings: list[str]
    tracked_changes: int
    edition: dict


def _checked(import_id) -> str:
    if not isinstance(import_id, str) or not _IMPORT_ID.fullmatch(import_id):
        raise KeyError(NOT_FOUND)
    return import_id


def _folder(repo):
    return repo.files.resolve(TEMP_DIR)


def _files(repo, import_id):
    folder = _folder(repo)
    if not folder.is_dir():
        return []
    return [path for path in folder.glob(f'{import_id}.*')]


def _stored(repo, import_id: str):
    import_id = _checked(import_id)
    stored = next((path for path in _files(repo, import_id) if path.suffix[1:] in EXTENSIONS), None)
    if stored is None:
        raise KeyError(NOT_FOUND)
    return stored


def load(repo, import_id: str) -> tuple[bytes, str]:
    """(content, original file name) of a kept manuscript; KeyError for an unknown, malformed or expired id."""
    with _KEPT_FILES:
        stored = _stored(repo, import_id)
        try:
            content = stored.read_bytes()
        except OSError:
            raise KeyError(NOT_FOUND) from None
        name = stored.with_suffix('.name')
        try:
            file_name = name.read_text(encoding='utf-8') or stored.name
        except (OSError, UnicodeError):
            file_name = stored.name
    return content, file_name


def discard(repo, import_id: str) -> None:
    with _KEPT_FILES:
        for path in _files(repo, _checked(import_id)):
            path.unlink(missing_ok=True)


def sweep_temp(repo, *, now: datetime | None = None) -> int:
    """Delete manuscript files older than 24 hours; runs on every preview and at server start."""
    folder = _folder(repo)
    if not folder.is_dir():
        return 0
    moment = (now or datetime.now(timezone.utc)).timestamp()
    removed = 0
    for path in folder.iterdir():
        claim = path.suffix == CLAIM_SUFFIX
        limit = moment - (CLAIM_TTL if claim else TEMP_TTL).total_seconds()
        try:
            if path.is_file() and path.stat().st_mtime < limit:
                path.unlink()
                removed += claim or path.suffix[1:] in EXTENSIONS  # the name and settings files belong to their manuscript
        except OSError:
            continue
    return removed


def _fingerprint(content: bytes, settings: ParseSettings) -> str:
    canonical = json.dumps(asdict(settings), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(hashlib.sha256(content).digest() + canonical.encode('utf-8')).hexdigest()


def _edition(repo) -> dict:
    """What the edition lets this import do; a free trial (LONG-PROSE-TRIAL) allows parts, a trial series a series."""
    from ..storage.long_prose_trial import trial_state
    long_prose = build_edition.current().long_prose
    state = trial_state(repo)
    series_trial = state['state'] == 'used' and state['kind'] == 'series'
    # A series trial keeps parts for the books imported into it; apply refuses parts outside that series.
    return {'parts_allowed': long_prose or state['state'] == 'available' or series_trial,
            'series_allowed': long_prose or series_trial, 'trial': state}


def effective_settings(settings: ParseSettings, repo=None) -> ParseSettings:
    """The edition decides whether parts exist; the request cannot widen it."""
    allowed = build_edition.current().long_prose or (repo is not None and _edition(repo)['parts_allowed'])
    return replace(settings, parts_allowed=settings.parts_allowed and allowed)


def preview(repo, content: bytes, file_name: str, settings: ParseSettings, import_id: str | None = None, *,
            now: datetime | None = None, role: RoleSettings | None = None) -> ManuscriptPreview:
    """With `import_id` the kept file is parsed again and `content` is ignored."""
    sweep_temp(repo, now=now)
    if import_id is not None:
        content, file_name = load(repo, import_id)
    elif len(content) > MAX_FILE:
        raise ManuscriptTooLarge()
    else:  # as in `origin_file_name`: an uploaded name may carry lone surrogates that UTF-8 (and JSON) cannot hold
        file_name = file_name.encode('utf-8', 'ignore').decode('utf-8')
    settings = effective_settings(settings, repo)
    manuscript = read_manuscript(content, file_name)  # raises ManuscriptError before anything is kept
    structure = detect(manuscript.paragraphs, settings, fits=memory_fits(repo, role))
    if import_id is None:
        import_id = new_id()
        extension = file_name.rsplit('.', 1)[-1].lower()
        repo.files.write(f'{TEMP_DIR}/{import_id}.{extension}', content)
        repo.files.write(f'{TEMP_DIR}/{import_id}.name', file_name.encode('utf-8'))
    # The import re-parses the file with the settings of the latest preview: its body names only the fingerprint.
    repo.files.write(f'{TEMP_DIR}/{import_id}{SETTINGS_SUFFIX}', json.dumps(asdict(settings), ensure_ascii=False).encode('utf-8'))
    edition = _edition(repo)
    warnings = list(structure.warnings) + list(manuscript.warnings)
    if len(structure.scenes) > MAX_SCENES:
        warnings.append(TOO_MANY_PROPOSED.format(count=len(structure.scenes), limit=MAX_SCENES))
    return ManuscriptPreview(
        import_id=import_id, fingerprint=_fingerprint(content, settings), file_name=file_name,
        title_suggestion=structure.title_suggestion, chapter_source=structure.chapter_source,
        scenes=list(structure.scenes),
        parts=[{'index': position, 'paragraph': index, 'title': name} for position, (index, name) in enumerate(structure.parts)],
        front_matter=list(structure.front_matter),
        dropped=[{'index': index, 'text': text, 'reason': reason} for index, text, reason in structure.dropped],
        warnings=warnings, tracked_changes=manuscript.tracked_changes,
        edition=edition)


def paragraphs(repo, import_id: str, start: int, end: int) -> list[dict]:
    """Short descriptions of the paragraphs with index in [start, end] (inclusive, like scene ranges), at most 2 000.

    `role` is the paragraph's place in the structure of the latest preview (`manuscript_structure.ROLES`);
    `boundary_allowed` marks the indices the import accepts as a scene start: prose, and front matter, which is a valid
    start only with `include_front_matter`."""
    content, file_name = load(repo, import_id)
    if start < 0 or end < start:
        raise ValueError('Некоректний діапазон абзаців')
    manuscript = read_manuscript(content, file_name)
    structure = detect(manuscript.paragraphs, _stored_settings(repo, import_id))  # as the import validates boundaries
    return [{'index': p.index, 'text_head': p.text[:HEAD_CHARS], 'words': words(p.text), 'heading_level': p.heading_level,
             'after_break': p.after_break, 'role': structure.roles[p.index],
             'boundary_allowed': structure.roles[p.index] in ('prose', 'front_matter')}
            for p in manuscript.paragraphs[start:min(end + 1, start + MAX_PARAGRAPHS)]]


# --- Import: a new book from the previewed manuscript (spec §4.1–4.3) ---

STALE_PREVIEW = 'Перегляд рукопису застарів: перегляньте файл ще раз'
NO_SCENES = 'Додайте хоча б одну сцену'
BAD_BOUNDARY = 'Межа сцени має стояти на початку абзацу тексту рукопису'
UNSORTED = 'Початки сцен мають іти за зростанням'
FIRST_SCENE = 'Перша сцена має починатися з першого абзацу тексту'
UNKNOWN_PART = 'Сцена посилається на невідому частину'
PARTS_ORDER = 'Частини сцен мають іти в порядку книги'
DUPLICATE_PART = 'Номери частин мають бути унікальними'
NO_START_SNAPSHOT = 'Знімок початку серії не створено: пам’ять попередньої книги ще не побудовано'
ORIGIN_NAME_LIMIT = 255
ORIGIN_NAME_FALLBACK = 'manuscript'
APPLYING = 'Цей імпорт уже виконується або виконаний'
MAX_SCENES = 500
TOO_MANY_SCENES = 'Забагато сцен: до {limit} за один імпорт'
TOO_MANY_PROPOSED = 'Перегляд пропонує сцен: {count}, а за один імпорт можна до {limit}: об’єднайте сцени або розділіть рукопис на кілька файлів'
STORY_MIN_WORDS = 5000  # StoryCreate.target_words lower bound


class ManuscriptApplyScene(BaseModel):
    model_config = ConfigDict(extra='forbid')
    start: int
    title: str = Field(min_length=1, max_length=200)
    part_index: int | None = None


class ManuscriptApplyPart(BaseModel):
    model_config = ConfigDict(extra='forbid')
    index: int = Field(ge=0)
    title: str = Field(default='', max_length=MAX_TITLE)


class ManuscriptApplySeries(BaseModel):
    model_config = ConfigDict(extra='forbid')
    series_id: str = Field(min_length=1, max_length=64)
    number: int = Field(ge=1, le=1000000)  # the bound of Story.series_number


class ManuscriptApply(BaseModel):
    model_config = ConfigDict(extra='forbid')
    fingerprint: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    language: Literal['uk', 'en'] = 'uk'
    content_rating: ContentRating | None = None
    scenes: list[ManuscriptApplyScene] = Field(default_factory=list, max_length=20000)
    parts: list[ManuscriptApplyPart] = Field(default_factory=list, max_length=MAX_PARTS)
    include_front_matter: bool = False
    series: ManuscriptApplySeries | None = None
    trial: bool = False  # LONG-PROSE-TRIAL: the new book becomes the one trial (an edition without long prose only)

    @model_validator(mode='after')
    def trial_alone(self):
        if self.trial and self.series is not None:
            from ..book.guard import TRIAL_BOOK_ALONE
            raise ValueError(TRIAL_BOOK_ALONE)
        return self


def origin_file_name(file_name: str) -> str:
    """The name kept in `ManuscriptImportOrigin`: the base name only, without unencodable surrogates, at most 255 chars."""
    name = re.split(r'[\\/]', file_name or '')[-1]
    name = name.encode('utf-8', 'ignore').decode('utf-8').strip()
    return name[:ORIGIN_NAME_LIMIT] or ORIGIN_NAME_FALLBACK


def _stored_settings(repo, import_id: str) -> ParseSettings:
    try:
        with _KEPT_FILES:
            stored = repo.files.resolve(f'{TEMP_DIR}/{import_id}{SETTINGS_SUFFIX}').read_text(encoding='utf-8')
        data = json.loads(stored)
        return ParseSettings(**{key: tuple(value) if isinstance(value, list) else value for key, value in data.items()})
    except (OSError, ValueError, TypeError):
        raise RevisionConflict(STALE_PREVIEW) from None


def _scene_ranges(body: ManuscriptApply, allowed: list[int]) -> list[list[int]]:
    """Paragraph indices of every scene: boundaries are prose paragraphs from `detect` (§8: never inside a paragraph and
    never text from the client); every included paragraph lands in exactly one scene, so nothing is dropped."""
    starts = [scene.start for scene in body.scenes]
    if not starts:
        raise ValueError(NO_SCENES)
    positions = {index: position for position, index in enumerate(allowed)}
    if any(start not in positions for start in starts):
        raise ValueError(BAD_BOUNDARY)
    if any(later <= earlier for earlier, later in zip(starts, starts[1:])):
        raise ValueError(UNSORTED)
    if starts[0] != allowed[0]:
        raise ValueError(FIRST_SCENE)
    cuts = [positions[start] for start in starts] + [len(allowed)]
    return [allowed[cuts[k]:cuts[k + 1]] for k in range(len(starts))]


def _check_parts(body: ManuscriptApply) -> dict[int, str]:
    titles = {part.index: part.title for part in body.parts}
    if len(titles) != len(body.parts):
        raise ValueError(DUPLICATE_PART)
    used = [scene.part_index for scene in body.scenes if scene.part_index is not None]
    if any(index not in titles for index in used):
        raise ValueError(UNKNOWN_PART)
    if any(later < earlier for earlier, later in zip(used, used[1:])):
        raise ValueError(PARTS_ORDER)
    return titles


def _require_import_edition(repo, body) -> bool:
    """Parts and a series need long prose; without it a series import goes only into the trial series and parts need
    the trial flag with the trial free (LONG-PROSE-TRIAL). True when the new book claims the trial."""
    from ..book import guard
    from ..book.guard import TRIAL_USED, require_long_prose
    from ..storage.long_prose_trial import trial
    if build_edition.current().long_prose:
        return False
    parts = bool(body.parts) or any(scene.part_index is not None for scene in body.scenes)
    if body.series is not None:
        if not guard.series_long_prose(repo, body.series.series_id):
            require_long_prose()
        return False
    if body.trial:
        if trial(repo) is not None:
            raise ValueError(TRIAL_USED)
        return True
    if parts:
        require_long_prose()
    return False


def apply_import(repo, import_id: str, body) -> dict:
    """Create a new book from the kept manuscript: {story_id, scene_ids, warnings}. The file is parsed again with the
    settings of the latest preview; a fingerprint from an older preview is a conflict. The temp file is removed only
    after the book exists, so a refused import can be retried."""
    from ..book.guard import require_long_prose
    from ..storage.manuscript_store import ManuscriptSceneData, publish_manuscript
    body = ManuscriptApply.model_validate(body)
    if len(body.scenes) > MAX_SCENES:
        raise ValueError(TOO_MANY_SCENES.format(limit=MAX_SCENES))
    trial = _require_import_edition(repo, body)  # §4.2: before any file or database write
    if any(path.suffix == CLAIM_SUFFIX for path in _files(repo, _checked(import_id))):
        raise RevisionConflict(APPLYING)
    content, file_name = load(repo, import_id)
    settings = _stored_settings(repo, import_id)
    if _fingerprint(content, settings) != body.fingerprint:
        raise RevisionConflict(STALE_PREVIEW)
    manuscript = read_manuscript(content, file_name).paragraphs
    structure = detect(manuscript, settings)  # boundaries need only the prose indices; they do not depend on `fits`
    allowed = sorted(set(structure.prose_indices) | (set(structure.front_matter) if body.include_front_matter else set()))
    if not allowed:
        raise ValueError(NO_SCENES)
    ranges = _scene_ranges(body, allowed)
    part_titles = _check_parts(body)
    content_format = 'plain' if file_name.rsplit('.', 1)[-1].lower() == 'txt' else 'markdown'
    scenes = []
    for scene, indices in zip(body.scenes, ranges):
        chosen = [manuscript[index] for index in indices]
        text = serialize([p.runs for p in chosen], content_format).text
        part_title = part_titles[scene.part_index] if scene.part_index is not None else None
        # A scene of punctuation only has no words, yet a scene needs a target of at least one word.
        scenes.append(ManuscriptSceneData(scene.title, text, content_format, part_title,
                                          max(1, sum(words(p.text) for p in chosen)), scene.part_index))
    from ..onboarding.route import NOT_APPLIED, apply_route, creation_mode
    story = StoryCreate(title=body.title, language=body.language, content_rating=body.content_rating,
                        target_words=max(STORY_MIN_WORDS, sum(item.target_words for item in scenes)),
                        writing_mode=creation_mode(repo, None))
    origin = ManuscriptImportOrigin(file_name=origin_file_name(file_name), file_sha256=hashlib.sha256(content).hexdigest(),
                                    imported_at=datetime.now(timezone.utc))
    series = (body.series.series_id, body.series.number) if body.series else None
    structured = any(scene.part_index is not None for scene in body.scenes)
    claimed = _claim(repo, import_id)
    try:
        created, created_scenes = publish_manuscript(repo, story, scenes, origin, structured, series=series, trial=trial)
    except BaseException:
        _release(claimed)  # nothing was created: the author can retry the same import
        raise
    warnings = _series_start(repo, created) if series is not None else []
    failed = apply_route(repo, created.id)
    if failed is not None:
        warnings.append(NOT_APPLIED.format(reason=failed))
    try:
        discard(repo, import_id)
    except OSError:  # the book exists; a leftover claim is swept later and only refuses a repeat of this import
        logger.exception('Не вдалося прибрати тимчасовий файл імпорту рукопису')
    return {'story_id': created.id, 'scene_ids': [scene.id for scene in created_scenes], 'warnings': warnings}


def _claim(repo, import_id: str):
    """Rename the kept file to its claim; a concurrent submit of the same import loses the rename and gets a conflict."""
    try:
        with _KEPT_FILES:
            stored = _stored(repo, import_id)
            claimed = stored.with_name(stored.name + CLAIM_SUFFIX)
            os.rename(stored, claimed)
            os.utime(claimed)  # the claim's age, for sweep_temp
    except (KeyError, OSError):
        raise RevisionConflict(APPLYING) from None
    return stored, claimed


def _release(claimed) -> None:
    stored, claim = claimed
    try:
        os.rename(claim, stored)
    except OSError:
        logger.exception('Не вдалося повернути тимчасовий файл імпорту рукопису')


def _series_start(repo, story) -> list[str]:
    """The start snapshot, taken as entering a series takes it (`set_story_series`): only after the book is committed.
    Without the previous book's memory there is no snapshot; the author takes it later (the series refresh action).
    The book exists already, so any failure here is a warning, never a failed import."""
    from ..book.series import snapshot_sources
    from ..storage import series as series_store
    try:
        if not snapshot_sources(repo.list_stories(include_trashed=True), story):
            return []  # the first book of a series has nothing to start from
        series_store.take_snapshot_if_ready(repo, story.id)
        return [] if repo.get_story(story.id).series_start_version_id else [NO_START_SNAPSHOT]
    except Exception:
        logger.exception('Не вдалося зробити знімок початку серії для імпортованої книги')
        return [NO_START_SNAPSHOT]
