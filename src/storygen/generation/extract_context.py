"""Executor and context of the `character_extract` stage (CHARACTER-EXTRACT, R-51).

The stage reads a group of scenes with the role «Пам'ять» of the book: its provider, input limit and context size, the
fixed temperature of an extractor and an output limit of at least EXTRACT_MIN_OUTPUT_TOKENS, narrowed to what the context
leaves after the real request. A group that does not fit gives the reason to skip it, never a truncated request."""
import hashlib
import json
from collections.abc import Mapping

from ..characters.extract import (
    CATALOGUE_LABELS, SKIP_CONTEXT_LIMIT, SKIP_INPUT_LIMIT, CatalogueLocation, ExtractState, SceneProse, catalogue_text,
    location_text, places_catalogue)
from ..providers.models import RoleSettings
from .context import ContextBundle

EXTRACT_TEMPERATURE = 0.2
EXTRACT_MIN_OUTPUT_TOKENS = 24000  # spec 2, 3.2: probe 3 spent up to 14 231 of 16 000 with places
EXTRACT_PLACES_OUTPUT_TOKENS = 16000  # LOCATION-ENTRIES §5: the output limit of a pass over places only
NO_MEMORY_ROLE = 'Налаштуйте Архіваріуса: пошук персонажів читає прозу його моделлю'
RESERVE_FILLERS = {'uk': 'а', 'en': 'a'}  # the catalogue is in the language of the book: the estimator counts bytes
LABELS = {'uk': ('Каталог персонажів:', 'Каталог локацій:', 'Сцени:'),
          'en': ('Character catalogue:', 'Location catalogue:', 'Scenes:')}
SOURCE_LABELS = {'uk': ('Проза:', 'План:'), 'en': ('Prose:', 'Plan:')}  # LOCATION-ENTRIES §5: the texts of a scene


def resolve_extractor(roles: Mapping[str, RoleSettings], scope: str = 'all') -> RoleSettings | None:
    """The memory role as an extractor; None while the book has no usable memory role. The output limit is at least
    EXTRACT_MIN_OUTPUT_TOKENS, or EXTRACT_PLACES_OUTPUT_TOKENS for `scope='places'`."""
    role = roles.get('memory')
    if role is None or not role.provider.model.strip():
        return None
    # model_copy skips the role's output/context check: a small context is reported per group, not by an exception here.
    floor = EXTRACT_PLACES_OUTPUT_TOKENS if scope == 'places' else EXTRACT_MIN_OUTPUT_TOKENS
    return role.model_copy(update={'temperature': EXTRACT_TEMPERATURE,
                                   'max_output_tokens': max(role.max_output_tokens, floor)})


def _user_text(language: str, catalogue: str, locations: str, group: list[SceneProse],
               short_by_scene: Mapping[str, str]) -> str:
    head, places, scenes = LABELS[language]
    parts = [head, catalogue, '', places, locations, '', scenes]
    for scene in group:
        parts += [f'[{short_by_scene[scene.scene_id]}]', scene.text, '']
    return '\n'.join(parts).rstrip('\n')


def _places_text(language: str, locations: str, group: list[SceneProse], short_by_scene: Mapping[str, str]) -> str:
    """LOCATION-ENTRIES §5: the location catalogue with entries, then each scene with its prose and plan (a blank one is
    left out); no character catalogue."""
    _head, places, scenes = LABELS[language]
    prose, plan = SOURCE_LABELS[language]
    parts = [places, locations, '', scenes]
    for scene in group:
        parts.append(f'[{short_by_scene[scene.scene_id]}]')
        parts += [prose, scene.text] if scene.text.strip() else []
        parts += [plan, scene.plan] if scene.plan.strip() else []
        parts.append('')
    return '\n'.join(parts).rstrip('\n')


