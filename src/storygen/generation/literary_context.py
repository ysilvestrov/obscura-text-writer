"""The by-scenes request of the literary editor (LITERARY-EDITOR): earlier scenes, dismissed notes, the scene to review.

The unchanged beginning lets a provider cache it between scenes. A request over the role's limits loses its oldest scenes
whole; the memory of the scenes left out takes their place. The reviewed scene itself is never cut."""
import hashlib
import json

from ..prompt_contracts import validate_role_prompt
from .context import ContextBundle, ContextOverflow, memory_projection
from .literary_material import NO_TEXT, working_text
from .prompts import role_prompt

LABELS = {
    'uk': {'earlier': 'ПОПЕРЕДНІ СЦЕНИ', 'target': 'СЦЕНА ДЛЯ ПЕРЕВІРКИ', 'scene': '=== СЦЕНА {number}. {title} ===',
           'dropped': 'Пропущено попередніх сцен: {count}.', 'memory': ' Пам’ять про них:\n{text}',
           'dismissed': 'ВІДХИЛЕНІ ЗАУВАГИ (автор лишив ці місця; не повторюй)', 'quote': '- {title}: «{quote}»'},
    'en': {'earlier': 'EARLIER SCENES', 'target': 'SCENE TO REVIEW', 'scene': '=== SCENE {number}. {title} ===',
           'dropped': 'Earlier scenes left out: {count}.', 'memory': ' Memory of them:\n{text}',
           'dismissed': 'DISMISSED NOTES (the author kept these places; do not repeat)', 'quote': '- {title}: “{quote}”'},
}
QUOTE_CHARS = 200


def _memory(view, story, scene):
    """The memory of everything before `scene` with its prose sources; None when there is none to rely on."""
    try:
        past, *_, projection = memory_projection(view, story, scene, view.list_scenes(story.id), story.language)
    except (ValueError, KeyError):
        return None
    return (projection.text, list(past.source_prose_ids)) if projection.text.strip() else None


def _block(labels, text) -> str:
    return labels['scene'].format(number=text.number, title=text.title) + '\n' + text.source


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
    prompt = validate_role_prompt(view, story.id, 'literary', settings)
    system = view.read_text(prompt.id) if prompt else role_prompt('literary', settings, story.language)
    notes = repo.get_comment_set(scene_id)
    dismissed = '\n'.join([labels['dismissed'], *(labels['quote'].format(title=item.title, quote=item.quote[:QUOTE_CHARS])
                                                  for item in notes.dismissed)]) if notes and notes.dismissed else None
    limit = settings.context_tokens - settings.max_output_tokens

    def request(dropped: int, with_memory: bool):
        kept = [text for _, text in earlier[dropped:]]
        refs = [text.version_id for text in [*kept, target]]
        parts = []
        if dropped:
            head = labels['dropped'].format(count=dropped)
            memory = _memory(view, story, earlier[dropped][0] if kept else scene) if with_memory else None
            if memory:
                head += labels['memory'].format(text=memory[0])
                refs += memory[1]
            parts.append(head)
        if kept:
            parts += [labels['earlier'], *(_block(labels, text) for text in kept)]
        if dismissed:
            parts.append(dismissed)
        user = '\n\n'.join([*parts, labels['target'], _block(labels, target)])
        body = generation_request('literary', settings, system, user, {})
        prediction = token_estimate(view, settings.provider.provider, settings.provider.base_url, body)
        chars = len(system) + len(user)
        fits = prediction['input_tokens'] <= limit and chars <= settings.max_input_chars
        return fits, user, body, prediction, chars, refs

    def smallest(with_memory: bool):
        """Fewest dropped scenes that fit. A longer memory may break the order, so the search ends with a check forward."""
        low, high = 1, len(earlier)
        while low < high:
            middle = (low + high) // 2
            low, high = (low, middle) if request(middle, with_memory)[0] else (middle + 1, high)
        return next((n for n in range(low, len(earlier) + 1) if request(n, with_memory)[0]), None)

    dropped, result = 0, request(0, False)
    if not result[0]:
        for with_memory in (True, False):
            dropped = smallest(with_memory) if earlier else None
            if dropped is not None:
                result = request(dropped, with_memory)
                break
        else:
            _, _, _, prediction, chars, _ = request(len(earlier), False)
            raise ContextOverflow(prediction['input_tokens'], limit, chars, max_input_chars=settings.max_input_chars)
    _, user, body, prediction, _, refs = result
    if prompt:
        refs.append(prompt.id)
    texts = [text for _, text in earlier[dropped:]] + [target]
    fragments = {'literary_texts': json.dumps([[text.scene_id, text.number, text.version_id] for text in texts]),
                 'literary_target': scene.id, 'literary_dropped': str(dropped)}
    fingerprint = hashlib.sha256(json.dumps({'request': body, 'refs': refs, 'fragments': fragments}, ensure_ascii=False,
                                            sort_keys=True).encode()).hexdigest()
    return ContextBundle(story_id=story.id, scene_id=scene.id, stage='literary', scene_revision=scene.revision,
                         story_revision=story.revision, settings=settings, system_text=system, user_text=user,
                         input_refs=list(dict.fromkeys(refs)), fingerprint=fingerprint, estimated_tokens=prediction['input_tokens'],
                         estimate_method=prediction['method'], api_request=body, token_estimate=prediction,
                         policy_role='literary', fragments=fragments)
