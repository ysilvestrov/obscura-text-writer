"""EDIT-SENTENCE-GROUPS-S07: the author's own sentences inside an accepted rewrite — one draft, one decision."""
import pytest

from storygen.domain import RevisionConflict, VersionRef
from storygen.generation.rewrite_review import apply_selection, rewrite_preview, selection_preview
from storygen.sentence_groups import SPLIT_ERROR, VARIANT_ERROR, VARIANT_SAME_ERROR
from storygen.storage.integrity import check_integrity

ORIGINAL = 'Вечір був **тихим**. Вона йшла додому.'
FIRST = 'Вечір був **світлим**. Вона йшла додому.'
MINE = 'Вона бігла додому.'  # proposal: «Вона поспішала додому.»
WITH_FIRST = 'Вечір був **світлим**. Вона бігла додому.'
ALONE = 'Вечір був **тихим**. Вона бігла додому.'


def keys(repo, scene, attempt):
    return [group['indices'][0] for group in rewrite_preview(repo, scene.id, attempt.id)['groups']]


def choose(repo, scene, attempt, groups=(), variants=None, split=(), revision=None, call=apply_selection):
    """Whole groups by their number and the author's sentences ({group number: text}), as the panel sends them."""
    p = rewrite_preview(repo, scene.id, attempt.id)
    indices = [index for group in groups for index in p['groups'][group]['indices']]
    named = {str(p['groups'][group]['indices'][0]): text for group, text in (variants or {}).items()}
    return call(repo, scene.id, attempt.id, indices, p['expected_revision'] if revision is None else revision, p['proposal_fingerprint'],
                p['expected_comments_revision'], [p['groups'][group]['indices'][0] for group in split], named)


def draft(repo, scene):
    return repo.get_version(repo.get_scene(scene.id).heads['draft'])


def decisions(repo, attempt):
    return repo.get_attempt(attempt.id).context.get('rewrite_decisions', [])


def state(repo, scene, attempt):
    return (repo.get_scene(scene.id).model_dump(), repo.get_attempt(attempt.id).model_dump(), repo.get_comment_set(scene.id).model_dump(),
            [version.id for version in repo.list_versions(scene.story_id, scene.id)], sorted(p.name for p in repo.root.rglob('*.txt')))


def set_outline_mode(repo, scene, value):
    with repo.db.connection() as db:
        current = repo.get_scene(scene.id)
        current.outline_mode = value
        repo._save_scene(db, current)


