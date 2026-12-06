"""Prepare the first or remaining chapters for the onboarding chat clients."""

NO_REST = 'Після перших розділів у книзі немає сцен'


def stage(action: str) -> str:
    return 'character_extract' if action.endswith('extract') else 'memory'


def _ranges(repo, story_id: str):
    from .first_scenes import first_scenes
    view = repo.context_view(story_id)
    scenes = sorted((s for s in view.list_scenes(story_id) if not s.trashed_at), key=lambda s: s.position)
    chosen = first_scenes(view)
    rest = [scene.id for scene in scenes if scene.id not in set(chosen)]
    return view, chosen, rest


def prepare(repo, story_id: str, action: str, restart: bool = False, *,
            memory_mode_error: str) -> dict:
    """Open or continue the chat search over the first chapters or the rest (`session`), or set the memory limit to the last
    first chapter or the end of the book, filling the scene casts (`limit`)."""
    from ..application.chat_extract import open_session
    from ..application.chat_memory import load_limit, set_limit
    from ..characters.extract_plan import DEFAULT_GROUP_WORDS, extract_plan
    from .wizard import NO_SCENES
    view, chosen, rest = _ranges(repo, story_id)
    if not chosen:
        raise ValueError(NO_SCENES)
    if action.startswith('rest_') and not rest:
        raise ValueError(NO_REST)
    if stage(action) == 'character_extract':
        span = (chosen[0], chosen[-1]) if action == 'extract' else (rest[0], rest[-1])
        plan = extract_plan(repo, story_id, DEFAULT_GROUP_WORDS, view, span, executor='chat')
        if not plan['ready']:
            raise ValueError(plan['reason'])
        return {'session': open_session(repo, story_id, from_scene_id=span[0], until_scene_id=span[1],
                                        plan_fingerprint=plan['plan_fingerprint'], restart=restart)}
    if repo.get_story(story_id).writing_mode == 'obscura':  # the bridge refuses the chat's memory tasks in this mode
        raise ValueError(memory_mode_error)
    until = chosen[-1] if action == 'memory' else None
    return {'limit': set_limit(repo, story_id, until, load_limit(repo, story_id).revision)}
