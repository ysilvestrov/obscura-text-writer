"""The requests of the literary editor (LITERARY-EDITOR): earlier scenes, dismissed notes, the scene to review; or the whole book.

The unchanged beginning lets a provider cache it between scenes. A request over the role's limits loses its oldest scenes
whole; the memory of the scenes left out takes their place. The records of the earlier books of a series go last. The reviewed
scene itself is never cut, nor is the book."""
import hashlib
import json

from ..prompt_contracts import validate_role_prompt
from ..memory.series_start import SERIES_START_KIND
from .context import ContextBundle, ContextOverflow, memory_projection
from .context_labels import label
from .literary_material import NO_TEXT, working_text
from .literary_series import book_block, series_block
from .prompts import default_prompt

LABELS = {
    'uk': {'earlier': 'ПОПЕРЕДНІ СЦЕНИ', 'target': 'СЦЕНА ДЛЯ ПЕРЕВІРКИ', 'scene': '=== СЦЕНА {number}. {title} ===', 'time': 'Час за планом: {time}',
           'dropped': 'Пропущено попередніх сцен: {count}.', 'memory': ' Пам’ять про них:\n{text}',
           'dismissed': 'ВІДХИЛЕНІ ЗАУВАГИ (автор лишив ці місця; не повторюй)', 'quote': '- {title}: «{quote}»',
           'book': 'КНИГА ДЛЯ ПЕРЕВІРКИ', 'known': 'ВЖЕ ЗНАЙДЕНІ ЗАУВАГИ (не повторюй)', 'known_quote': '- сцена {number}, {title}: «{quote}»'},
    'en': {'earlier': 'EARLIER SCENES', 'target': 'SCENE TO REVIEW', 'scene': '=== SCENE {number}. {title} ===', 'time': 'Time by the plan: {time}',
           'dropped': 'Earlier scenes left out: {count}.', 'memory': ' Memory of them:\n{text}',
           'dismissed': 'DISMISSED NOTES (the author kept these places; do not repeat)', 'quote': '- {title}: “{quote}”',
           'book': 'BOOK TO REVIEW', 'known': 'NOTES ALREADY FOUND (do not repeat)', 'known_quote': '- scene {number}, {title}: “{quote}”'},
}
# What a chat must know beyond the prompt of the role, the author's own included: its material is one scene.
FOR_CHAT = {
    'uk': '''РОБОТА З ЧАТУ
У матеріалі лише сцена для перевірки; попередніх сцен у ньому немає. Їх перелічено в earlier_scenes завдання.
- Перевіряєш кілька сцен — іди ними по порядку й тримай уже прочитані в розмові.
- Перевіряєш одну сцену — спершу прочитай попередні: get_scene_text(scene_id, material) з earlier_scenes.
- time в earlier_scenes — час цієї сцени за планом; читач його не бачить.
- Кожна заувага має цитату зі сцени для перевірки: коментарі стають лише в ній. Цитата з іншої сцени лишається в тексті коментаря.
- Повтори фраз між сценами Obscura знаходить сама; не пиши зауваг лише про них.
- Відповідь — повний список зауваг цієї сцени: кожне збереження замінює попереднє. Щоб виправити цитату, візьми завдання знову й надішли всі зауваги, а не лише виправлену.
- Зауваги з unplaced не стали коментарями й ніде не зберігаються: покажи авторові повністю ті, що лишилися, і скажи, скільки відкинуто за межами (dropped).
- Формат: {"notes":[{"title":"до 200 знаків","quotes":[{"scene":1,"text":"дослівна цитата в межах абзацу"}],"comment":"пояснення"}]}; від однієї до восьми цитат; без зауваг — {"notes":[]}.''',
    'en': '''WORKING FROM A CHAT
The material holds only the scene to review; the earlier scenes are not in it. They are listed in earlier_scenes of the task.
- Reviewing several scenes, take them in order and keep the ones you have read in the conversation.
- Reviewing one scene, read the earlier ones first: get_scene_text(scene_id, material) from earlier_scenes.
- time in earlier_scenes is the time of that scene by the plan; the reader does not see it.
- Every note has a quote from the scene to review: comments are written only there. A quote from another scene stays in the text of the comment.
- Obscura finds phrases repeated between scenes itself; write no notes about them alone.
- The answer is the full list of notes on this scene: every save replaces the one before. To correct a quote, take the task again and send all the notes, not only the corrected one.
- The notes in unplaced did not become comments and are kept nowhere: show the author in full those that remain, and say how many were dropped over the limits (dropped).
- Format: {"notes":[{"title":"up to 200 characters","quotes":[{"scene":1,"text":"verbatim quote within one paragraph"}],"comment":"explanation"}]}; one to eight quotes; without notes, {"notes":[]}.''',
}
QUOTE_CHARS = 200


