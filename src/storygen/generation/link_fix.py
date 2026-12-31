"""CONSISTENCY-FIX: the plan of a fix of one link by the findings of the auditor.

Read-only: nothing is written and no model is called. `application.link_fix` starts the run the author agreed to."""
import hashlib
import json
from dataclasses import dataclass

from ..authoring.comments import Comment
from ..authoring.fix_notes import FixNotes, over_limits, place_findings, without_findings
from ..domain import RevisionConflict
from ..storage.links import link_state
from ..writing_mode import AUTHOR_WRITES
from .context_labels import label
from .literary_material import PENDING, WorkingText

LINK_CHANGED = 'Зв’язок сцени змінився; оновіть сторінку'
PLAN_CHANGED = 'План виправлення змінився; перегляньте його знову'
NO_FINDINGS = 'Ревізор не назвав розбіжностей, які можна виправити'
BRIEF_FIRST = 'Спершу виправте або затвердьте завдання сцени'
FIX_RUNNING = 'Це виправлення вже виконується'
NOT_FITTING = 'Зауваження не вміщуються в межі коментарів чернетки; зніміть частину'
LOST = 'Частина коментарів чернетки не має місця в прозі; погодьтеся їх прибрати'
PENDING_FIX = 'Прийміть або відхиліть виправлене завдання'
REVIEW_BRIEF = 'Перегляньте виправлене завдання: прийміть або відхиліть його'
NO_CHANGE = 'Драматург не змінив завдання'
BAD_CHOICE = 'Оберіть зауваження з плану виправлення'
ROLES = {'brief': 'planner', 'prose': 'writer'}
ACTIVE = frozenset({'queued', 'running', 'pause_requested', 'cancellation_requested'})


class FixRefused(ValueError):
    """The request does not fit the plan (422); nothing was written."""


def require_verdict(view, scene_id: str, link: str, verdict_id: str | None = None):
    """The auditor's discrepancy that stands on the link now, the one with `verdict_id` when it is given."""
    state = link_state(view, scene_id, link)
    verdict = view.link_verdicts.get((scene_id, link, state.fingerprint))
    if (state.status, state.source) != ('discrepancy', 'auditor') or verdict_id is not None and verdict.id != verdict_id:
        raise RevisionConflict(LINK_CHANGED)
    return verdict


@dataclass(frozen=True)
class ProseMaterial:
    """What the draft of a fix is made of: the text of the prose, and the comments that found their place in it."""
    prose: object
    draft: object | None  # the current draft when it already has this very text
    text: str
    latest: object | None  # the comment set of the scene
    kept: list[Comment]
    lost: list[Comment]

    def before(self, findings, language: str) -> tuple[list[Comment], str]:
        """The comments and the general instruction without what an earlier fix wrote for these findings."""
        return without_findings(self.kept, self.latest.general if self.latest else '', findings, language)

    def notes(self, findings, language: str, dropped=()) -> FixNotes:
        return place_findings(self.text, self.prose.content_format, findings, *self.before(dropped, language), language)


def prose_material(repo, view, scene) -> ProseMaterial:
    from ..storage.outline import is_outline
    from .literary_review import _on_target
    prose, text = view.get_version(scene.heads['prose']), view.read_text(scene.heads['prose'])
    draft = view.get_version(scene.heads['draft']) if scene.heads.get('draft') else None
    same = (draft is not None and draft.complete and not is_outline(draft)
            and (draft.sha256, draft.content_format) == (prose.sha256, prose.content_format))
    latest = repo.get_comment_set(scene.id)
    target = WorkingText(scene.id, scene.position + 1, scene.title, 'prose', draft.id if same else prose.id, prose.content_format, text)
    moved = _on_target(repo, latest, latest.comments, target) if latest else []
    return ProseMaterial(prose, draft if same else None, text, latest, [c for c in moved if c.anchor.state == 'valid'],
                         [c for c in moved if c.anchor.state != 'valid'])


def fix_runs(repo, story_id: str, verdict_id: str) -> bool:
    return any(run.request.fix_verdict_id == verdict_id and run.state in ACTIVE for run in repo.list_runs(story_id))


def brief_fix_parts(view, scene, request) -> tuple[list[str], dict[str, str]]:
    """The end of the Plotter's request that fixes the current brief, and its marks for the answer. The old brief is no
    dependency of the new one: the acceptance itself would make the new brief stale."""
    language, verdict = view.get_story(scene.story_id).language, require_verdict(view, scene.id, 'brief', request.fix_verdict_id)
    if not set(request.fix_items) <= set(range(len(verdict.discrepancies))):
        raise FixRefused(BAD_CHOICE)
    findings = [verdict.discrepancies[index].model_dump(include={'text', 'quote'}) for index in request.fix_items]
    brief_id = scene.heads['brief']
    return ([label('brief_fix_rule', language), label('brief_fix_current', language) + '\n' + view.read_text(brief_id),
             label('brief_fix_findings', language) + '\n' + json.dumps(findings, ensure_ascii=False)],
            {'brief_fix_verdict_id': verdict.id, 'brief_fix_source_id': brief_id})