def build_extract_context(repo, story_id: str, settings: RoleSettings, state: ExtractState, group: list[SceneProse],
                          scene_numbers: Mapping[str, str], card_numbers: Mapping[str, str],
                          reserve_chars: int | None = None, scope: str = 'all') -> ContextBundle | str:
    """The request for one group, or the reason it does not fit the role's input limit or context.

    `scene_numbers` maps `s<N>` to scene ids and `card_numbers` maps `c<N>` to card refs (see `characters.extract.short_ids`;
    the catalogue text shows the same `c<N>`; locations are `l<N>` in the order of `state.locations`). With
    `reserve_chars` both catalogues are replaced by that many filler characters (the reserve is shared, spec 2, 3.1): the
    preview measures the fit with the catalogue reserve instead of real catalogues.

    `scope='places'` (LOCATION-ENTRIES §5): the prompt `character_places_v1`, the location catalogue with the entries of
    the book's cards and those proposed earlier in the run (`characters.extract.places_catalogue`; with `reserve_chars`
    the catalogue of the book's cards with their entries, as the run starts, plus the filler for what the run adds),
    the prose and plan of each scene and the places schema. `fragments` carry
    `extract_scope` (the stage parses by it) and `extract_entries`, the `e<N>` map `apply_group` takes."""
    from ..authoring.blueprints import get_role_settings
    from ..language import load_prompt
    from ..providers.requests import generation_request
    from ..token_budget.service import token_estimate
    story = repo.get_story(story_id)
    short_by_scene = {scene_id: short for short, scene_id in scene_numbers.items()}
    fragments = {'extract_scene_ids': json.dumps([scene.scene_id for scene in group])}
    if scope == 'places':
        view = repo.context_view(story_id)
        positions = {scene.id: scene.position for scene in view.peek_scenes(story_id)}
        if reserve_chars is not None:  # the book's catalogue as the run starts it, and the reserve for what it adds
            from ..storage.locations import catalogue_cards
            book = ExtractState(locations=[CatalogueLocation(ref=card.id, path=card.path, existing=True)
                                           for card in catalogue_cards(view.locations)])
            locations = places_catalogue(book, view.locations, positions, story.language)[0]
            locations, numbers = locations + '\n' + RESERVE_FILLERS.get(story.language, 'a') * reserve_chars, {}
        else:
            locations, numbers = places_catalogue(state, view.locations, positions, story.language)
        system = load_prompt('character_places_v1', story.language)
        user = _places_text(story.language, locations, group, short_by_scene)
        fragments.update(extract_scope='places', extract_entries=json.dumps(numbers))
        request_fragments = fragments
    else:
        if reserve_chars is not None:
            catalogue = RESERVE_FILLERS.get(story.language, 'a') * reserve_chars
            locations = CATALOGUE_LABELS.get(story.language, CATALOGUE_LABELS['uk'])[1]
        else:
            catalogue, locations = catalogue_text(state, story.language), location_text(state, story.language)
        system = load_prompt('character_extract_v2', story.language)
        user = _user_text(story.language, catalogue, locations, group, short_by_scene)
        request_fragments = {}
    body = generation_request('character_extract', settings, system, user, request_fragments)
    if len(json.dumps(body, ensure_ascii=False, separators=(',', ':'))) > settings.max_input_chars:
        return SKIP_INPUT_LIMIT
    prediction = token_estimate(repo, settings.provider.provider, settings.provider.base_url, body)
    room = settings.context_tokens - prediction['input_tokens']
    memory = get_role_settings(repo, story_id).get('memory')
    if room < (memory.max_output_tokens if memory is not None else settings.max_output_tokens):
        return SKIP_CONTEXT_LIMIT
    narrowed = settings.model_copy(update={'max_output_tokens': min(settings.max_output_tokens, room)})
    body = generation_request('character_extract', narrowed, system, user, request_fragments)
    # LOCATION-ENTRIES §5: a `places` scene may be read by its plan only (no prose version); `all` has no plan version.
    refs = list(dict.fromkeys(ref for scene in group for ref in (scene.version_id, scene.plan_version_id) if ref is not None))
    # LOCATION-ENTRIES §5: the `e<N>` map is what the answer's `same_as` resolves by, so it is part of what a chat answer
    # is checked against; `all` hashes what it always did.
    covered = {'request': body, 'refs': refs} | ({'entries': fragments['extract_entries']} if scope == 'places' else {})
    fingerprint = hashlib.sha256(json.dumps(covered, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return ContextBundle(story_id=story.id, scene_id=group[0].scene_id, stage='character_extract', scene_revision=None,
                         story_revision=story.revision, settings=narrowed, system_text=system, user_text=user, input_refs=refs,
                         fingerprint=fingerprint, estimated_tokens=prediction['input_tokens'], estimate_method=prediction['method'],
                         api_request=body, token_estimate=prediction, policy_role='memory', fragments=fragments)
