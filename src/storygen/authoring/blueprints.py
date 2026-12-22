import json

from ..characters.service import CARD_SOURCE_KINDS, PROSE_SOURCE_KINDS
from ..domain import RevisionConflict, Story
from ..generation.models import StoryBlueprint, StyleProfile, complete_style_profile, default_style_profile
from ..providers.models import RoleSettings

from ..roles import DERIVED_ROLES, ROLES


def shared_roles(rows):
    """Roles a shared provider writes: all but an auditor and a literary editor without rows of their own, which borrow a model."""
    return sorted(role for role in ROLES if role not in DERIVED_ROLES or role in rows)


def save_shared_provider(repo,story_id,provider,expected_revision,current_role=None,current_settings=None):
    if current_role is not None and (current_role not in ROLES or current_settings is None):
        raise ValueError('Невідома роль для спільного збереження')
    if current_role and current_role!='writer' and current_settings.low_rating_variant is not None:
        from ..generation.role_routing import VARIANT_WRITER_ONLY
        raise ValueError(VARIANT_WRITER_ONLY)
    rows=get_role_settings(repo,story_id)
    if current_role:rows[current_role]=current_settings
    updates={role:rows.get(role,RoleSettings(provider=provider)).model_copy(update={'provider':provider}).model_dump() for role in shared_roles(rows)}
    return repo.write_role_settings(story_id,updates,expected_revision)


def parse_blueprint(raw: str) -> StoryBlueprint:
    return StoryBlueprint.model_validate_json(raw)


def get_role_settings(repo,story_id: str) -> dict[str,RoleSettings]:
    return {role:RoleSettings.model_validate({'memory_mode':'snapshot',**raw}) for role,raw in repo.read_role_settings(story_id).items()}


def save_role_settings(repo,story_id: str,role: str,settings: RoleSettings,expected_revision: int) -> Story:
    if role!='writer' and settings.low_rating_variant is not None:
        from ..generation.role_routing import VARIANT_WRITER_ONLY
        raise ValueError(VARIANT_WRITER_ONLY)
    return repo.write_role_settings(story_id,{role:settings.model_dump()},expected_revision)


def update_story_profile(repo,story_id: str,profile: StyleProfile | None,expected_revision: int,target_words: int | None=None) -> Story:
    view=repo.context_view(story_id);story=view.get_story(story_id)
    if story.revision!=expected_revision:raise RevisionConflict('Налаштування вже змінено')
    if target_words is not None:
        Story.model_validate({**story.model_dump(),'target_words':target_words})
    current=StyleProfile.model_validate_json(view.read_text(story.style_version_id)) if story.style_version_id else default_style_profile(story.language)
    # STORY-LANGUAGE-S10: omitted fields come from the story-language default, never from the Ukrainian field defaults.
    if profile is not None:profile=complete_style_profile(profile,story.language)
    style_id=None
    if profile is not None and profile!=current:
        style_id=repo.save_version(story_id,None,'style',profile.model_dump_json(),[]).id
    return repo.publish_writing_settings(story_id,expected_revision,target_words,style_id)


def apply_blueprint(repo,story_id: str,proposal: StoryBlueprint,expected_revision: int) -> Story:
    story=repo.get_story(story_id)
    if story.revision!=expected_revision:
        raise RevisionConflict('Матеріали вже змінено')
    source_ids=[]
    for card in proposal.characters:
        for source in card.sources:
            ref=repo.get_version(source.version_id)
            if ref.story_id!=story_id or ref.kind not in CARD_SOURCE_KINDS or source.quote not in repo.read_text(ref.id):
                raise ValueError('Картка персонажа не має підтвердженого джерела')
            if ref.kind not in PROSE_SOURCE_KINDS:source_ids.append(ref.id)  # prose is quotable but never a dependency
    canon=repo.save_version(story_id,None,'canon',proposal.canon,source_ids)
    characters=repo.save_version(story_id,None,'character_cards',json.dumps([c.model_dump() for c in proposal.characters],ensure_ascii=False),source_ids)
    # Existing scenes remain under author control; proposals never overwrite their plans.
    existing=repo.list_scenes(story_id)
    planned=[] if existing else [(scene,repo.save_version(story_id,None,'scene_plan',scene.beats,[])) for scene in proposal.scenes]
    return repo.publish_blueprint(story_id,canon.id,characters.id,planned,expected_revision)