def same_brief(current: str, answer) -> bool:
    """Whether the answer (`WritersBrief`) repeats the current brief; one the model cannot be compared with is a change.
    What the current brief once proposed is decided: the answer is told to propose nothing."""
    from .models import WritersBrief
    try:
        before = WritersBrief.model_validate_json(current)
    except ValueError:
        return False
    return (before.model_copy(update={'introduced': sorted(before.introduced or []), 'proposed_changes': []})
            == answer.model_copy(update={'introduced': sorted(answer.introduced or [])}))


def _brief_readiness(repo, view, scene, verdict) -> dict:
    """The checks and the price of the stage itself, with the request of the fix."""
    from ..run_models import RunRequest
    from ..storage.brief_fix import pending_brief_fix
    from .readiness import preview
    ready = preview(repo, RunRequest(story_id=scene.story_id, scene_id=scene.id, mode='stage', stage='brief', fix_verdict_id=verdict.id,
                                     fix_items=list(range(len(verdict.discrepancies)))), view=view)
    return {**ready, 'reason': PENDING_FIX if pending_brief_fix(repo, scene.id) else ready['reason']}


def _prose_refusal(repo, view, scene) -> str | None:
    from ..memory.carry import carry_blocks, carry_refused
    from ..storage.literary_store import awaits_author
    from .literary_plan import RUNNING
    if view.story.writing_mode == 'author':
        return AUTHOR_WRITES
    if link_state(view, scene.id, 'brief').status == 'discrepancy' or view.is_stale(scene.heads['brief']):
        return BRIEF_FIRST
    if awaits_author(repo, scene):
        return PENDING
    if any(run.request.mode == 'literary' and run.state in ACTIVE for run in repo.list_runs(view.story.id)):
        return RUNNING
    return str(carry_refused(view, scene.id)) if carry_blocks(view, scene.id) else None


def _role(repo, view, scene, link: str):
    from ..authoring.blueprints import get_role_settings
    from .role_routing import settings_for
    name = ROLES[link]
    settings = get_role_settings(repo, view.story.id).get(name)
    if settings is None or not settings.provider.model.strip():
        return None, 'Роль не налаштовано: ' + name
    return settings_for(settings, name, view.story, scene), None


def plan_digest(view, scene, verdict, material: ProseMaterial | None, plan: dict) -> str:
    from .audit_cost import agreed_cost
    value = [verdict.id, verdict.fingerprint, scene.revision, scene.heads, plan['model'], agreed_cost(plan['cost']), plan['calls'],
             material.latest.revision if material and material.latest else 0]
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def fix_plan(repo, scene_id: str, link: str, fingerprint: str | None = None) -> dict:
    """What a fix of the link would do. `fingerprint` — the state of the link the author pressed the button on."""
    from .audit_cost import CLOUD, empty, plan_bound, role_calls
    view = repo.context_view(repo.get_scene(scene_id).story_id)
    scene = view.get_scene(scene_id)
    result = {'ready': False, 'reason': None, 'plan_fingerprint': None, 'items': [], 'model': None, 'cost': empty(), 'calls': 0, 'warnings': []}
    try:
        verdict = require_verdict(view, scene_id, link)
    except RevisionConflict as changed:
        return {**result, 'reason': str(changed)}
    if fingerprint is not None and verdict.fingerprint != fingerprint:
        return {**result, 'reason': LINK_CHANGED}
    if not verdict.discrepancies:
        return {**result, 'reason': NO_FINDINGS}
    material, places = None, [None] * len(verdict.discrepancies)
    if link == 'prose':
        material = prose_material(repo, view, scene)
        notes = material.notes(verdict.discrepancies, view.story.language)
        places = notes.places
        if over_limits(notes):
            result['warnings'].append(NOT_FITTING)
        draft = view.get_version(scene.heads['draft']) if scene.heads.get('draft') else None
        from ..storage.outline import is_outline
        kept, general = material.before(verdict.discrepancies, view.story.language)
        result.update(copies_prose=material.draft is None, kept_comments=len(kept), kept_general=general,
                      draft_newer=bool(draft and material.draft is None and not is_outline(draft) and draft.created_at > material.prose.created_at),
                      lost_comments=[{'instruction': c.instruction, 'quote': c.anchor.display_quote} for c in material.lost])
    result['items'] = [{'index': index, 'text': item.text, 'quote': item.quote, 'place': place}
                       for index, (item, place) in enumerate(zip(verdict.discrepancies, places))]
    settings, result['reason'] = _role(repo, view, scene, link)
    if settings is None:
        return result
    result['model'] = settings.provider.model_dump(include={'provider', 'model'})
    if link == 'brief':
        stage = _brief_readiness(repo, view, scene, verdict)
        result.update(cost=stage.get('cost', result['cost']), calls=stage.get('calls', 0), warnings=stage.get('warnings', []), reason=stage['reason'])
    else:
        result.update(cost=plan_bound(repo, [role_calls(settings, 1, stage='rewrite')]), calls=1, reason=_prose_refusal(repo, view, scene))
    if result['reason'] is None and fix_runs(repo, view.story.id, verdict.id):
        result['reason'] = FIX_RUNNING
    if result['reason'] is None and settings.provider.provider in CLOUD and \
            repo.billing('summary', scope='story:' + view.story.id)['limit_nanos'] is None:
        from ..characters.extract_plan import NO_BUDGET_LIMIT
        result['reason'] = NO_BUDGET_LIMIT
    if result['reason'] is None:
        result.update(ready=True, plan_fingerprint=plan_digest(view, scene, verdict, material, result))
    return result
