"""Portable configuration templates; never execute provider calls."""
import json
import re
from typing import Literal

from pydantic import Field, model_validator

from .domain import DomainModel, PromptContract, RevisionConflict
from .generation.role_routing import VARIANT_WRITER_ONLY
from .providers.models import LITERARY_READING_ONLY, RoleSettings
from .prompt_contracts import compatible_contract, expected_contract, validate_role_prompt
from .evaluation.story_adapter import EvaluationSettings, validate_evaluation_settings

from .generation.auditor_settings import STAGE_PROMPT_KEYS
from .roles import DERIVED_ROLES, ROLES, ROLE_SET, ROLE_STAGE as STAGES
MAX_BYTES=2*1024*1024
# Presets of schema versions 1 and 2 carry the four base roles; version 3 adds the auditor (MODEL-001);
# version 4 adds the literary editor (LITERARY-EDITOR), with or without the auditor.
BASE_ROLES=ROLE_SET-set(DERIVED_ROLES)
AUDITED_ROLES=BASE_ROLES|{'auditor'}
PRESET_ROLES={1:(BASE_ROLES,),2:(BASE_ROLES,),3:(AUDITED_ROLES,),4:(BASE_ROLES|{'literary'},AUDITED_ROLES|{'literary'})}


class PortablePrompt(DomainModel):
    text: str | None = Field(default=None,max_length=100000)
    contract: PromptContract

    @model_validator(mode='after')
    def nonempty(self):
        if self.text is not None and not self.text.strip():
            raise ValueError('Власний промпт не може бути порожнім')
        return self


class PortableRole(DomainModel):
    settings: RoleSettings
    prompt: PortablePrompt
    prepare_prompt: PortablePrompt | None = None
    # Custom prompts of the auditor's audit_brief and audit_memory stages (its main prompt is audit_prose); no other role has them.
    stage_prompts: dict[str,PortablePrompt] = Field(default_factory=dict)


class ProfileDocument(DomainModel):
    format: Literal['obscura-role-profile']='obscura-role-profile'
    # 2 only when the writer carries a low-rating model, 3 when the preset carries the auditor (MODEL-001), 4 when it carries the literary editor; versions 1 and 2 stay importable unchanged.
    schema_version: Literal[1,2,3,4]=1
    name: str = Field(min_length=1,max_length=100)
    # Story language the prompts were written for; None for profiles exported before #32.
    language: Literal['uk','en'] | None = None
    roles: dict[str,PortableRole]
    evaluator: EvaluationSettings | None = None

    @model_validator(mode='after')
    def portable(self):
        self.name=self.name.strip()
        if not self.name or set(self.roles) not in PRESET_ROLES[self.schema_version]:
            raise ValueError('Потрібна назва й повний набір ролей: чотири основні, а в комплекті версії 3 ще й Ревізор, у версії 4 — Літературний редактор')
        providers=[]
        for name,role in self.roles.items():
            settings=role.settings
            if settings.low_rating_variant is not None:
                if name!='writer':raise ValueError(VARIANT_WRITER_ONLY)
                if self.schema_version<2:raise ValueError('Комплект версії 1 не може містити окрему модель Белетриста.')
                providers.append(settings.low_rating_variant.provider.key_env)
            if settings.literary_reading!='scenes' and name!='literary':raise ValueError(LITERARY_READING_ONLY)
            if settings.prompt_version_id is not None or settings.prepare_prompt_version_id is not None or settings.stage_prompt_version_ids:
                raise ValueError('UUID промптів не переноситься між творами')
            if not compatible_contract(expected_contract(STAGES[name],settings),role.prompt.contract):
                raise ValueError('Несумісний контракт промпту профілю')
            if role.stage_prompts and (name!='auditor' or set(role.stage_prompts)-set(STAGE_PROMPT_KEYS)):
                raise ValueError('Окремі промпти етапів належать лише Ревізору: audit_brief і audit_memory')
            for stage,prompt in role.stage_prompts.items():
                if prompt.text is None or not compatible_contract(expected_contract(stage,settings),prompt.contract):
                    raise ValueError('Несумісний контракт промпту етапу профілю')
            if name=='planner':
                if role.prepare_prompt is None or role.prepare_prompt.contract!=expected_contract('prepare',settings):
                    raise ValueError('Потрібен контракт підготовки Драматурга')
            elif role.prepare_prompt is not None:
                raise ValueError('Промпт підготовки дозволений лише Драматургу')
            providers.append(settings.provider.key_env)
            if settings.classification:providers.append(settings.classification.provider.key_env)
        if self.evaluator:
            profile=self.evaluator.profile
            if profile.calibrated or profile.evaluator_fingerprint or profile.calibration_fingerprint:
                raise ValueError('Профіль не переносить допуск калібрування')
            if self.evaluator.config.codex_command!='codex':
                raise ValueError('Переносимий профіль дозволяє лише стандартну команду Codex CLI')
            providers.append(self.evaluator.config.api_key_env)
        if any(value and not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}',value) for value in providers):
            raise ValueError('Потрібне ім’я змінної середовища, а не значення ключа')
        return self


def parse_profile(raw: str) -> ProfileDocument:
    if len(raw.encode('utf-8'))>MAX_BYTES:
        raise ValueError('Файл профілю перевищує 2 MiB')
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError('Повтор поля JSON')
            result[key]=value
        return result
    try:
        data=json.loads(raw,object_pairs_hook=unique)
        return ProfileDocument.model_validate(data)
    except (ValueError,RecursionError) as exc:
        raise ValueError('Некоректний профіль: перевірте схему, контракти, налаштування та відсутність секретів') from None


