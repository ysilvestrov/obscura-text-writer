"""LOCATION-ENTRIES (stage `place_setting`, design §4.1): the request for the stable setting of a scene's places.

The stage runs with the role «Пам'ять» (its provider, context and temperature) and an output limit of its own. It writes
no version, so it has no target CAS: the stage key captured here (prose head + places) is checked again inside the
apply transaction, and the `l<N>`/`e<N>` maps travel with the attempt in `fragments`."""
import hashlib
import json

from ..providers.models import RoleSettings
from .context import ContextBundle, ContextOverflow

PLACE_SETTING_OUTPUT_TOKENS = 4000
# The user text of probe3b (design §1.3): the scene's own places in the header, then the numbered subtree and the prose.
HEADERS = {'uk': ('МІСЦЯ (місця сцени: {places}):', 'ПРОЗА СЦЕНИ:'), 'en': ('PLACES (scene places: {places}):', 'SCENE PROSE:')}
NO_PLACES = 'Сцена не має місць'
NO_PROSE = 'Спершу виберіть завершену прозу'
SCENE_GONE = 'Сцену видалено; обстановку місць не записано'
SETTING_FAILED = 'Обстановку місць не записано: результат не відповідає правилам збереження'
SETTING_REFUSED = 'Модель Архіваріуса відмовилася відповідати через зміст; обстановку місць цієї сцени не записано'


def build_setting_context(view, story, scene, settings: RoleSettings) -> ContextBundle:
    """`view` is the story's context view. A request that does not fit the role's input limits raises ContextOverflow;
    nothing is cut."""
    from ..language import load_prompt
    from ..providers.requests import generation_request
    from ..rating.guard import enforce_rating
    from ..storage.location_setting import setting_key, setting_material
    from ..token_budget.service import token_estimate
    if not scene.location_ids:raise ValueError(NO_PLACES)
    if not scene.heads.get('prose'):raise ValueError(NO_PROSE)
    enforce_rating(view,story,scene,'place_setting')
    # model_copy skips the role's output/context check: the fit is measured below with this limit reserved.
    settings=settings.model_copy(update={'max_output_tokens':PLACE_SETTING_OUTPUT_TOKENS})
    material=setting_material(view,scene)
    places,prose=HEADERS[story.language]
    system=load_prompt('place_setting_v1',story.language)
    user=f'{places.format(places=", ".join(material.scene_places))}\n{material.places_text}\n\n{prose}\n{material.prose}'
    body=generation_request('place_setting',settings,system,user,{})
    prediction=token_estimate(view,settings.provider.provider,settings.provider.base_url,body)
    limit=settings.context_tokens-settings.max_output_tokens
    chars=len(system)+len(user)
    if prediction['input_tokens']>limit or chars>settings.max_input_chars:
        raise ContextOverflow(prediction['input_tokens'],limit,chars,max_input_chars=settings.max_input_chars)
    refs=[scene.heads['prose']]
    fragments={'place_setting_key':setting_key(scene),'place_setting_places':json.dumps(material.places),
               'place_setting_refs':json.dumps(material.refs)}
    fingerprint=hashlib.sha256(json.dumps({'request':body,'refs':refs,'fragments':fragments},ensure_ascii=False,
                                          sort_keys=True).encode()).hexdigest()
    return ContextBundle(story_id=story.id,scene_id=scene.id,stage='place_setting',scene_revision=scene.revision,
                         story_revision=story.revision,settings=settings,system_text=system,user_text=user,input_refs=refs,
                         fingerprint=fingerprint,estimated_tokens=prediction['input_tokens'],
                         estimate_method=prediction['method'],api_request=body,token_estimate=prediction,
                         policy_role='memory',fragments=fragments)
