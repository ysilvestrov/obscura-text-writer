"""ONBOARDING (spec 2026-12-05 §5), final review I-4: a ranged character search really run — paused, resumed, accepted,
then a second pass over the rest of the book that sees the accepted cards."""
from storygen.characters.extract_accept import AcceptRequest, accept_proposal
from storygen.characters.extract_plan import extract_plan
from storygen.generation.worker import RunCoordinator
from storygen.run_models import RunRequest
from tests.generation.test_audit_run import drive
from tests.generation.test_extract_run import EMPTY, OLYA, Script, book, groups, proposal


def ranged(repo, story, gateway, first, last, request_id):
    worker = RunCoordinator(repo, gateway_factory=lambda _: gateway)
    seen = extract_plan(repo, story.id, 1000, scene_range=(first.id, last.id))['plan_fingerprint']
    run = worker.enqueue(RunRequest(story_id=story.id, mode='character_extract', group_words=1000, extract_plan_fingerprint=seen,
                                    extract_from_scene_id=first.id, extract_until_scene_id=last.id), request_id)
    return worker, run


def test_resume_keeps_range(tmp_path):
    repo, story, scenes = book(tmp_path, 600, 600, 600)
    holder = {}
    gateway = Script(OLYA, EMPTY, during={0: lambda: holder['worker'].pause(holder['run'])})
    worker, run = ranged(repo, story, gateway, scenes[0], scenes[1], 'first')
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert run.state == 'paused' and run.checkpoint['pending'] == [[scenes[1].id]]
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert groups(gateway) == [[scenes[0].id], [scenes[1].id]]  # the third scene, outside the range, is never read
    assert set(proposal(run)['source']['scenes']) == {scenes[0].id, scenes[1].id}


def test_second_pass_sees_accepted_cards(tmp_path):
    repo, story, scenes = book(tmp_path, 600, 600, 600)
    worker, run = ranged(repo, story, Script(OLYA), scenes[0], scenes[0], 'first')
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    found = proposal(run)
    accept_proposal(repo, story.id, AcceptRequest(run_id=run.id, fingerprint=found['fingerprint'],
                                                  cards=[{'key': found['cards'][0]['key'], 'names': []}]))
    assert extract_plan(repo, story.id, 1000, scene_range=(scenes[1].id, scenes[2].id))['cards_count'] == 1
    gateway = Script(EMPTY)
    worker, run = ranged(repo, story, gateway, scenes[1], scenes[2], 'rest')
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert groups(gateway)[0][0] == scenes[1].id and 'Оля' in gateway.contexts[0].user_text
