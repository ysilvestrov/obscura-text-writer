"""Test helpers of the onboarding wizard."""
from storygen.onboarding.wizard import load_record, save_record


def dismiss_wizard(repo):
    """Mark the wizard closed, so an empty library shows the library, as before the wizard (Review Focus 1)."""
    record = load_record(repo)
    return save_record(repo, record.model_copy(update={'dismissed_at': '2026-12-05T00:00:00+00:00'}), record.revision)


def imported_book(repo, scenes, rating=0, title='Пірс на світанку'):
    """A book as the wizard's import makes it: `scenes` are (title, prose, words); the route applied after the commit."""
    from datetime import datetime, timezone

    from storygen.domain import ContentRating, ManuscriptImportOrigin, StoryCreate
    from storygen.onboarding.route import apply_route, load_route
    from storygen.storage.manuscript_store import publish_manuscript
    origin = ManuscriptImportOrigin(file_name='pirs.md', file_sha256='c' * 64, imported_at=datetime.now(timezone.utc))
    story, made = publish_manuscript(repo, StoryCreate(title=title, content_rating=ContentRating(sexual=rating, violence=0, themes=0)),
                                     [(name, text, 'markdown', None, words) for name, text, words in scenes], origin, False)
    if load_route(repo) is not None:
        apply_route(repo, story.id)
    return repo.get_story(story.id), [repo.get_scene(scene.id) for scene in made]


def proposal_run(repo, story, scenes, cards=None, casts=None, **extra):
    """A finished character search whose proposal still matches the book (the wizard's `review`); `extra` adds keys
    to the proposal (a proposal published before `scope` has none); `scope='places'` is a pass over places, as its run says."""
    from storygen.domain import new_id
    from storygen.generation.extract_run import proposal_fingerprint
    from storygen.run_models import Run, RunRequest
    quote = lambda scene, text: {'version_id': scene.heads['prose'], 'scene_id': scene.id, 'quote': text}
    proposal = {'cards': cards if cards is not None else [{'key': 'n1', 'name': 'Марко', 'other_names': [{'name': 'Марк', 'suggested': True}],
                                                          'quotes': [quote(scenes[0], 'Марко махнув їй з човна')], 'first_scene_id': scenes[0].id}],
                'name_updates': [], 'protagonist': {'ref': 'A', 'scores': [1.0]},
                'casts': casts if casts is not None else [{'scene_id': scenes[0].id, 'mode': 'set', 'participants': ['A', 'n1']},
                                                          {'scene_id': scenes[1].id, 'mode': 'set', 'participants': ['n1']}],
                'locations': [{'scene_id': scenes[0].id, 'mode': 'set', 'places': [{'ref': 'l1', 'path': 'Пірс', 'new': True, 'suggested': True}]}],
                'skipped_scenes': [], 'calls': 1, 'partial': False, 'cost_usd': None,
                'source': {'scenes': {s.id: {'version_id': s.heads['prose'], 'sha256': repo.get_version(s.heads['prose']).sha256} for s in scenes},
                           'start_cards_version_id': repo.get_story(story.id).characters_version_id, 'group_words': 5000},
                **extra}
    proposal['fingerprint'] = proposal_fingerprint(proposal)
    run, _ = repo.enqueue_run(Run(id=new_id(), story_id=story.id, request_id='extract-' + new_id(), state='completed', tasks=[],
                                  request=RunRequest(story_id=story.id, mode='character_extract', group_words=5000,
                                                     extract_scope=extra.get('scope', 'all')),
                                  checkpoint={'phase': 'done', 'proposal': proposal}))
    return run


def current_memory(repo, scene, fact='Олена чекає на пірсі, Марко пливе до неї.', quote='Марко махнув їй з човна'):
    """Save a memory built from the scene's current prose, so the scene needs no rebuild."""
    import json

    from storygen.memory.service import save_scene_memory
    scene = repo.get_scene(scene.id)
    prose_id = scene.heads['prose']
    save_scene_memory(repo, scene.id, json.dumps({'source_prose_ids': [prose_id], 'facts': [
        {'text': fact, 'source_version_id': prose_id, 'quote': quote}]}, ensure_ascii=False), scene.revision)
    return repo.get_scene(scene.id)
