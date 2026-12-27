"""R16-META-S05: the AI involvement hint from the share of AI words in each scene's final text."""
import hashlib
import random
import time
from datetime import datetime, timezone

import pytest

from storygen.domain import ExternalOrigin, GhostRewriteStats, ManuscriptImportOrigin, Scene, VersionRef
from storygen.publication.ai_hint import aggregate, ai_involvement_hint, scene_words, share_value, shown_share

CHAT = ExternalOrigin(client='Claude', model=None)
IMPORT = ManuscriptImportOrigin(file_name='book.docx', file_sha256='c' * 64,
    imported_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
TEXTS: dict[str, str] = {}

# Hand-written texts without repeated words, so the alignment has one answer. A shared run counts from MIN_RUN = 3 words.
MODEL = 'Анна повільно відчинила стару скриньку біля вікна.'        # 7 words
TWEAK = 'Анна обережно відчинила стару скриньку під вікном.'        # 7 words; runs «Анна» (1), «відчинила стару скриньку» (3)
AUTHOR = 'Анна відчинила стару скриньку біля вікна.'                # 6 words
EDITED = 'Анна відчинила стару скриньку біля вікна й тихо завмерла.' # 9 words; AUTHOR plus «й тихо завмерла»
OUTLINE = 'Анна знаходить скриньку; лист.'                          # 4 words


def ghost(source):
    return GhostRewriteStats(source_draft_id=source, blocks=3, blocks_written=3, blocks_skipped=0, peeks=0, peek_ms=0,
                             pastes_blocked=0, min_block_chars=200)


def ref(id, kind, text, at=1, inputs=(), scene_id='scene', **extra):
    """`at` is the minute of 2026-12-16 10:xx the version was created; sha256 is the text's, as in storage."""
    sha = hashlib.sha256(text.encode('utf-8')).hexdigest()
    TEXTS[sha] = text
    return VersionRef(id=id, story_id='story', scene_id=scene_id, kind=kind, sha256=sha, relative_path=f'v/{id}.txt',
        created_at=f'2026-12-16T10:{at:02d}:00+00:00', input_refs=list(inputs), **extra)


def read(version):
    return TEXTS[version.sha256]


def words(head, *others):
    return scene_words(head, [*others, head], read)


def test_pure_manual_scene_has_no_ai_words():
    assert words(ref('h', 'manual', TWEAK, at=5)) == (0, 7)


def test_manual_identical_to_a_model_draft_is_all_ai():
    assert words(ref('h', 'manual', MODEL, at=5), ref('m', 'draft', MODEL, source_run_id='run1')) == (7, 7)
    assert words(ref('h', 'manual', MODEL, at=5), ref('m', 'draft', MODEL, external_origin=CHAT)) == (7, 7)


def test_manual_tweak_of_a_model_draft_counts_the_kept_runs():
    # Kept run «відчинила стару скриньку»; «Анна» alone is shorter than MIN_RUN and counts as the author's.
    assert words(ref('h', 'manual', TWEAK, at=5), ref('m', 'draft', MODEL, source_run_id='run1')) == (3, 7)


def test_from_scratch_manual_next_to_an_unrelated_model_draft_has_no_ai_words():
    # «Анна» and «вікна» are shared only as single words.
    head = ref('h', 'manual', 'Вранці Анна пішла до вікна і довго мовчала.', at=5)
    assert words(head, ref('m', 'draft', MODEL, source_run_id='run1')) == (0, 8)


def test_a_three_word_run_is_ai_and_a_two_word_run_is_not():
    model = ref('m', 'draft', MODEL, source_run_id='run1')
    assert words(ref('h', 'manual', 'Вранці відчинила стару скриньку вона.', at=5), model) == (3, 5)
    assert words(ref('h', 'manual', 'Вранці стару скриньку винесли.', at=5), model) == (0, 4)


def test_manual_head_takes_the_model_draft_it_matches_best():
    # The second draft shares the run «Анна мовчки зачинила» (and «двері» alone); the first one shares only «Анна».
    head = ref('h', 'manual', 'Анна мовчки зачинила двері.', at=5)
    first = ref('m1', 'draft', 'Анна відчинила вікно.', at=1, source_run_id='run1')
    second = ref('m2', 'draft', 'Тоді Анна мовчки зачинила важкі двері.', at=2, external_origin=CHAT)
    assert words(head, first, second) == (3, 4)


def test_words_compare_with_case():
    # Case-blind, all four words would match.
    model = ref('m', 'draft', 'Анна тихо відчинила скриньку.', source_run_id='run1')
    assert words(ref('h', 'manual', 'анна тихо відчинила скриньку.', at=5), model) == (3, 4)


def test_ghost_over_a_model_draft_keeps_only_the_matched_words():
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    rewrite = ref('g', 'draft', TWEAK, at=2, ghost_rewrite=ghost('m'))
    assert words(ref('h', 'manual', TWEAK, at=5), model, rewrite) == (3, 7)


def test_ghost_over_an_outline_is_the_authors():
    outline = ref('o', 'draft', OUTLINE, at=1, source_run_id='run1', draft_form='outline')
    rewrite = ref('g', 'draft', 'Анна знаходить скриньку й лист.', at=2, ghost_rewrite=ghost('o'))
    assert words(ref('h', 'manual', 'Анна знаходить скриньку й лист.', at=5), outline, rewrite) == (0, 5)


def test_ghost_over_an_author_draft_is_the_authors():
    draft = ref('a', 'draft', AUTHOR, at=1)
    rewrite = ref('g', 'draft', EDITED, at=2, ghost_rewrite=ghost('a'))
    assert words(ref('h', 'manual', EDITED, at=5), draft, rewrite) == (0, 9)


def test_ghost_with_a_missing_source_compares_with_the_scenes_model_prose():
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    rewrite = ref('g', 'draft', TWEAK, at=2, ghost_rewrite=ghost('gone'))
    assert words(ref('h', 'manual', TWEAK, at=5), model, rewrite) == (3, 7)
    assert words(ref('h', 'manual', TWEAK, at=5), ref('g', 'draft', TWEAK, at=2, ghost_rewrite=ghost('gone'))) == (0, 7)


def test_editor_over_an_author_draft_counts_only_its_new_words():
    draft = ref('a', 'draft', AUTHOR, at=1)
    assert words(ref('h', 'edited', EDITED, at=5, inputs=['a'], source_run_id='run2'), draft) == (3, 9)


def test_editor_keeps_the_authors_short_runs():
    # MIN_RUN guards attribution to the AI only: «Анна» and «відчинила скриньку» stay the author's; «тихо» is the editor's.
    draft = ref('a', 'draft', 'Анна відчинила скриньку.', at=1)
    assert words(ref('h', 'edited', 'Анна тихо відчинила скриньку.', at=5, inputs=['a']), draft) == (1, 4)


def test_editor_over_a_model_draft_is_all_ai():
    model = ref('m', 'draft', AUTHOR, at=1, source_run_id='run1')
    assert words(ref('h', 'edited', EDITED, at=5, inputs=['m'], source_run_id='run2'), model) == (9, 9)


def test_editor_over_a_ghost_rewrite_keeps_its_marks_and_adds_its_words():
    # Ghost kept the run «відчинила стару скриньку» of MODEL; the editor adds «зранку».
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    rewrite = ref('g', 'draft', TWEAK, at=2, ghost_rewrite=ghost('m'))
    head = ref('h', 'edited', 'Анна обережно відчинила стару скриньку під вікном зранку.', at=5, inputs=['g'])
    assert words(head, model, rewrite) == (4, 8)


def test_editor_source_is_the_named_draft_else_the_newest_before():
    author = ref('a', 'draft', AUTHOR, at=1)
    model = ref('m', 'draft', AUTHOR + ' ', at=3, source_run_id='run1')  # the same words, saved by a model later
    assert words(ref('h', 'edited', EDITED, at=5, inputs=['a']), author, model) == (3, 9)
    assert words(ref('h', 'edited', EDITED, at=5), author, model) == (9, 9)
    assert words(ref('h', 'edited', EDITED, at=5), author, ref('later', 'draft', AUTHOR + '  ', at=7, source_run_id='r')) == (3, 9)


def test_editor_without_a_draft_is_all_ai():
    assert words(ref('h', 'edited', EDITED, at=5)) == (9, 9)


def test_author_tweak_of_edited_prose_keeps_the_editors_words():
    # EDITED over AUTHOR gave «й тихо завмерла» to the AI; the author adds «надовго».
    draft = ref('a', 'draft', AUTHOR, at=1)
    edited = ref('e', 'edited', EDITED, at=3, inputs=['a'], source_run_id='run2')
    head = ref('h', 'manual', 'Анна відчинила стару скриньку біля вікна й тихо завмерла надовго.', at=5)
    assert words(head, draft, edited) == (3, 10)


def test_outline_only_and_manual_prose_has_no_ai_words():
    outline = ref('o', 'draft', OUTLINE, at=1, source_run_id='run1', draft_form='outline')
    assert words(ref('h', 'manual', 'Анна знаходить скриньку, а в ній лист.', at=5), outline) == (0, 7)


def test_model_copy_of_the_authors_text_is_the_authors():
    # The editor loop starts with a copy of the selected prose that carries the run id.
    prose = ref('p', 'manual', AUTHOR, at=1)
    copy = ref('copy', 'draft', AUTHOR, at=3, source_run_id='loop')
    assert words(ref('h', 'manual', EDITED, at=5), prose, copy) == (0, 9)


def test_author_draft_restored_from_a_model_draft_is_the_models():
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    restored = ref('r', 'draft', MODEL, at=3)
    assert words(ref('h', 'manual', MODEL, at=5), model, restored) == (7, 7)


def test_imported_manuscript_anywhere_in_the_prose_is_unknown():
    assert words(ref('h', 'manual', AUTHOR, at=5, manuscript_import=IMPORT)) is None
    old = ref('old', 'manual', MODEL, at=1, manuscript_import=IMPORT)
    assert words(ref('h', 'manual', TWEAK, at=5), old, ref('m', 'draft', MODEL, at=3, source_run_id='run1')) is None


def test_prose_head_of_another_kind_is_refused():
    head = ref('h', 'draft', AUTHOR, at=5)
    with pytest.raises(ValueError, match='^prose head of kind draft$'):
        scene_words(head, [head], read)


def test_empty_prose_has_no_words():
    assert words(ref('h', 'manual', '…', at=5), ref('m', 'draft', MODEL, source_run_id='run1')) == (0, 0)


@pytest.mark.parametrize('scenes,expected', [
    ([], ('unknown', 'no_prose', None)),
    ([(0, 0)], ('unknown', 'no_prose', None)),
    ([(3, 4), None], ('unknown', 'imported_or_unknown', None)),
    ([(0, 7), (0, 3)], ('manual', 'all_manual', 0.0)),
    ([(1, 1000)], ('assisted', 'mostly_author', 0.001)),
    ([(3, 4), (2, 6)], ('assisted', 'mostly_author', 0.5)),
    ([(26, 50), (25, 50)], ('ai_edited', 'mostly_ai', 0.51)),
    ([(10, 10), (9, 10)], ('ai_edited', 'mostly_ai', 0.95)),
    ([(999, 1000)], ('ai_edited', 'mostly_ai', 0.999)),
    ([(10, 10), (5, 5)], ('generated', 'all_generated', 1.0)),
], ids=['no_scenes', 'no_words', 'unknown_scene', 'zero', 'just_above_zero', 'exactly_half', 'just_above_half',
        'below_all', 'just_below_all', 'all'])
def test_aggregate_thresholds(scenes, expected):
    assert aggregate(scenes) == expected


def test_scene_value_uses_the_same_thresholds():
    assert [share_value(*s) for s in [(0, 3), (1, 2), (2, 3), (3, 3)]] == ['manual', 'assisted', 'ai_edited', 'generated']


@pytest.mark.parametrize('value,share,shown', [
    ('manual', 0.0, 0.0), ('generated', 1.0, 1.0), ('unknown', None, None), ('assisted', 0.001, 0.01),
    ('assisted', 0.5, 0.5), ('ai_edited', 0.501, 0.51), ('ai_edited', 4 / 7, 0.57), ('ai_edited', 0.996, 0.99),
])
def test_shown_share_has_two_decimals_and_stays_inside_its_value(value, share, shown):
    assert shown_share(value, share) == shown


class StoryView:
    """The parts of a context view the hint reads: active scenes, every version row of the story and blobs."""
    def __init__(self, scenes, versions, missing=()):
        self.scenes = {s.id: s for s in scenes}
        self.versions = {v.id: v for v in versions}
        self.missing = set(missing)

    def list_scenes(self, story_id):
        return list(self.scenes.values())

    def effective_scene(self, id):
        return self.scenes[id]

    def read_blob(self, path, sha):
        if path in self.missing:
            raise FileNotFoundError(path)
        return TEXTS[sha].encode('utf-8')


class Repo:
    def __init__(self, view):
        self.view = view

    def context_view(self, story_id):
        return self.view


def scene(id, heads):
    return Scene(id=id, story_id='story', title=id, position=0, heads=heads)


def test_hint_head_missing_from_the_snapshot_is_unknown_for_that_scene():
    # Not reachable through the API (a foreign key keeps a head's row), so the per-scene branch is pinned here.
    view = StoryView([scene('s1', {'prose': 'p1'}), scene('s2', {'prose': 'gone'}), scene('s3', {})],
                     [ref('p1', 'manual', AUTHOR, scene_id='s1'), ref('d3', 'draft', MODEL, scene_id='s3', source_run_id='run1')])
    assert ai_involvement_hint(Repo(view), 'story') == {'value': 'unknown', 'reason': 'imported_or_unknown',
                                                        'scenes': {'manual': 1, 'unknown': 1}, 'ai_share': None}


def test_hint_unreadable_draft_text_is_unknown_for_that_scene():
    view = StoryView([scene('s1', {'prose': 'p1'})],
                     [ref('m', 'draft', MODEL, scene_id='s1', source_run_id='run1'),
                      ref('p1', 'manual', TWEAK, at=3, scene_id='s1')], missing={'v/m.txt'})
    assert ai_involvement_hint(Repo(view), 'story') == {'value': 'unknown', 'reason': 'imported_or_unknown',
                                                        'scenes': {'unknown': 1}, 'ai_share': None}


def test_hint_leaves_a_scene_with_empty_prose_out_of_the_counts():
    view = StoryView([scene('s1', {'prose': 'p1'}), scene('s2', {'prose': 'p2'})],
                     [ref('p1', 'manual', '…', scene_id='s1'), ref('p2', 'manual', AUTHOR, scene_id='s2')])
    assert ai_involvement_hint(Repo(view), 'story') == {'value': 'manual', 'reason': 'all_manual',
                                                        'scenes': {'manual': 1}, 'ai_share': 0.0}
    only_empty = StoryView([scene('s1', {'prose': 'p1'})], [ref('p1', 'manual', '…', scene_id='s1')])
    assert ai_involvement_hint(Repo(only_empty), 'story') == {'value': 'unknown', 'reason': 'no_prose', 'scenes': {},
                                                              'ai_share': None}


class NestingView(StoryView):
    def read_blob(self, path, sha):
        raise RecursionError('maximum recursion depth exceeded')


def test_hint_scene_that_nests_too_deep_is_unknown():
    view = NestingView([scene('s1', {'prose': 'p1'})], [ref('p1', 'manual', AUTHOR, scene_id='s1')])
    assert ai_involvement_hint(Repo(view), 'story') == {'value': 'unknown', 'reason': 'imported_or_unknown',
                                                        'scenes': {'unknown': 1}, 'ai_share': None}


def test_hint_reads_each_scene_with_its_own_drafts_and_sums_words():
    # A model draft of another scene does not count for an author's scene: 7 AI words of 7 + 6 = 13 (≈ 0.538).
    view = StoryView([scene('s1', {'prose': 'p1'}), scene('s2', {'prose': 'p2'})],
                     [ref('d1', 'draft', MODEL, scene_id='s1', external_origin=CHAT),
                      ref('p1', 'manual', MODEL, at=2, scene_id='s1'), ref('p2', 'manual', AUTHOR, at=2, scene_id='s2')])
    assert ai_involvement_hint(Repo(view), 'story') == {'value': 'ai_edited', 'reason': 'mostly_ai',
                                                        'scenes': {'generated': 1, 'manual': 1}, 'ai_share': 0.54}


def test_hint_of_a_large_book_stays_fast():
    # 500 scenes of 1500 words, each a heavy author tweak of a model draft (one word in 15 replaced); word frequencies
    # fall as 1/rank, as in prose, so frequent words repeat all over a scene.
    vocabulary = [f'слово{i}' for i in range(3000)]
    weights = [1 / rank for rank in range(1, 3001)]
    scenes, versions = [], []
    for n in range(500):
        model = random.Random(n).choices(vocabulary, weights, k=1500)
        final = ['правка' if i % 15 == 0 else w for i, w in enumerate(model)]
        draft = ['чернетка' if i % 15 == 7 else w for i, w in enumerate(model)]  # the author's own draft before it
        scenes.append(scene(f's{n}', {'prose': f'p{n}'}))
        versions += [ref(f'm{n}', 'draft', ' '.join(model), scene_id=f's{n}', source_run_id='run'),
                     ref(f'a{n}', 'draft', ' '.join(draft), at=2, scene_id=f's{n}'),
                     ref(f'p{n}', 'manual', ' '.join(final), at=3, scene_id=f's{n}')]
    # The cost is this thread's CPU time, not wall time (#508): beside other busy processes the thread waits for a core,
    # and wall time grew to 24–53 s while CPU time stayed 4.3–5.4 s. The hint runs in the calling thread only.
    started = time.thread_time()
    hint = ai_involvement_hint(Repo(StoryView(scenes, versions)), 'story')
    elapsed = time.thread_time() - started
    assert (hint['value'], hint['ai_share'], hint['scenes']) == ('ai_edited', 0.93, {'ai_edited': 500})
    assert elapsed < 15.0, elapsed


# A model draft made from the scene's own text (the editor loop's copy and passes, an accepted rewrite proposal) keeps
# the marks of what it shares with that text; only its new words are the AI's. Each version names its source in
# input_refs, as the real paths do: the loop's copy names the selected text, each pass the draft it edited, the accepted
# loop result the copy (the first pass's context), a rewrite proposal the author's draft.
OWN = 'Марко мовчки зачинив важкі двері.'          # 5 words, none of them in MODEL
OWN_LOOP = 'Марко мовчки зачинив важкі двері тихо.'  # OWN plus the editor's «тихо», 6 words
LOOP = 'Анна відчинила стару скриньку біля вікна тихо.'  # AUTHOR plus the editor's «тихо», 7 words


def test_editor_loop_over_an_author_draft_then_an_author_word():
    draft = ref('a', 'draft', AUTHOR, at=1)
    copy = ref('b', 'draft', AUTHOR, at=2, inputs=['a'], source_run_id='loop')
    passed = ref('p', 'draft', LOOP, at=3, inputs=['b'], source_run_id='loop')
    edited = ref('e', 'edited', LOOP, at=4, inputs=['b'], source_run_id='loop')
    assert words(edited, draft, copy, passed) == (1, 7)
    # The author appends «зранку»: the editor's «тихо» stays the AI's, nothing else.
    head = ref('h', 'manual', 'Анна відчинила стару скриньку біля вікна тихо зранку.', at=5)
    assert words(head, draft, copy, passed, edited) == (1, 8)


def test_editor_loop_copy_of_manual_prose_keeps_its_ai_runs():
    # The prose kept the model's run «повільно відчинила стару скриньку біля вікна» (6 AI words) and «Вранці» is the
    # author's; the editor adds «тихо».
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    prose = ref('pr', 'manual', 'Вранці повільно відчинила стару скриньку біля вікна.', at=2)
    assert words(prose, model) == (6, 7)
    copy = ref('b', 'draft', 'Вранці повільно відчинила стару скриньку біля вікна.', at=3, inputs=['pr'], source_run_id='loop')
    text = 'Вранці повільно відчинила стару скриньку біля вікна тихо.'
    passed = ref('p', 'draft', text, at=4, inputs=['b'], source_run_id='loop')
    assert words(ref('e', 'edited', text, at=5, inputs=['b'], source_run_id='loop'), model, prose, copy, passed) == (7, 8)


def test_unaccepted_editor_loop_leaves_hand_written_prose_the_authors():
    prose = ref('pr', 'manual', AUTHOR, at=1)
    copy = ref('b', 'draft', AUTHOR, at=2, inputs=['pr'], source_run_id='loop')
    passed = ref('p', 'draft', LOOP, at=3, inputs=['b'], source_run_id='loop')
    assert words(prose, copy, passed) == (0, 6)


def test_accepted_rewrite_proposal_over_an_author_draft_counts_only_the_changed_words():
    # The proposal replaced «знайшла» with «раптом побачила»: 2 AI words of 12.
    draft = ref('a', 'draft', 'Анна відчинила стару скриньку біля вікна і знайшла лист від брата.', at=1)
    text = 'Анна відчинила стару скриньку біля вікна і раптом побачила лист від брата.'
    rewrite = ref('r', 'draft', text, at=2, inputs=['a'], source_run_id='rewrite')
    assert words(ref('h', 'manual', text, at=3), draft, rewrite) == (2, 12)


def test_second_editor_loop_over_edited_prose_stays_mostly_the_authors():
    # The first edit gave «й тихо завмерла» to the AI (3 of 9); the second loop adds «надовго».
    draft = ref('a', 'draft', AUTHOR, at=1)
    first = ref('e1', 'edited', EDITED, at=2, inputs=['a'], source_run_id='run1')
    copy = ref('b', 'draft', EDITED, at=3, inputs=['e1'], source_run_id='loop')
    text = 'Анна відчинила стару скриньку біля вікна й тихо завмерла надовго.'
    passed = ref('p', 'draft', text, at=4, inputs=['b'], source_run_id='loop')
    second = ref('e2', 'edited', text, at=5, inputs=['b'], source_run_id='loop')
    assert words(second, draft, first, copy, passed) == (4, 10)


def test_ghost_rewrite_copied_into_the_editor_loop_keeps_its_ai_runs():
    # Ghost kept the run «відчинила стару скриньку» of MODEL (3 of 7); the editor adds «зранку».
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    rewrite = ref('g', 'draft', TWEAK, at=2, ghost_rewrite=ghost('m'))
    copy = ref('b', 'draft', TWEAK, at=3, inputs=['g'], source_run_id='loop')
    text = 'Анна обережно відчинила стару скриньку під вікном зранку.'
    passed = ref('p', 'draft', text, at=4, inputs=['b'], source_run_id='loop')
    assert words(ref('e', 'edited', text, at=5, inputs=['b'], source_run_id='loop'), model, rewrite, copy, passed) == (4, 8)


def test_editor_over_named_manual_prose_counts_only_its_new_words():
    # A single edit of the prose names the prose, not the scene's older unrelated model draft.
    old = ref('o', 'draft', 'Тоді Анна мовчки зачинила важкі двері.', at=0, source_run_id='run0')
    prose = ref('pr', 'manual', AUTHOR, at=1)
    assert words(ref('e', 'edited', LOOP, at=4, inputs=['pr'], source_run_id='run1'), old, prose) == (1, 7)


def test_copy_of_a_text_saved_several_times_takes_the_earliest_marks():
    # The model wrote MODEL; the author restored it as an author draft; the loop copied it. The copy is the model's.
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    restored = ref('r', 'draft', MODEL, at=2)
    copy = ref('b', 'draft', MODEL, at=3, inputs=['r'], source_run_id='loop')
    head = ref('e', 'edited', 'Анна повільно відчинила стару скриньку біля вікна тихо.', at=5, inputs=['b'], source_run_id='loop')
    assert words(head, model, restored, copy) == (8, 8)


def test_model_draft_named_only_by_an_outline_or_another_scene_is_all_ai():
    outline = ref('o', 'draft', OUTLINE, at=1, source_run_id='run1', draft_form='outline')
    other = ref('x', 'manual', AUTHOR, at=1, scene_id='other')
    writer = ref('w', 'draft', AUTHOR, at=2, inputs=['o', 'x'], source_run_id='run2')
    assert words(ref('h', 'manual', AUTHOR, at=5), outline, writer) == (6, 6)


def test_model_draft_named_by_its_newest_source_inherits_from_it():
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    draft = ref('a', 'draft', OWN, at=2)
    # Both are named; the newer one is the draft the author wrote anew, so only the editor's «тихо» is AI (from the model
    # draft all 6 words would be new and the AI's).
    passed = ref('p', 'draft', OWN_LOOP, at=3, inputs=['m', 'a'], source_run_id='loop')
    assert words(ref('e', 'edited', OWN_LOOP, at=4, inputs=['p'], source_run_id='loop'), model, draft, passed) == (1, 6)


def test_rejected_rewrite_proposal_does_not_make_the_authors_own_text_ai():
    text = 'Анна відчинила стару скриньку біля вікна і знайшла лист від брата.'
    draft = ref('a', 'draft', text, at=1)
    rewrite = ref('r', 'draft', 'Анна відчинила стару скриньку біля вікна і раптом побачила лист від брата.', at=2,
                  inputs=['a'], source_run_id='rewrite')
    assert words(ref('h', 'manual', text, at=3), draft, rewrite) == (0, 11)


def test_hand_written_prose_taken_back_after_an_edit_stays_the_authors():
    # The edit named the prose; the author made the older prose the head again.
    prose = ref('pr', 'manual', AUTHOR, at=1)
    assert words(prose, ref('e', 'edited', LOOP, at=2, inputs=['pr'], source_run_id='run1')) == (0, 6)


def test_three_hundred_editor_loop_rounds_mark_without_deep_recursion():
    # Each round: the loop copies the prose, one pass adds the word «сNNN», the result is accepted. Every added word is
    # the editor's: 300 AI words; AUTHOR's 6 stay the author's.
    def at(n, version):
        return version.model_copy(update={'created_at': f'2026-12-16T{10 + n // 60:02d}:{n % 60:02d}:00+00:00'})
    text = AUTHOR
    versions = [at(0, ref('a', 'draft', text))]
    previous = 'a'
    for r in range(300):
        copy = at(3 * r + 1, ref(f'b{r}', 'draft', text, inputs=[previous], source_run_id=f'loop{r}'))
        text = text[:-1] + f' с{r:03d}.'
        passed = at(3 * r + 2, ref(f'p{r}', 'draft', text, inputs=[copy.id], source_run_id=f'loop{r}'))
        edited = at(3 * r + 3, ref(f'e{r}', 'edited', text, inputs=[copy.id], source_run_id=f'loop{r}'))
        versions += [copy, passed, edited]
        previous = edited.id
    assert scene_words(versions[-1], versions, read) == (300, 306)


def test_model_draft_equal_to_an_earlier_outline_is_all_ai():
    # The writer's draft has the outline's exact text: an outline is never a source of marks.
    outline = ref('o', 'draft', AUTHOR, at=1, source_run_id='run1', draft_form='outline')
    writer = ref('w', 'draft', AUTHOR, at=2, inputs=['o'], source_run_id='run2')
    assert words(ref('h', 'manual', AUTHOR, at=3), outline, writer) == (6, 6)


# EDIT-SENTENCE-GROUPS-S07: the author's words inside a rewrite draft of the model.
REWRITE_SOURCE = 'Він повільно причинив старі двері.'
REWRITE_VARIANT = 'Він тихо зачинив важкі двері.'
VARIANT_WORDS = [(4, 8), (17, 22)]  # «тихо», «важкі»


@pytest.mark.parametrize('source_run,expected', [('run0', (3, 5)), (None, (1, 5))])
def test_author_words_of_a_rewrite_are_the_authors(source_run, expected):
    source = ref('s', 'draft', REWRITE_SOURCE, at=1, source_run_id=source_run)
    draft = ref('d', 'draft', REWRITE_VARIANT, at=2, inputs=['s'], source_run_id='run1', author_words=VARIANT_WORDS)
    head = ref('h', 'edited', REWRITE_VARIANT, at=3, inputs=['d'], source_run_id='run2')
    assert words(head, source, draft) == expected


def test_author_words_hold_without_a_named_source():
    draft = ref('d', 'draft', REWRITE_VARIANT, at=2, source_run_id='run1', author_words=VARIANT_WORDS)
    assert words(ref('h', 'manual', REWRITE_VARIANT, at=3), draft) == (3, 5)


@pytest.mark.parametrize('kind,spans', [('edited', [(0, 3)]), ('draft', []), ('draft', [(3, 3)]), ('draft', [(-1, 2)]),
                                        ('draft', [(4, 8), (7, 9)]), ('draft', [(9, 12), (0, 3)])])
def test_author_words_must_be_ordered_spans_of_a_draft(kind, spans):
    with pytest.raises(ValueError):
        ref('d', kind, REWRITE_VARIANT, author_words=spans)


def test_a_version_without_author_words_does_not_write_the_field():
    assert 'author_words' not in ref('d', 'draft', REWRITE_VARIANT).model_dump()


# #776: the author's draft is compared with the scene's earlier AI texts, as manual prose is.
@pytest.mark.parametrize(('text', 'expected'), [(TWEAK, (3, 7)), (MODEL, (7, 7)), (OWN, (0, 5))])
def test_author_draft_over_a_model_draft_keeps_the_models_words(text, expected):
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    draft = ref('a', 'draft', text, at=2)
    assert words(ref('e', 'edited', text, at=4, inputs=['a'], source_run_id='edit'), model, draft) == expected


def test_editor_loop_copy_of_a_revised_model_draft_keeps_its_marks():
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    draft = ref('a', 'draft', TWEAK, at=2)
    copy = ref('c', 'draft', TWEAK, at=3, inputs=['a'], source_run_id='loop')
    assert words(ref('e', 'edited', TWEAK, at=4, inputs=['c'], source_run_id='loop'), model, draft, copy) == (3, 7)


def test_author_draft_is_not_compared_with_a_later_model_draft():
    draft = ref('a', 'draft', AUTHOR, at=1)
    model = ref('m', 'draft', MODEL, at=2, source_run_id='run1')
    assert words(ref('e', 'edited', AUTHOR, at=3, inputs=['a'], source_run_id='edit'), draft, model) == (0, 6)


def test_exact_copy_of_a_short_model_draft_is_the_models():
    model = ref('m', 'draft', 'Добрий день.', at=1, source_run_id='run1')
    draft = ref('a', 'draft', 'Добрий день.', at=2)
    assert words(ref('e', 'edited', 'Добрий день.', at=3, inputs=['a'], source_run_id='edit'), model, draft) == (2, 2)


def test_author_draft_after_an_edit_takes_the_editors_words():
    # The editor of the author's draft adds «й тихо завмерла»; the author's next draft keeps that run of three words.
    first = ref('a', 'draft', AUTHOR, at=1)
    edited = ref('e', 'edited', EDITED, at=2, inputs=['a'], source_run_id='edit')
    text = 'Марко відчинив двері й тихо завмерла.'
    draft = ref('b', 'draft', text, at=3)
    assert words(ref('h', 'edited', text, at=4, inputs=['b'], source_run_id='edit2'), first, edited, draft) == (3, 6)


def test_author_draft_after_a_ghost_rewrite_takes_the_models_words_it_kept():
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    rewrite = ref('g', 'draft', TWEAK, at=2, ghost_rewrite=ghost('m'))
    text = 'Марко відчинила стару скриньку.'
    draft = ref('b', 'draft', text, at=3)
    assert words(ref('h', 'edited', text, at=4, inputs=['b'], source_run_id='edit'), model, rewrite, draft) == (3, 4)


def test_ghost_over_a_revised_model_draft_keeps_the_models_words():
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    draft = ref('a', 'draft', TWEAK, at=2)
    rewrite = ref('g', 'draft', TWEAK, at=3, ghost_rewrite=ghost('a'))
    assert words(ref('e', 'edited', TWEAK, at=4, inputs=['g'], source_run_id='edit'), model, draft, rewrite) == (3, 7)


def test_ghost_over_the_authors_outline_of_a_model_draft_is_the_authors():
    model = ref('m', 'draft', MODEL, at=1, source_run_id='run1')
    outline = ref('o', 'draft', MODEL, at=2, draft_form='outline')
    rewrite = ref('g', 'draft', OWN, at=3, ghost_rewrite=ghost('o'))
    shared = ref('s', 'draft', MODEL, at=4, ghost_rewrite=ghost('o'))
    assert words(ref('e', 'edited', OWN, at=5, inputs=['g'], source_run_id='edit'), model, outline, rewrite) == (0, 5)
    assert words(ref('f', 'edited', MODEL, at=5, inputs=['s'], source_run_id='edit'), model, outline, shared) == (0, 7)
