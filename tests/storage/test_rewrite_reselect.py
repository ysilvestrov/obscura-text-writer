"""R23-APPLY-S04: the author changes the selection of a decided rewrite while the draft and the comments stand."""
import threading

import pytest

from storygen.authoring.comments import CommentPayload, NoteMark, comment_fingerprint
from storygen.authoring.literary_notes import quote_key
from storygen.domain import RevisionConflict, StageAttempt
from storygen.generation.assisted_writing import build_rewrite_context
from storygen.generation.rewrite_review import apply_selection, rewrite_preview, selection_preview
from storygen.generation.stages import execute_stage
from storygen.providers.streaming import GenerationEvent
from storygen.storage.comment_store import LiteraryWrite

ORIGINAL = 'Вечір був **тихим**. Вона йшла додому.'
FIRST = 'Вечір був **світлим**. Вона йшла додому.'
SECOND = 'Вечір був **тихим**. Вона поспішала додому.'
BOTH = 'Вечір був **світлим**. Вона поспішала додому.'
CLOSED = 'Цю пропозицію вже розглянуто, а чернетку чи коментарі відтоді змінено'
STALE_SOURCE = 'Початкова чернетка застаріла; поверніть її з історії версій або запустіть переписування знову'


class Writer:
    def stream(self, *_):
        yield GenerationEvent(type='delta', text=BOTH)
        yield GenerationEvent(type='terminal', finish_reason='stop')


def choose(repo, scene, attempt, groups, split=()):
    """Apply the whole groups with these numbers, as the panel does."""
    p = rewrite_preview(repo, scene.id, attempt.id)
    indices = [index for group in groups for index in p['groups'][group]['indices']]
    return apply_selection(repo, scene.id, attempt.id, indices, p['expected_revision'], p['proposal_fingerprint'], p['expected_comments_revision'], split)


def draft(repo, scene):
    return repo.read_text(repo.get_scene(scene.id).heads['draft'])


def save(repo, scene, text, general='', comments=(), **extra):
    current, notes = repo.get_scene(scene.id), repo.get_comment_set(scene.id)
    return repo.save_draft_with_comments(scene.id, text, 'markdown', current.revision, notes.revision,
        CommentPayload.model_validate({'general': general, 'comments': list(comments)}), expected_source_version_id=current.heads['draft'], **extra)


def decisions(repo, attempt):
    return repo.get_attempt(attempt.id).context['rewrite_decisions']


def state(repo, scene, attempt):
    current, stored = repo.get_scene(scene.id), repo.get_attempt(attempt.id)
    return (current.model_dump(), stored.model_dump(), repo.get_comment_set(scene.id).model_dump(), len(repo.list_versions(scene.story_id, scene.id)))


def assert_closed(repo, scene, attempt):
    p = rewrite_preview(repo, scene.id, attempt.id)
    assert (p['can_apply'], p['reason']) == (False, CLOSED)
    before = state(repo, scene, attempt)
    with pytest.raises(RevisionConflict, match=CLOSED):
        choose(repo, scene, attempt, [1])
    assert state(repo, scene, attempt) == before


def second_proposal(repo, scene, source, request):
    notes = repo.get_comment_set(scene.id)
    request = request.model_copy(update={'comment_set_id': notes.id, 'comment_fingerprint': comment_fingerprint(notes, source)})
    return execute_stage(repo, scene.id, 'rewrite', build_rewrite_context(repo, request), Writer(), threading.Event(), lambda _: None)


# When the selection may change (§2)

def test_a_rejected_proposal_can_be_accepted_afterwards(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [])
    p = rewrite_preview(repo, scene.id, attempt.id)
    assert (p['can_apply'], p['reason'], p['expected_comments_revision']) == (True, None, 1)
    result = choose(repo, scene, attempt, [0])
    assert draft(repo, scene) == FIRST
    assert [item['result_version_id'] for item in decisions(repo, attempt)] == [None, result['version'].id]
    assert repo.get_comment_set(scene.id).general == ''