def _memory(view, story, scene, now):
    """The memory of everything before `scene` with its prose sources; None when there is none to rely on.
    The calendar of the series counts from `now`, the scene under review (SERIES-S17), whose choices also rule its records."""
    try:
        past, *_, projection = memory_projection(view, story, scene, view.list_scenes(story.id), story.language, now=now, choices=now)
    except (ValueError, KeyError):
        return None
    text = '\n\n'.join(filter(None, [projection.calendar, projection.text]))
    return (text, list(past.source_prose_ids)) if projection.text.strip() else None


def _block(labels, text) -> str:
    time = [labels['time'].format(time=text.time)] if text.time else []
    return '\n'.join([labels['scene'].format(number=text.number, title=text.title), *time, text.source])


def _dismissed(labels, items) -> list[str]:
    lines = [labels['quote'].format(title=item.title, quote=item.quote[:QUOTE_CHARS]) for item in items]
    return ['\n'.join([labels['dismissed'], *lines])] if lines else []


def _system(view, story, settings, name: str):
    """(prompt version or None, text): the author's own prompt serves both ways of reading."""
    prompt = validate_role_prompt(view, story.id, 'literary', settings)
    return prompt, view.read_text(prompt.id) if prompt else default_prompt(name, story.language)


def chat_instructions(view, story, settings, series=None) -> str:
    """The prompt of the role and what a chat does differently from a model. `settings` — None without a role; `series` — the
    block of the earlier books the material begins with."""
    system = _system(view, story, settings, 'literary')[1] if settings else default_prompt('literary', story.language)
    return '\n'.join([system + '\n\n' + FOR_CHAT[story.language], *([label('literary_series_chat', story.language)] if series else [])])


def chat_material(story, target, notes, series=None) -> str:
    """The block of the earlier books, the dismissed notes of the scene (`notes` — its comment set or None) and its text; no earlier scenes."""
    labels = LABELS[story.language]
    return '\n\n'.join([*([series.text] if series else []), *_dismissed(labels, notes.dismissed if notes else []), labels['target'], _block(labels, target)])


def _bundle(view, story, scene, settings, system, user, body, prediction, refs, fragments) -> ContextBundle:
    fingerprint = hashlib.sha256(json.dumps({'request': body, 'refs': refs, 'fragments': fragments}, ensure_ascii=False,
                                            sort_keys=True).encode()).hexdigest()
    return ContextBundle(story_id=story.id, scene_id=scene.id, stage='literary', scene_revision=scene.revision,
                         story_revision=story.revision, settings=settings, system_text=system, user_text=user,
                         input_refs=list(dict.fromkeys(refs)), fingerprint=fingerprint, estimated_tokens=prediction['input_tokens'],
                         estimate_method=prediction['method'], api_request=body, token_estimate=prediction,
                         policy_role='literary', fragments=fragments)


def _rows(texts) -> str:
    return json.dumps([[text.scene_id, text.number, text.version_id] for text in texts])


def build_book_context(repo, story_id: str, settings, *, known: bool = False, view=None) -> ContextBundle:
    """The whole book in one request, an attempt of its last scene. `known` (the overview after a reading by scenes) adds the
    notes that stand in the drafts, but those of the last reading of the whole book: this one replaces them."""
    from ..providers.requests import generation_request
    from ..rating.guard import enforce_rating
    from ..token_budget.service import token_estimate
    view = view or repo.context_view(story_id)
    story = view.get_story(story_id)
    read = [(scene, text) for scene in sorted(view.list_scenes(story_id), key=lambda s: s.position) if (text := working_text(view, scene))]
    if not read:
        raise ValueError(NO_TEXT)
    for scene, _ in read:
        enforce_rating(view, story, scene, 'literary')
    labels = LABELS[story.language]
    prompt, system = _system(view, story, settings, 'literary_book')
    sets = [(text.number, notes) for scene, text in read if (notes := repo.get_comment_set(scene.id))]
    parts = _dismissed(labels, [item for _, notes in sets for item in notes.dismissed])
    found = [labels['known_quote'].format(number=number, title=mark.title, quote=mark.quote[:QUOTE_CHARS])
             for number, notes in sets for comment in notes.comments for mark in comment.marks
             if (mark.kind, mark.reading) == ('note', 'scene')] if known else []
    if found:
        parts.append('\n'.join([labels['known'], *found]))
    texts = [text for _, text in read]
    limit, series = settings.context_tokens - settings.max_output_tokens, book_block(view, story, [scene for scene, _ in read],
                                                                                      limit=settings.max_input_chars)
    for block in ([series, None] if series else [None]):
        user = '\n\n'.join([*([block.text] if block else []), *parts, labels['book'], *(_block(labels, text) for text in texts)])
        body = generation_request('literary', settings, system, user, {})
        prediction, chars = token_estimate(view, settings.provider.provider, settings.provider.base_url, body), len(system) + len(user)
        if prediction['input_tokens'] <= limit and chars <= settings.max_input_chars:
            break
    else:
        raise ContextOverflow(prediction['input_tokens'], limit, chars, max_input_chars=settings.max_input_chars)
    refs = [text.version_id for text in texts] + ([block.version_id] if block else []) + ([prompt.id] if prompt else [])
    return _bundle(view, story, read[-1][0], settings, system, user, body, prediction, refs,
                   {'literary_texts': _rows(texts), 'literary_target': 'book', 'literary_dropped': '0',
                    **({'literary_series': 'block' if block else 'left_out'} if series else {})})


