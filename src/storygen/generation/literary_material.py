"""What the literary editor reads (LITERARY-EDITOR): the working text of a scene and why a scene is not reviewed."""
from dataclasses import dataclass
from typing import Literal

from ..authoring.literary_notes import paragraphs
from ..storage.literary_store import awaits_author
from ..memory.story_time import flashback_marked
from ..scene_plan_template import scene_time
from ..storage.outline import is_outline

OUTLINE = 'Чинна чернетка — конспект'
NO_TEXT = 'Сцена не має тексту'
PENDING = 'Спершу вирішіть пропозицію правок цієї сцени'
UNREADABLE = 'У тексті сцени є місце, через яке до нього не можна прив’язати коментарі, наприклад нерозривний пробіл на початку абзацу'

Head = Literal['draft', 'prose']
TIME = {'uk': {'both': '{start} — {end}', 'start': 'від {start}', 'end': 'до {end}', 'flashback': ' (спогад)'},
        'en': {'both': '{start} — {end}', 'start': 'from {start}', 'end': 'until {end}', 'flashback': ' (flashback)'}}


@dataclass(frozen=True)
class WorkingText:
    scene_id: str
    number: int  # 1-based, as in the interface
    title: str
    head: Head
    version_id: str
    content_format: str
    source: str
    time: str = ''  # when the scene happens by its plan; never a part of `source`


def _time(scene, language: str) -> str:
    """The author's own words about the time of the scene; '' without them, whatever the flashback flag says."""
    found = scene_time(scene.beats)
    if found is None:
        return ''
    start, end = found
    words = TIME[language]
    text = words['both' if start and end else 'start' if start else 'end'].format(start=start, end=end)
    return text + words['flashback'] if scene.flashback and not flashback_marked(scene.beats) else text


def _heads(view, scene) -> dict[Head, object]:
    refs = {head: view.get_version(scene.heads[head]) for head in ('draft', 'prose') if scene.heads.get(head)}
    return {head: ref for head, ref in refs.items() if ref.complete}


def _chosen(refs, source: Head | None) -> Head | None:
    """The head the author chose, else the later one; the prose on a tie."""
    if source is not None:
        return source if source in refs else None
    return max(refs, key=lambda head: (refs[head].created_at, head == 'prose')) if refs else None


def working_text(view, scene, source: Head | None = None) -> WorkingText | None:
    """A scene whose current draft is an outline gives its prose; None without a text to read."""
    refs = _heads(view, scene)
    head = _chosen(refs, source)
    if head == 'draft' and is_outline(refs[head]):
        head = 'prose' if source is None and 'prose' in refs else None
    if head is None:
        return None
    ref = refs[head]
    return WorkingText(scene.id, scene.position + 1, scene.title, head, ref.id, ref.content_format, view.read_text(ref.id),
                       _time(scene, view.peek_story(scene.story_id).language))


def skip_reason(repo, view, scene, source: Head | None = None) -> str | None:
    """Why the scene cannot be reviewed, or None."""
    refs = _heads(view, scene)
    head = _chosen(refs, source)
    if head is None:
        return NO_TEXT
    if head == 'draft' and is_outline(refs[head]):
        return OUTLINE
    if awaits_author(repo, scene):
        return PENDING
    try:
        paragraphs(view.read_text(refs[head].id), refs[head].content_format)
    except ValueError:  # the paid notes would have nowhere to go
        return UNREADABLE
    return None
