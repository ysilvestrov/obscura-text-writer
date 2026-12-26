"""LOCATION-ENTRIES-S16 (stage `place_compare`; design «Суперечності у відомостях місця», §5): the request that compares
the new texts of a scene with what is already in force in its places.

It runs with the role «Пам'ять» after the scene's `place_setting` and writes no version. One request holds up to
COMPARE_GROUP new texts, the first that wait; the rest wait for the next one. What was asked travels with the attempt in
`fragments`, so the answer is applied to the pairs the model saw and to no other."""
import hashlib
import json

from ..providers.models import RoleSettings
from .context import ContextBundle, ContextOverflow

PLACE_COMPARE_OUTPUT_TOKENS = 3000   # the limit the probe measured (design §1, П2)
WORDS = {'uk': ('Аспект', 'НАЯВНІ', 'НОВА', 'Цитата'), 'en': ('Aspect', 'EXISTING', 'NEW', 'Quote')}
NOTHING = 'Немає відомостей, що чекають на звірку'
COMPARE_GONE = 'Сцену видалено; відомості місць не звірено'
COMPARE_NOT_RECORDED = 'Відомості місць не звірено'
COMPARE_FAILED = 'Відомості місць не звірено: результат не відповідає правилам збереження'
COMPARE_REFUSED = 'Модель Архіваріуса відмовилася відповідати через зміст; відомості місць цієї сцени не звірено'


def _line(text: str) -> str:
    return ' '.join(text.split())


def compare_text(group, language: str) -> str:
    """The numbered new texts, each with its numbered older ones, in the form the probe measured."""
    from ..location_entries import ASPECT_LABELS
    aspect, existing, new_one, quote = WORDS[language]
    return '\n\n'.join(
        f'{n}. {aspect}: {ASPECT_LABELS[language][new.aspect]}\n{existing}:\n'
        + '\n'.join(f'  {k}) {_line(text)}' for k, (_, text, _) in enumerate(new.older, 1))
        + f'\n{new_one}: {_line(new.text)}\n{quote}: «{_line(new.quote)}»' for n, new in enumerate(group, 1))


def build_compare_context(view, story, scene, settings: RoleSettings) -> ContextBundle:
    """`view` is the story's context view. A request that does not fit the role's input limits raises ContextOverflow;
    nothing is cut."""
    from ..language import load_prompt
    from ..place_compare import compare_groups
    from ..providers.requests import generation_request
    from ..rating.guard import enforce_rating
    from ..storage.place_compare import compare_skip, view_pairs
    from ..token_budget.service import token_estimate
    if compare_skip(view, story, scene) is not None:
        raise ValueError(NOTHING)
    enforce_rating(view, story, scene, 'place_compare')
    settings = settings.model_copy(update={'max_output_tokens': PLACE_COMPARE_OUTPUT_TOKENS})
    [group, *_] = compare_groups(view_pairs(view, scene.id)[scene.id])
    system = load_prompt('place_compare_v1', story.language)
    user = compare_text(group, story.language)
    body = generation_request('place_compare', settings, system, user, {})
    prediction = token_estimate(view, settings.provider.provider, settings.provider.base_url, body)
    limit = settings.context_tokens - settings.max_output_tokens
    chars = len(system) + len(user)
    if prediction['input_tokens'] > limit or chars > settings.max_input_chars:
        raise ContextOverflow(prediction['input_tokens'], limit, chars, max_input_chars=settings.max_input_chars)
    refs = [scene.heads['prose']]
    fragments = {'place_compare_asked': json.dumps([{'id': new.id, 'marks': [mark for _, _, mark in new.older]} for new in group])}
    fingerprint = hashlib.sha256(json.dumps({'request': body, 'refs': refs, 'fragments': fragments}, ensure_ascii=False,
                                            sort_keys=True).encode()).hexdigest()
    return ContextBundle(story_id=story.id, scene_id=scene.id, stage='place_compare', scene_revision=scene.revision,
                         story_revision=story.revision, settings=settings, system_text=system, user_text=user, input_refs=refs,
                         fingerprint=fingerprint, estimated_tokens=prediction['input_tokens'],
                         estimate_method=prediction['method'], api_request=body, token_estimate=prediction,
                         policy_role='memory', fragments=fragments)