def test_a_new_selection_replaces_the_previous_result(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    first = choose(repo, scene, attempt, [0])['version']
    p = rewrite_preview(repo, scene.id, attempt.id)
    assert (p['can_apply'], p['expected_comments_revision'], p['original']) == (True, 2, ORIGINAL)
    second = choose(repo, scene, attempt, [1])['version']
    current = repo.get_scene(scene.id)
    assert repo.read_text(second.id) == SECOND
    assert (current.heads['draft'], current.head_revisions['draft']) == (second.id, 3)
    assert repo.get_comment_set(scene.id).revision == 3
    assert [item['result_version_id'] for item in decisions(repo, attempt)] == [first.id, second.id]
    assert repo.get_attempt(attempt.id).result_version_id == second.id
    assert not repo.get_version(second.id).stale


def test_a_manual_edit_closes_the_selection(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [0])
    save(repo, scene, FIRST + ' Кінець.')
    assert_closed(repo, scene, attempt)


def test_an_edit_undone_by_restoring_the_version_keeps_it_closed(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    accepted = choose(repo, scene, attempt, [0])['version']
    save(repo, scene, FIRST + ' Кінець.')
    repo.set_head(scene.id, 'draft', accepted.id, repo.get_scene(scene.id).revision)
    assert_closed(repo, scene, attempt)


def test_a_new_comment_on_the_accepted_text_closes_it_until_removed(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [0])
    save(repo, scene, FIRST, general='Додати деталей.')
    assert_closed(repo, scene, attempt)
    save(repo, scene, FIRST)
    assert rewrite_preview(repo, scene.id, attempt.id)['can_apply'] is True
    choose(repo, scene, attempt, [1])
    assert draft(repo, scene) == SECOND
    assert repo.get_comment_set(scene.id).revision == 5


def test_a_comment_changed_after_rejecting_closes_it(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [])
    save(repo, scene, ORIGINAL, general='Інша вказівка.', comments=[item.model_dump() for item in notes.comments])
    assert_closed(repo, scene, attempt)


def test_a_changed_dependency_refuses_with_the_context_reason(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [])
    repo.update_scene_plan(scene.id, 'Прогулянка садом.', repo.get_scene(scene.id).revision)
    p = rewrite_preview(repo, scene.id, attempt.id)
    assert (p['can_apply'], p['reason']) == (False, 'Контекст змінився; перегляньте джерела пропозиції')


def test_an_older_rejected_proposal_closes_the_newer_one(rewrite_case):
    repo, scene, source, notes, _, request = rewrite_case
    older = second_proposal(repo, scene, source, request)
    choose(repo, scene, older, [])
    newer = second_proposal(repo, scene, source, request)
    choose(repo, scene, older, [0])
    assert draft(repo, scene) == FIRST
    p = rewrite_preview(repo, scene.id, newer.id)
    assert (p['can_apply'], p['reason']) == (False, 'Чернетку змінено; результат доступний лише як альтернатива')


def test_a_stale_comments_revision_is_refused(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [0])
    p = rewrite_preview(repo, scene.id, attempt.id)
    with pytest.raises(RevisionConflict, match='Сцену, коментарі або пропозицію змінено'):
        selection_preview(repo, scene.id, attempt.id, [], p['expected_revision'], p['proposal_fingerprint'], 1)


# What a repeated decision writes (§4)

def test_clearing_every_box_returns_the_same_version_and_its_comments(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    accepted = choose(repo, scene, attempt, [0])['version']
    prose = repo.save_version(scene.story_id, scene.id, 'manual', 'Проза.', [accepted.id])
    versions = len(repo.list_versions(scene.story_id, scene.id))
    before = repo.get_scene(scene.id)
    result = choose(repo, scene, attempt, [])
    current, returned = repo.get_scene(scene.id), repo.get_comment_set(scene.id)
    assert result['version'] is None and result['scene'].heads['draft'] == source.id
    assert (current.heads['draft'], current.head_revisions['draft'], current.revision) == (source.id, 3, before.revision + 1)
    assert len(repo.list_versions(scene.story_id, scene.id)) == versions
    assert (returned.revision, returned.source_version_id, returned.general, returned.comments) == (3, source.id, notes.general, notes.comments)
    assert [item['result_version_id'] for item in decisions(repo, attempt)] == [accepted.id, None]
    assert repo.get_attempt(attempt.id).result_version_id is None
    assert repo.get_version(prose.id).stale is True


def test_accept_and_return_can_be_repeated(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    for groups, text in (([0], FIRST), ([], ORIGINAL), ([0, 1], BOTH), ([], ORIGINAL)):
        choose(repo, scene, attempt, groups)
        assert draft(repo, scene) == text
    assert repo.get_scene(scene.id).head_revisions['draft'] == 5
    assert repo.get_comment_set(scene.id).revision == 5
    assert len(decisions(repo, attempt)) == 4
    assert rewrite_preview(repo, scene.id, attempt.id)['can_apply'] is True


@pytest.mark.parametrize('groups', [[], [0]])
def test_the_same_selection_writes_nothing(rewrite_proposal, groups):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, groups)
    before = state(repo, scene, attempt)
    files = sorted(path.name for path in (repo.root / 'stories').rglob('*.txt'))
    result = choose(repo, scene, attempt, groups)
    assert result['version'] is None
    assert state(repo, scene, attempt) == before
    assert sorted(path.name for path in (repo.root / 'stories').rglob('*.txt')) == files


def test_a_split_alone_adds_a_decision_and_keeps_the_version(tmp_path):
    from tests.web.test_edit_split_selection import CANDIDATE, rewrite_case_with
    repo, scene, _, attempt = rewrite_case_with(tmp_path)
    accepted = choose(repo, scene, attempt, [0])['version']
    memory = repo.save_version(scene.story_id, scene.id, 'manual', 'Проза.', [accepted.id])
    before, notes = repo.get_scene(scene.id), repo.get_comment_set(scene.id)
    result = choose(repo, scene, attempt, [0], [0])
    assert result['version'] is None
    assert (repo.get_scene(scene.id), repo.get_comment_set(scene.id), draft(repo, scene)) == (before, notes, CANDIDATE)
    assert [(item['split_groups'], item['result_version_id']) for item in decisions(repo, attempt)] == [([], accepted.id), ([0], accepted.id)]
    assert repo.get_attempt(attempt.id).result_version_id == accepted.id
    assert repo.get_version(memory.id).stale is False
    assert rewrite_preview(repo, scene.id, attempt.id)['can_apply'] is True


def test_marks_return_and_dismissals_of_both_texts_stay(rewrite_case):
    from tests.generation.test_literary_review import mine
    repo, scene, source, _, _, request = rewrite_case

    def mark(quote):
        return NoteMark(kind='note', key=quote_key(quote), quote=quote, title=quote, origin_scene_id=scene.id, reading='scene')

    def review(text, quotes):
        save(repo, scene, text, general='Стисліше.', comments=[mine(text, quote, quote) for quote in quotes],
             literary=LiteraryWrite(marks={quote: [mark(quote)] for quote in quotes}))
    review(ORIGINAL, ['Вечір був', 'йшла'])
    save(repo, scene, ORIGINAL, general='Стисліше.', comments=[mine(ORIGINAL, 'йшла', 'йшла')], author_save=True)
    recorded = repo.get_comment_set(scene.id)
    assert ([item.quote for item in recorded.dismissed], recorded.comments[0].marks) == (['Вечір був'], [mark('йшла')])
    attempt = second_proposal(repo, scene, source, request)
    choose(repo, scene, attempt, [0])
    review(FIRST, ['додому', 'світлим'])
    save(repo, scene, FIRST, author_save=True)
    choose(repo, scene, attempt, [0, 1])
    assert [item.quote for item in repo.get_comment_set(scene.id).dismissed] == ['Вечір був', 'додому', 'світлим']
    choose(repo, scene, attempt, [])
    returned = repo.get_comment_set(scene.id)
    assert (returned.general, returned.comments) == (recorded.general, recorded.comments)
    assert [item.quote for item in returned.dismissed] == ['Вечір був', 'додому']


def set_outline(repo, scene, value):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        current = repo._active_scene(db, scene.id)
        current.outline_mode = value
        repo._save_scene(db, current)


@pytest.mark.parametrize('mode', [True, False])
def test_returning_the_draft_restores_the_outline_mode(rewrite_proposal, mode):
    repo, scene, source, notes, attempt = rewrite_proposal
    set_outline(repo, scene, mode)
    choose(repo, scene, attempt, [0])
    choose(repo, scene, attempt, [1])
    assert repo.get_scene(scene.id).outline_mode is False
    choose(repo, scene, attempt, [])
    assert repo.get_scene(scene.id).outline_mode is mode
    assert [item.get('outline_mode_before') for item in decisions(repo, attempt)] == [mode, None, None]


def test_a_decision_made_before_the_update_keeps_the_mode_off(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    set_outline(repo, scene, True)
    choose(repo, scene, attempt, [0])
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        old = repo._get(db, 'stage_attempts', attempt.id, StageAttempt)
        del old.context['rewrite_decisions'][0]['outline_mode_before']
        db.execute('UPDATE stage_attempts SET payload=? WHERE id=?', (old.model_dump_json(), old.id))
    choose(repo, scene, attempt, [])
    assert (draft(repo, scene), repo.get_scene(scene.id).outline_mode) == (ORIGINAL, False)


def test_a_stale_original_is_not_returned(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [0])
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("UPDATE versions SET payload=json_set(payload,'$.stale',json('true')) WHERE id=?", (source.id,))
    before = state(repo, scene, attempt)
    with pytest.raises(RevisionConflict, match=STALE_SOURCE):
        choose(repo, scene, attempt, [])
    assert state(repo, scene, attempt) == before


def test_a_failed_return_rolls_everything_back(rewrite_proposal, monkeypatch):
    import storygen.storage.rewrite_store as store
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [0])
    before = state(repo, scene, attempt)

    def fail(*_):
        raise ValueError('injected failure')
    monkeypatch.setattr(store, '_insert_comment_set', fail)
    with pytest.raises(ValueError, match='injected'):
        choose(repo, scene, attempt, [])
    assert state(repo, scene, attempt) == before