def test_a_variant_and_a_selected_change_make_one_draft(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    before = len(repo.list_versions(scene.story_id, scene.id))
    assert choose(repo, scene, attempt, [0], {1: MINE}, call=selection_preview)['text'] == WITH_FIRST
    result = choose(repo, scene, attempt, [0], {1: MINE})
    ref = draft(repo, scene)
    assert (result['version'].id, repo.read_text(ref.id), ref.kind, ref.stale) == (ref.id, WITH_FIRST, 'draft', False)
    assert [WITH_FIRST[left:right] for left, right in ref.author_words] == ['бігла']
    assert len(repo.list_versions(scene.story_id, scene.id)) == before + 1
    (decision,) = decisions(repo, attempt)
    key = keys(repo, scene, attempt)[1]
    assert (decision['author_variants'], decision['result_version_id']) == ({str(key): MINE}, ref.id)
    assert (repo.get_comment_set(scene.id).general, repo.get_comment_set(scene.id).comments) == ('', [])
    assert check_integrity(repo.root).issues == []


def test_only_a_variant_is_not_a_rejection(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [], {1: MINE})
    assert repo.read_text(draft(repo, scene).id) == ALONE
    assert decisions(repo, attempt)[0]['selected_indices'] == []


def test_a_variant_that_only_drops_words_marks_nothing(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [], {1: 'Вона поспішала.'})
    ref = draft(repo, scene)
    assert (repo.read_text(ref.id), 'author_words' in ref.model_dump()) == ('Вечір був **тихим**. Вона поспішала.', False)


def test_a_variant_with_a_new_paragraph_is_kept_as_typed(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    text = 'Вечір був **світлим**. Вона бігла.\n\nДодому.'
    choose(repo, scene, attempt, [0], {1: 'Вона бігла.\n\nДодому.'})
    ref = draft(repo, scene)
    assert repo.read_text(ref.id) == text
    assert [text[left:right] for left, right in ref.author_words] == ['бігла', 'Додому']
    assert decisions(repo, attempt)[0]['author_variants'] == {str(keys(repo, scene, attempt)[1]): 'Вона бігла.\n\nДодому.'}
    assert check_integrity(repo.root).issues == []


def test_a_decision_without_variants_keeps_its_old_shape(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [0])
    assert 'author_variants' not in decisions(repo, attempt)[0]


def test_the_same_choice_writes_nothing(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [0], {1: MINE})
    before = state(repo, scene, attempt)
    choose(repo, scene, attempt, [0], {1: MINE})
    assert state(repo, scene, attempt) == before


def test_a_variant_can_be_changed_and_taken_back_after_applying(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [0], {1: MINE})
    choose(repo, scene, attempt, [0], {1: 'Вона летіла додому.'})
    assert repo.read_text(draft(repo, scene).id) == 'Вечір був **світлим**. Вона летіла додому.'
    choose(repo, scene, attempt, [0])
    assert (repo.read_text(draft(repo, scene).id), draft(repo, scene).author_words) == (FIRST, None)
    choose(repo, scene, attempt, [])
    assert (draft(repo, scene).id, repo.get_comment_set(scene.id).general) == (source.id, notes.general)
    assert len(decisions(repo, attempt)) == 4


@pytest.mark.parametrize('groups,variants,split,message', [
    ([1], {1: MINE}, [], VARIANT_ERROR),
    ([], {1: MINE}, [1], SPLIT_ERROR),
    ([], {1: 'Вона йшла додому.'}, [], VARIANT_SAME_ERROR),
    ([], {1: 'Вона поспішала додому.'}, [], VARIANT_SAME_ERROR),
])
@pytest.mark.parametrize('call', [selection_preview, apply_selection])
def test_a_refused_variant_writes_nothing(rewrite_proposal, groups, variants, split, message, call):
    repo, scene, source, notes, attempt = rewrite_proposal
    before = state(repo, scene, attempt)
    with pytest.raises(ValueError) as error:
        choose(repo, scene, attempt, groups, variants, split, call=call)
    assert str(error.value) == message
    assert state(repo, scene, attempt) == before


@pytest.mark.parametrize('call', [selection_preview, apply_selection])
def test_a_draft_left_without_text_is_refused(rewrite_proposal, call):
    repo, scene, source, notes, attempt = rewrite_proposal
    before = state(repo, scene, attempt)
    with pytest.raises(ValueError) as error:
        choose(repo, scene, attempt, [], {0: '', 1: ' '}, call=call)
    assert str(error.value) == 'Чернетка не може бути порожньою'
    assert state(repo, scene, attempt) == before


def test_a_stale_revision_writes_nothing(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    before = state(repo, scene, attempt)
    with pytest.raises(RevisionConflict):
        choose(repo, scene, attempt, [0], {1: MINE}, revision=scene.revision + 5)
    assert state(repo, scene, attempt) == before


def test_only_the_authors_sentences_keep_the_outline_mode(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    set_outline_mode(repo, scene, True)
    choose(repo, scene, attempt, [], {1: MINE})
    assert repo.get_scene(scene.id).outline_mode is True
    choose(repo, scene, attempt, [0], {1: MINE})
    assert repo.get_scene(scene.id).outline_mode is False
    choose(repo, scene, attempt, [], {1: MINE})
    assert repo.get_scene(scene.id).outline_mode is True


def test_fsck_reports_author_words_outside_the_text(rewrite_proposal):
    repo, scene, source, notes, attempt = rewrite_proposal
    choose(repo, scene, attempt, [0], {1: MINE})
    ref = draft(repo, scene)
    broken = VersionRef.model_validate({**ref.model_dump(), 'author_words': [(0, len(WITH_FIRST) + 1)]})
    with repo.db.connection() as db:
        db.execute('UPDATE versions SET payload=? WHERE id=?', (broken.model_dump_json(), ref.id))
    assert [(issue.code, issue.path) for issue in check_integrity(repo.root).issues] == [('invalid_author_words', ref.id)]
