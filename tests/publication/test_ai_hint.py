"""R16-META-S05: the AI involvement hint from each scene's prose head and the scene's drafts."""
from datetime import datetime, timezone

import pytest

from storygen.domain import ExternalOrigin, GhostRewriteStats, ManuscriptImportOrigin, VersionRef
from storygen.domain import Scene
from storygen.publication.ai_hint import aggregate, ai_involvement_hint, classify_scene

SHA_A = 'a' * 64
SHA_B = 'b' * 64
SHA_C = 'c' * 64
CHAT = ExternalOrigin(client='Claude', model=None)
def ghost(source):
    return GhostRewriteStats(source_draft_id=source, blocks=3, blocks_written=3, blocks_skipped=0, peeks=0, peek_ms=0,
                             pastes_blocked=0, min_block_chars=200)


GHOST = ghost('d0')  # its source is not among the scene's versions
IMPORT = ManuscriptImportOrigin(file_name='book.docx', file_sha256='c' * 64,
    imported_at=datetime(2026, 12, 1, tzinfo=timezone.utc))


def ref(id, kind, sha=SHA_A, at=1, inputs=(), **extra):
    """`at` is the minute of 2026-12-16 10:xx the version was created."""
    return VersionRef(id=id, story_id='story', scene_id='scene', kind=kind, sha256=sha, relative_path=f'v/{id}.txt',
        created_at=f'2026-12-16T10:{at:02d}:00+00:00', input_refs=list(inputs), **extra)


def head_and(head, *others):
    return head, [*others, head]