def build_literary_context(repo, scene_id: str, settings, *, source=None, view=None) -> ContextBundle:
    from ..providers.requests import generation_request
    from ..rating.guard import enforce_edition_limit, enforce_rating
    from ..token_budget.service import token_estimate
    view = view or repo.context_view(repo.get_scene(scene_id).story_id)
    scene = view.get_scene(scene_id)
    story = view.get_story(scene.story_id)
    target = working_text(view, scene, source)
    if target is None:
        raise ValueError(NO_TEXT)
    enforce_rating(view, story, scene, 'literary')
    scenes = sorted((s for s in view.list_scenes(story.id) if s.position < scene.position), key=lambda s: s.position)  # reading order
    for item in scenes:
        enforce_edition_limit(story, item)
    earlier = [(item, text) for item in scenes if (text := working_text(view, item))]
    labels = LABELS[story.language]
    prompt, system = _system(view, story, settings, 'literary')
    notes = repo.get_comment_set(scene_id)
    dismissed = _dismissed(labels, notes.dismissed if notes else [])
    limit = settings.context_tokens - settings.max_output_tokens
    series = series_block(view, story, scene, limit=settings.max_input_chars)

    def request(dropped: int, mode: str):
        """`mode`: 'memory' — the memory of the dropped scenes, else the block of the series; 'series' — the block alone;
        'bare' — neither."""
        kept = [text for _, text in earlier[dropped:]]
        refs = [text.version_id for text in [*kept, target]]
        parts, block, told = [], None, 'left_out'
        if series and mode != 'bare':
            block, told = series.text, 'block'
        if dropped:
            head = labels['dropped'].format(count=dropped)
            memory = _memory(view, story, earlier[dropped][0] if kept else scene, scene) if mode == 'memory' else None
            if memory and series:
                if any(view.get_version(id).kind == SERIES_START_KIND for id in memory[1]):
                    block, told = series.future, 'memory'  # the memory has the past of the series itself
                else:
                    memory = None
            if memory:
                head += labels['memory'].format(text=memory[0])
                refs += memory[1]
            parts.append(head)
        if kept:
            parts += [labels['earlier'], *(_block(labels, text) for text in kept)]
        if block:
            parts.append(block)
            refs.append(series.version_id)
        user = '\n\n'.join([*parts, *dismissed, labels['target'], _block(labels, target)])
        body = generation_request('literary', settings, system, user, {})
        prediction = token_estimate(view, settings.provider.provider, settings.provider.base_url, body)
        chars = len(system) + len(user)
        fits = prediction['input_tokens'] <= limit and chars <= settings.max_input_chars
        return fits, user, body, prediction, chars, refs, told

    def smallest(low: int, mode: str):
        """Fewest dropped scenes that fit. A longer memory may break the order, so the search ends with a check forward."""
        high = len(earlier)
        while low < high:
            middle = (low + high) // 2
            low, high = (low, middle) if request(middle, mode)[0] else (middle + 1, high)
        return next((n for n in range(low, len(earlier) + 1) if request(n, mode)[0]), None)

    dropped, result = 0, request(0, 'series')
    if not result[0]:
        for low, mode in ((1, 'memory'), *([(1, 'series'), (0, 'bare')] if series else [(1, 'bare')])):
            dropped = smallest(low, mode)
            if dropped is not None:
                result = request(dropped, mode)
                break
        else:
            _, _, _, prediction, chars, _, _ = request(len(earlier), 'bare')
            raise ContextOverflow(prediction['input_tokens'], limit, chars, max_input_chars=settings.max_input_chars)
    _, user, body, prediction, _, refs, told = result
    if prompt:
        refs.append(prompt.id)
    texts = [text for _, text in earlier[dropped:]] + [target]
    return _bundle(view, story, scene, settings, system, user, body, prediction, refs,
                   {'literary_texts': _rows(texts), 'literary_target': scene.id, 'literary_dropped': str(dropped),
                    **({'literary_series': told} if series else {})})
