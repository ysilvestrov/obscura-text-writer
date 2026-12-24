"""LITERARY-EDITOR through MCP: a chat reviews a scene itself. The task holds one scene; the chat keeps the earlier ones in its
conversation. The answer goes through the same check of quotes, merging and write as a model's; no provider, no cost, no attempt."""
import hashlib
import json

from ..domain import RevisionConflict
from ..generation.literary_context import chat_instructions, chat_material
from ..generation.literary_material import NO_TEXT, OUTLINE, PENDING, UNREADABLE, skip_reason, working_text
from ..generation.literary_output import literary_violations, parse_literary
from ..generation.literary_plan import BIBLE, RUNNING
from ..generation.literary_review import apply_review
from ..generation.literary_series import series_block
from ..generation.literary_settings import INPUT_CHARS, literary_role
from ..rating.guard import enforce_rating
from .chat_stages import STALE_TASK, ChatStageRejected

STAGE = 'literary'
SKIPPED = {NO_TEXT: 'no_text', OUTLINE: 'outline', PENDING: 'pending', UNREADABLE: 'unreadable', BIBLE: 'bible'}


def _open(repo, scene_id: str):
    """(view, scene, its comment set, why it is not reviewed or None). The comments come first: a save of the author after
    them makes the write a conflict."""
    from ..generation.worker import MEMORY_BUILD_ACTIVE
    story_id = repo.get_scene(scene_id).story_id
    if any(run.request.mode == STAGE and run.state in MEMORY_BUILD_ACTIVE for run in repo.list_runs(story_id)):
        raise RevisionConflict(RUNNING)  # a save beside the call of the model would discard its paid answer
    notes = repo.get_comment_set(scene_id)
    view = repo.context_view(story_id)
    scene = view.get_scene(scene_id)
    return view, scene, notes, BIBLE if view.story.series_bible else skip_reason(repo, view, scene)


def _request(repo, view, scene, notes) -> tuple:
    """(working text, instructions, material, the earlier scenes, task fingerprint)."""
    enforce_rating(view, view.story, scene, STAGE)
    target = working_text(view, scene)
    role = literary_role(repo, view.story.id)
    series = series_block(view, view.story, scene, limit=role.max_input_chars if role else INPUT_CHARS)
    instructions = chat_instructions(view, view.story, role, series)
    material = chat_material(view.story, target, notes, series)
    before = sorted((item for item in view.list_scenes(view.story.id) if item.position < scene.position), key=lambda item: item.position)  # reading order
    earlier = [{'scene_id': text.scene_id, 'number': text.number, 'title': text.title, 'material': text.head, 'time': text.time}
               for item in before if (text := working_text(view, item))]
    times = json.dumps([[row['scene_id'], row['time']] for row in earlier], ensure_ascii=False)
    parts = [target.version_id, str(notes.revision if notes else 0), instructions, material, times]
    return target, instructions, material, earlier, hashlib.sha256('\0'.join(parts).encode('utf-8')).hexdigest()


def literary_task(repo, scene_id: str, offset: int = 0, max_chars: int = 20000) -> dict:
    """The instructions and the scene, in parts like `stage_task`; a scene that is not reviewed gives `skipped` with the reason."""
    view, scene, notes, reason = _open(repo, scene_id)
    if reason is not None:
        return {'scene_id': scene_id, 'stage': STAGE, 'skipped': SKIPPED[reason], 'message': reason}
    target, instructions, material, earlier, fingerprint = _request(repo, view, scene, notes)
    if offset < 0 or offset > len(material):
        raise ValueError(f'Зсув поза матеріалом: 0…{len(material)}')
    end = min(len(material), offset + max_chars)
    return {'scene_id': scene_id, 'stage': STAGE, 'revision': scene.revision, 'source': target.head, 'task_fingerprint': fingerprint,
            'instructions': instructions, 'material': material[offset:end], 'offset': offset,
            'next_offset': end if end < len(material) else None, 'total_chars': len(material),
            'content_sha256': hashlib.sha256(material.encode('utf-8')).hexdigest(), 'result_format': 'json',
            'earlier_scenes': earlier, 'warnings': []}


def literary_result(repo, scene_id: str, expected_fingerprint: str, text: str) -> dict:
    """The full list of notes of the chat in place of those of the last review of the scene; comments go only there.

    Quotes are looked up in the texts of all scenes as they are now: the chat may have read any of them."""
    from ..memory.carry import require_not_carrying
    require_not_carrying(repo, scene_id)  # MEMORY-CARRY: like the other chat stage results
    view, scene, notes, reason = _open(repo, scene_id)
    if reason is not None:
        raise RevisionConflict(STALE_TASK)  # get_stage_task says why
    target, _, _, _, fingerprint = _request(repo, view, scene, notes)
    if fingerprint != expected_fingerprint:
        raise RevisionConflict(STALE_TASK)
    try:
        answer = parse_literary(text)
    except ValueError as error:
        raise ChatStageRejected(str(error), {'violations': literary_violations(text)}) from None
    others = [found for item in view.list_scenes(view.story.id) if item.id != scene_id and (found := working_text(view, item))]
    done = apply_review(repo, target, [*others, target], answer.notes, scene_revision=scene.revision,
                        comments_revision=notes.revision if notes else 0)
    return {'state': 'completed', 'version_id': done.version_id, 'created_draft': done.created_draft,
            'revision': repo.get_scene(scene_id).revision, 'placed': done.placed, 'dropped': done.dropped, 'repeats': done.repeats,
            'repeats_dropped': done.repeats_dropped, 'unplaced': [item.model_dump() for item in done.unplaced]}