@pytest.mark.parametrize('head,versions,expected', [
    # Manual head with the text of a draft: that draft decides.
    head_and(ref('h', 'manual', at=5), ref('d', 'draft', at=1, external_origin=CHAT)) + ('generated',),
    head_and(ref('h', 'manual', at=5), ref('d', 'draft', at=1, source_run_id='run1')) + ('generated',),
    head_and(ref('h', 'manual', at=5), ref('d', 'draft', at=1, ghost_rewrite=GHOST)) + ('ai_edited',),
    head_and(ref('h', 'manual', at=5), ref('d', 'draft', at=1)) + ('manual',),
    # Manual head with its own text: a model draft of the scene makes it the model's text with the author's edits; an
    # Obscura edit without a model draft makes it the author's text edited by AI.
    head_and(ref('h', 'manual', sha=SHA_B, at=5), ref('d', 'draft', at=1, external_origin=CHAT)) + ('ai_edited',),
    head_and(ref('h', 'manual', sha=SHA_B, at=5), ref('d', 'draft', at=1, external_origin=CHAT),
             ref('e', 'edited', sha=SHA_C, at=3, inputs=['d'], source_run_id='run1')) + ('ai_edited',),
    head_and(ref('h', 'manual', sha=SHA_B, at=5), ref('d', 'draft', at=1)) + ('manual',),
    head_and(ref('h', 'manual', sha=SHA_B, at=5), ref('d', 'draft', at=1),
             ref('e', 'edited', sha=SHA_A, at=3, inputs=['d'], source_run_id='run1')) + ('assisted',),
    head_and(ref('h', 'manual', at=5)) + ('manual',),
    # An author draft restored from a model draft has the model's sha: the model draft wins.
    head_and(ref('h', 'manual', at=5), ref('m', 'draft', at=1, source_run_id='run1'), ref('r', 'draft', at=3))
    + ('generated',),
    # Edited head: the draft named in input_refs decides, else the newest draft created before the head.
    head_and(ref('h', 'edited', sha=SHA_B, at=5, inputs=['m']), ref('m', 'draft', at=1, source_run_id='run1'),
             ref('a', 'draft', at=3)) + ('generated',),
    head_and(ref('h', 'edited', sha=SHA_B, at=5, inputs=['a']), ref('m', 'draft', at=3, source_run_id='run1'),
             ref('a', 'draft', at=1)) + ('assisted',),
    head_and(ref('h', 'edited', sha=SHA_B, at=5, inputs=['g']), ref('g', 'draft', at=1, ghost_rewrite=GHOST))
    + ('ai_edited',),
    head_and(ref('h', 'edited', sha=SHA_B, at=5), ref('a', 'draft', at=1),
             ref('m', 'draft', sha=SHA_C, at=3, external_origin=CHAT),
             ref('later', 'draft', at=7)) + ('generated',),
    head_and(ref('h', 'edited', sha=SHA_B, at=5), ref('m', 'draft', at=1, external_origin=CHAT), ref('a', 'draft', at=3))
    + ('assisted',),
    head_and(ref('h', 'edited', sha=SHA_B, at=5), ref('later', 'draft', at=7, source_run_id='run1')) + ('assisted',),
    head_and(ref('h', 'edited', sha=SHA_B, at=5)) + ('assisted',),
    # A model draft that copies earlier author text (the editor loop's initial copy) is an author draft.
    head_and(ref('h', 'manual', at=1), ref('copy', 'draft', at=3, source_run_id='loop')) + ('manual',),
    head_and(ref('h', 'manual', sha=SHA_B, at=5), ref('p', 'manual', at=1), ref('copy', 'draft', at=3, source_run_id='loop'))
    + ('manual',),
    head_and(ref('h', 'manual', at=5), ref('a', 'draft', at=1), ref('copy', 'draft', at=3, external_origin=CHAT))
    + ('manual',),
    head_and(ref('h', 'manual', at=5), ref('g', 'draft', at=1, ghost_rewrite=GHOST),
             ref('copy', 'draft', at=3, source_run_id='loop')) + ('ai_edited',),
    head_and(ref('h', 'edited', sha=SHA_B, at=5, inputs=['copy']), ref('p', 'manual', at=1),
             ref('copy', 'draft', at=3, source_run_id='loop')) + ('assisted',),
    # Equal created_at: the version saved later in storage order is the later one.
    (ref('h', 'manual', at=1), [ref('h', 'manual', at=1), ref('copy', 'draft', at=1, source_run_id='loop')], 'manual'),
    (ref('h', 'manual', at=1), [ref('m', 'draft', at=1, source_run_id='run1'), ref('h', 'manual', at=1)], 'generated'),
    # A Ghost Mode rewrite is the model's text only when its source is the model's prose; an outline is not.
    head_and(ref('h', 'manual', at=5), ref('m', 'draft', sha=SHA_C, at=1, source_run_id='run1'),
             ref('g', 'draft', at=2, ghost_rewrite=ghost('m'))) + ('ai_edited',),
    head_and(ref('h', 'manual', at=5), ref('o', 'draft', sha=SHA_C, at=1, source_run_id='run1', draft_form='outline'),
             ref('g', 'draft', at=2, ghost_rewrite=ghost('o'))) + ('assisted',),
    head_and(ref('h', 'manual', at=5), ref('a', 'draft', sha=SHA_C, at=1),
             ref('g', 'draft', at=2, ghost_rewrite=ghost('a'))) + ('assisted',),
    head_and(ref('h', 'manual', at=5), ref('g', 'draft', at=2, ghost_rewrite=ghost('gone'))) + ('ai_edited',),
    head_and(ref('h', 'edited', sha=SHA_B, at=5, inputs=['g']),
             ref('o', 'draft', sha=SHA_C, at=1, source_run_id='run1', draft_form='outline'),
             ref('g', 'draft', at=2, ghost_rewrite=ghost('o'))) + ('assisted',),
    # A model outline is AI involvement but not the model's prose: the author's text over it is assisted.
    head_and(ref('h', 'manual', sha=SHA_B, at=5),
             ref('o', 'draft', sha=SHA_C, at=1, source_run_id='run1', draft_form='outline')) + ('assisted',),
    # An imported manuscript anywhere in the scene's prose: unknown.
    head_and(ref('h', 'manual', at=5, manuscript_import=IMPORT)) + ('unknown',),
    head_and(ref('h', 'manual', sha=SHA_B, at=5), ref('old', 'manual', at=1, manuscript_import=IMPORT),
             ref('d', 'draft', at=3, source_run_id='run1')) + ('unknown',),
], ids=['manual_kept_chat_draft', 'manual_kept_run_draft', 'manual_kept_ghost_draft', 'manual_kept_author_draft',
        'manual_changed_over_model', 'manual_changed_over_model_and_edited', 'manual_changed_over_author', 'manual_changed_over_edited', 'manual_without_drafts', 'restored_model_text',
        'edited_named_model', 'edited_named_author', 'edited_named_ghost', 'edited_newest_before_is_model',
        'edited_newest_before_is_author', 'edited_only_later_draft', 'edited_without_drafts', 'copy_of_manual_head',
        'copy_of_earlier_manual_then_changed', 'chat_copy_of_author_draft', 'copy_of_ghost_draft', 'edited_over_copy',
        'copy_same_time_after_prose', 'model_draft_same_time_before_prose', 'ghost_of_model_prose',
        'ghost_of_model_outline', 'ghost_of_author_draft', 'ghost_with_missing_source', 'edited_over_ghost_of_outline',
        'manual_over_outline_only', 'manuscript_head',
        'manuscript_earlier_prose'])
def test_classify_scene(head, versions, expected):
    assert classify_scene(head, versions) == expected


def test_classify_scene_reads_only_drafts_named_in_the_scene():
    # input_refs of an edited head also name the brief; only a draft counts as its source.
    brief = ref('b', 'brief', at=1, source_run_id='run0')
    head = ref('h', 'edited', sha=SHA_B, at=5, inputs=['b', 'a'])
    assert classify_scene(head, [brief, ref('a', 'draft', at=2), ref('m', 'draft', sha=SHA_C, at=3, source_run_id='run1'), head]) == 'assisted'


