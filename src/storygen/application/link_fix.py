"""CONSISTENCY-FIX: the start of a fix the author agreed to in the preview."""
from ..authoring.comments import CommentPayload, comment_fingerprint, validate_comment_set
from ..authoring.fix_notes import over_limits
from ..domain import RevisionConflict
from ..generation.link_fix import (BAD_CHOICE, LOST, NOT_FITTING, PLAN_CHANGED, FixRefused, fix_plan, plan_digest,
                                   prose_material, require_verdict)
from ..run_models import Run, RunRequest
from ..storage.comment_store import LiteraryWrite

MODES = {'brief': 'stage', 'prose': 'rewrite'}
SAVED = 'Чернетку з коментарями збережено, але переписування не почалося; натисніть «Виправити автоматично» ще раз. Причина: '


def start_fix(repo, coordinator, scene_id: str, link: str, *, request_id: str, plan_fingerprint: str, selected: list[int],
              drop_lost_comments: bool) -> Run:
    existing = repo.find_run_by_request_id(request_id)
    if existing is not None:
        if existing.request.fix_verdict_id is None or (existing.request.scene_id, existing.request.mode) != (scene_id, MODES[link]):
            raise RevisionConflict('request_id уже використано для іншого запиту')
        return existing
    plan = fix_plan(repo, scene_id, link)
    if plan['plan_fingerprint'] != plan_fingerprint:
        raise RevisionConflict(PLAN_CHANGED)
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= {item['index'] for item in plan['items']}:
        raise FixRefused(BAD_CHOICE)
    if link == 'brief':
        view = repo.context_view(repo.get_scene(scene_id).story_id)
        verdict = require_verdict(view, scene_id, link)
        _same_plan(plan, view, view.get_scene(scene_id), verdict, None)
        return coordinator.enqueue(RunRequest(story_id=view.story.id, scene_id=scene_id, mode='stage', stage='brief', fix_verdict_id=verdict.id,
                                              fix_items=sorted(selected)), request_id)
    if plan['lost_comments'] and not drop_lost_comments:
        raise RevisionConflict(LOST)
    request = _save_draft(repo, scene_id, plan, sorted(selected))
    try:
        return coordinator.enqueue(request, request_id)
    except ValueError as refused:
        raise RevisionConflict(SAVED + str(refused)) from refused


def _same_plan(plan: dict, view, scene, verdict, material) -> None:
    """What is written comes from a second read: a change between the two is a change of the plan."""
    if plan_digest(view, scene, verdict, material, plan['model']) != plan['plan_fingerprint']:
        raise RevisionConflict(PLAN_CHANGED)


def _save_draft(repo, scene_id: str, plan: dict, selected: list[int]) -> RunRequest:
    """The draft that repeats the prose and its comments, in one transaction; the request that rewrites it."""
    view = repo.context_view(repo.get_scene(scene_id).story_id)
    scene, verdict = view.get_scene(scene_id), require_verdict(view, scene_id, 'prose')
    material = prose_material(repo, view, scene)
    _same_plan(plan, view, scene, verdict, material)
    unticked = [item for index, item in enumerate(verdict.discrepancies) if index not in selected]
    notes = material.notes([verdict.discrepancies[index] for index in selected], view.story.language, unticked)
    if over_limits(notes):
        raise FixRefused(NOT_FITTING)
    payload = CommentPayload.model_validate({'general': notes.general, 'comments': [c.model_dump(exclude={'marks'}) for c in notes.comments]})
    validate_comment_set(material.text, material.prose.content_format, payload)

    def still_stands(_draft, now):
        """Read again inside the transaction: a refusal here undoes the draft and its comments."""
        require_verdict(now, scene_id, 'prose', verdict.id)

    saved = repo.save_draft_with_comments(
        scene_id, material.text, material.prose.content_format, scene.revision, material.latest.revision if material.latest else 0, payload,
        expected_source_version_id=scene.heads.get('draft'), attempt_factory=still_stands,
        literary=LiteraryWrite(marks={c.id: c.marks for c in notes.comments}, copy_of=None if material.draft else material.prose.id))
    return RunRequest(story_id=scene.story_id, scene_id=scene_id, mode='rewrite', source_version_id=saved['version'].id,
                      comment_set_id=saved['comment_set'].id, comment_fingerprint=comment_fingerprint(saved['comment_set'], saved['version']),
                      fix_verdict_id=verdict.id)