def checked_document(data):
    """A role-profile document checked through the same safe boundary as imported documents (bundles build theirs with it)."""
    doc=parse_profile(json.dumps(data,ensure_ascii=False))
    return doc


def capture_profile(repo,story_id,name,expected_revision,include_evaluator=False,profile_id=None,expected_version=None):
    story=repo.get_story(story_id)
    if story.revision!=expected_revision:raise RevisionConflict('Налаштування твору вже змінено')
    settings=repo.read_role_settings(story_id)
    if not BASE_ROLES<=set(settings):raise ValueError('Спершу налаштуйте чотири основні ролі')
    roles={}
    # The auditor and the literary editor travel only when the story has saved settings of their own.
    for name_role in [name for name in ROLES if name in settings]:
        role=RoleSettings.model_validate(settings[name_role])
        def portable(stage,id):
            ref=validate_role_prompt(repo,story_id,stage,role.model_copy(update={'prompt_version_id':id}) if stage in STAGE_PROMPT_KEYS else role)
            # A custom memory prompt keeps its stored v2-v4 wire contract when exported.
            return {'text':repo.read_text(id) if id else None,'contract':(ref.prompt_contract if ref else expected_contract(stage,role)).model_dump()}
        prompt=portable(STAGES[name_role],role.prompt_version_id)
        prepare=portable('prepare',role.prepare_prompt_version_id) if name_role=='planner' else None
        stage_prompts={stage:portable(stage,id) for stage,id in role.stage_prompt_version_ids.items()}
        roles[name_role]={'settings':{**role.model_dump(),'prompt_version_id':None,'prepare_prompt_version_id':None,'stage_prompt_version_ids':{}},
                          'prompt':prompt,'prepare_prompt':prepare,'stage_prompts':stage_prompts}
    evaluator=None
    if include_evaluator:
        from .evaluation.story_adapter import require_evaluator
        require_evaluator()
        evaluator=repo.read_evaluator_settings(story_id)
        if evaluator is None:raise ValueError('Оцінювач не налаштовано')
        evaluator=EvaluationSettings.model_validate(evaluator).model_dump()
        evaluator['profile'].update(calibrated=False,evaluator_fingerprint=None,calibration_fingerprint=None)
    version=4 if 'literary' in roles else 3 if 'auditor' in roles else 2 if roles['writer']['settings'].get('low_rating_variant') else 1
    document=checked_document(dict(schema_version=version,name=name,language=story.language,roles=roles,evaluator=evaluator))
    return repo.role_profiles('save',document=document.model_dump(),profile_id=profile_id,expected_version=expected_version,
                              source_story_id=story_id,source_revision=expected_revision)


def effective_document(doc):
    """BUILD-EDITION-001-S11: an edition without the evaluator previews and applies a preset without it."""
    from . import build_edition
    return doc if build_edition.current().evaluator else doc.model_copy(update={'evaluator':None})


def export_profile(repo,profile_id,version):
    item=repo.role_profiles('read',profile_id=profile_id,version=version)
    doc=checked_document(item['document'])
    return doc.model_dump_json(indent=2)


def preview_profile(repo,story_id,profile_id,version,expected_revision):
    story=repo.get_story(story_id)
    if story.revision!=expected_revision:raise RevisionConflict('Налаштування твору вже змінено')
    item=repo.role_profiles('read',profile_id=profile_id,version=version)
    doc=effective_document(checked_document(item['document']))
    warnings=[]
    if doc.language and doc.language!=story.language:
        warnings.append(f'Комплект зроблено для твору мовою {doc.language}, а цей твір має мову {story.language}; власні промпти не перекладаються.')
    if doc.evaluator:
        validate_evaluation_settings(repo,doc.evaluator.model_copy(deep=True))
        from .evaluation.blocks import get_block
        block=get_block(repo,story_id,doc.evaluator.config)
        warnings.append('Evaluator переноситься без допуску калібрування; наявні блокування твору зберігаються.')
        if block:warnings.append('Оцінювач уже заблоковано для цього оповідання; застосування не зніме блокування.')
    return {'id':profile_id,'version':version,'name':doc.name,'expected_revision':expected_revision,
            'roles':{key:value.settings.model_dump() for key,value in doc.roles.items()},
            'evaluator':doc.evaluator.model_dump() if doc.evaluator else None,
            'prompts':{key:{'prompt':value.prompt.model_dump(),'prepare_prompt':value.prepare_prompt.model_dump() if value.prepare_prompt else None,
                            'stage_prompts':{stage:prompt.model_dump() for stage,prompt in value.stage_prompts.items()}} for key,value in doc.roles.items()},
            'warnings':warnings}


def apply_profile(repo,story_id,profile_id,version,expected_revision):
    preview_profile(repo,story_id,profile_id,version,expected_revision)
    doc=effective_document(checked_document(repo.role_profiles('read',profile_id=profile_id,version=version)['document']))
    updates={}
    for key,item in doc.roles.items():
        role=item.settings.model_copy(deep=True)
        for field,prompt in [('prompt_version_id',item.prompt),('prepare_prompt_version_id',item.prepare_prompt)]:
            if prompt and prompt.text is not None:
                ref=repo.save_version(story_id,None,'prompt',prompt.text,[],prompt_contract=prompt.contract)
                setattr(role,field,ref.id)
        for stage,prompt in item.stage_prompts.items():
            role.stage_prompt_version_ids[stage]=repo.save_version(story_id,None,'prompt',prompt.text,[],prompt_contract=prompt.contract).id
        updates[key]=role.model_dump()
    return repo.role_profiles('apply',story_id=story_id,profile_id=profile_id,version=version,
        expected_revision=expected_revision,roles=updates,evaluator=doc.evaluator.model_dump() if doc.evaluator else None)