def test_classify_scene_prose_head_of_another_kind_is_refused():
    head = ref('h', 'draft', at=5)
    with pytest.raises(ValueError, match='^prose head of kind draft$'):
        classify_scene(head, [head])


def test_hint_aggregate():
    assert aggregate(['manual', 'manual']) == ('manual', 'all_manual')
    assert aggregate(['generated', 'manual']) == ('assisted', 'mixed')
    assert aggregate(['generated', 'unknown']) == ('unknown', 'imported_or_unknown')
    assert aggregate([]) == ('unknown', 'no_prose')
    assert aggregate(['generated', 'generated']) == ('generated', 'all_generated')
    assert aggregate(['ai_edited']) == ('ai_edited', 'ai_with_author_edits')
    assert aggregate(['ai_edited', 'generated']) == ('ai_edited', 'ai_with_author_edits')
    assert aggregate(['ai_edited', 'manual']) == ('assisted', 'mixed')
    assert aggregate(['assisted']) == ('assisted', 'author_with_ai_edits')
    assert aggregate(['assisted', 'assisted']) == ('assisted', 'author_with_ai_edits')
    assert aggregate(['generated', 'assisted']) == ('assisted', 'mixed')
    assert aggregate(['ai_edited', 'assisted']) == ('assisted', 'mixed')
    assert aggregate(['manual', 'assisted']) == ('assisted', 'mixed')
    assert aggregate(['manual', 'assisted', 'generated']) == ('assisted', 'mixed')


class StoryView:
    """The parts of a context view the hint reads: active scenes and every version row of the story."""
    def __init__(self, scenes, versions):
        self.scenes = {s.id: s for s in scenes}
        self.versions = {v.id: v for v in versions}

    def list_scenes(self, story_id):
        return list(self.scenes.values())

    def effective_scene(self, id):
        return self.scenes[id]


class Repo:
    def __init__(self, view):
        self.view = view

    def context_view(self, story_id):
        return self.view


def scene(id, heads):
    return Scene(id=id, story_id='story', title=id, position=0, heads=heads)


def scene_ref(id, kind, scene_id, **extra):
    return ref(id, kind, **extra).model_copy(update={'scene_id': scene_id})


def test_hint_head_missing_from_the_snapshot_is_unknown_for_that_scene():
    # Not reachable through the API (a foreign key keeps a head's row), so the per-scene branch is pinned here.
    view = StoryView([scene('s1', {'prose': 'p1'}), scene('s2', {'prose': 'gone'}), scene('s3', {})],
                     [scene_ref('p1', 'manual', 's1'), scene_ref('d3', 'draft', 's3', source_run_id='run1')])
    assert ai_involvement_hint(Repo(view), 'story') == {'value': 'unknown', 'reason': 'imported_or_unknown',
                                                        'scenes': {'manual': 1, 'unknown': 1}}


def test_hint_reads_each_scene_with_its_own_drafts():
    # A model draft of another scene does not make an author's scene assisted.
    view = StoryView([scene('s1', {'prose': 'p1'}), scene('s2', {'prose': 'p2'})],
                     [scene_ref('d1', 'draft', 's1', external_origin=CHAT), scene_ref('p1', 'manual', 's1'),
                      scene_ref('p2', 'manual', 's2', sha=SHA_B)])
    assert ai_involvement_hint(Repo(view), 'story') == {'value': 'assisted', 'reason': 'mixed',
                                                        'scenes': {'generated': 1, 'manual': 1}}


def test_hint_ghost_rewrite_scene_is_ai_edited():
    # The author rewrote a model draft in Ghost Mode and took the rewrite as prose.
    view = StoryView([scene('s1', {'prose': 'p1'})],
                     [scene_ref('m', 'draft', 's1', sha=SHA_B, source_run_id='run1'),
                      scene_ref('g', 'draft', 's1', at=2, ghost_rewrite=ghost('m')), scene_ref('p1', 'manual', 's1', at=3)])
    assert ai_involvement_hint(Repo(view), 'story') == {'value': 'ai_edited', 'reason': 'ai_with_author_edits',
                                                        'scenes': {'ai_edited': 1}}


def test_hint_book_of_author_drafts_edited_by_obscura_is_assisted():
    # Every scene is the author's own draft under the Obscura editor: the author's text edited by AI, not ai_edited.
    view = StoryView([scene('s1', {'prose': 'e1'}), scene('s2', {'prose': 'e2'})],
                     [scene_ref('a1', 'draft', 's1'), scene_ref('e1', 'edited', 's1', sha=SHA_B, at=2, inputs=['a1'],
                                                              source_run_id='run1'),
                      scene_ref('a2', 'draft', 's2', sha=SHA_C), scene_ref('e2', 'edited', 's2', at=2, inputs=['a2'],
                                                                       source_run_id='run2')])
    assert ai_involvement_hint(Repo(view), 'story') == {'value': 'assisted', 'reason': 'author_with_ai_edits',
                                                        'scenes': {'assisted': 2}}
