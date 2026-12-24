"""LITERARY-EDITOR: a review that writes into several scenes — quotes in earlier scenes, the whole book, repeats."""
import pytest

from storygen.generation.literary_review import apply_book, apply_repeats, apply_review
from storygen.storage.integrity import check_integrity
from tests.authoring.test_literary_notes import note
from tests.generation.test_literary_context import book, draft, outline, prose, proposal
from tests.generation.test_literary_review import mine, save, status, texts_of


def review(repo, story, scene, notes, *, before=lambda: None, spread=True):
    scene = repo.get_scene(scene.id)
    texts, state = texts_of(repo, story, scene), repo.get_comment_state(scene.id)
    before()
    return apply_review(repo, texts[-1], texts, notes, scene_revision=scene.revision,
                        comments_revision=state['expected_comments_revision'], spread=spread)


def whole(repo, story, scenes, notes, *, before=lambda: None, repeats=True):
    texts = texts_of(repo, story, repo.get_scene(scenes[-1].id))
    before()
    return apply_book(repo, story.id, texts, notes, repeats=repeats)


def left(repo, scene):
    """[(quote, [(kind, title)])] of the comments of the scene; None without a comment set."""
    notes = repo.get_comment_set(scene.id)
    return [(c.anchor.source_quote, [(m.kind, m.title) for m in c.marks]) for c in notes.comments] if notes else None


THREE = ('Кіт спав.', 'Дощ ішов.', 'Лампа горіла.')


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_stands_at_every_quote_and_is_counted_once(tmp_path):
    repo, story, scenes = book(tmp_path, *THREE)
    before = status(repo, story)
    result = review(repo, story, scenes[2], [note((3, 'Лампа'), (1, 'Кіт'), title='А')])
    assert (result.placed, result.unplaced) == (1, [])
    assert [left(repo, scene) for scene in scenes] == [[('Кіт', [('note', 'А')])], None, [('Лампа', [('note', 'А')])]]
    assert repo.get_comment_set(scenes[0].id).comments[0].marks[0].origin_scene_id == scenes[2].id
    assert repo.get_comment_set(scenes[0].id).comments[0].instruction.endswith('Порівняйте: сцена 3 — „Лампа“')
    assert result.versions == {scene.id: repo.get_scene(scene.id).heads['draft'] for scene in (scenes[0], scenes[2])}
    assert status(repo, story) == before and check_integrity(tmp_path).issues == []


@pytest.mark.req('LITERARY-EDITOR')
def test_a_review_of_one_scene_writes_only_there(tmp_path):
    repo, story, scenes = book(tmp_path, *THREE)
    result = review(repo, story, scenes[2], [note((3, 'Лампа'), (1, 'Кіт')), note((1, 'Кіт'), title='Б')], spread=False)
    assert (result.placed, [(u.title, u.reason) for u in result.unplaced]) == (1, [('Б', 'not_found')])
    assert (left(repo, scenes[0]), len(left(repo, scenes[2]))) == (None, 1)


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('spread', [True, False])
def test_a_new_review_takes_its_old_notes_out_of_every_scene(tmp_path, spread):
    repo, story, scenes = book(tmp_path, *THREE)
    review(repo, story, scenes[1], [note((2, 'Дощ'), (1, 'Кіт'), title='Друга')])
    review(repo, story, scenes[2], [note((3, 'Лампа'), (1, 'Кіт спав'), title='Третя')])
    assert left(repo, scenes[0]) == [('Кіт спав', [('note', 'Друга'), ('note', 'Третя')])]
    head = repo.get_scene(scenes[0].id).heads['draft']
    review(repo, story, scenes[2], [], spread=spread)
    assert [left(repo, scene) for scene in scenes] == [[('Кіт спав', [('note', 'Друга')])], [('Дощ', [('note', 'Друга')])], []]
    assert repo.get_scene(scenes[0].id).heads['draft'] == head
    review(repo, story, scenes[0], [])
    assert left(repo, scenes[0]) == [('Кіт спав', [('note', 'Друга')])]


@pytest.mark.req('LITERARY-EDITOR')
def test_old_notes_leave_a_draft_older_than_the_prose_without_a_copy(tmp_path):
    repo, story, scenes = book(tmp_path, *THREE)
    review(repo, story, scenes[2], [note((3, 'Лампа'), (1, 'Кіт'))])
    head = repo.get_scene(scenes[0].id).heads['draft']
    prose(repo, scenes[0].id, 'Кіт прокинувся.')
    review(repo, story, scenes[2], [])
    assert (left(repo, scenes[0]), repo.get_scene(scenes[0].id).heads['draft']) == ([], head)


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('what', ['proposal', 'outline'])
def test_a_quoted_scene_that_is_not_reviewed_keeps_its_quote_in_the_text(tmp_path, what):
    repo, story, scenes = book(tmp_path, *THREE)
    stop = {'proposal': lambda: proposal(repo, story, scenes[0], 'edit', {'editor_import': {'x': 1}}),
            'outline': lambda: outline(repo, draft(repo, scenes[0].id, 'Кіт: 1. Крок.').id)}[what]
    stop()
    result = review(repo, story, scenes[2], [note((3, 'Лампа'), (1, 'Кіт'))])
    assert (result.placed, result.unplaced, left(repo, scenes[0])) == (1, [], None)
    assert 'сцена 1 — „Кіт“' in repo.get_comment_set(scenes[2].id).comments[0].instruction


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_only_on_a_blocked_scene_is_shown_in_the_summary(tmp_path):
    repo, story, scenes = book(tmp_path, *THREE)
    proposal(repo, story, scenes[0], 'edit', {'editor_import': {'x': 1}})
    result = review(repo, story, scenes[2], [note((1, 'Кіт'))])
    assert (result.placed, [(u.reason, u.scene) for u in result.unplaced]) == (0, [('blocked', 1)])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_that_quotes_a_changed_scene_stands_nowhere(tmp_path):
    repo, story, scenes = book(tmp_path, *THREE)
    result = review(repo, story, scenes[2], [note((3, 'Лампа'), (1, 'Кіт'))], before=lambda: prose(repo, scenes[0].id, 'Кіт спав. Дощ.'))
    assert (result.placed, [(u.reason, u.scene) for u in result.unplaced]) == (0, [('source_changed', 1)])
    assert [left(repo, scene) for scene in scenes] == [None, None, None]


REPEATED = ('Лампа тихо горіла. Кіт.', 'Дощ. Лампа тихо горіла.', 'Лампа тихо горіла. Ніч.')


@pytest.mark.req('LITERARY-EDITOR')
def test_repeats_come_with_a_review_and_a_new_one_replaces_them(tmp_path):
    repo, story, scenes = book(tmp_path, *REPEATED)
    result = review(repo, story, scenes[1], [note((2, 'Дощ'), title='А')])
    assert (result.placed, result.repeats, result.repeats_dropped) == (1, 1, 0)
    assert left(repo, scenes[1]) == [('Дощ', [('note', 'А')]), ('Лампа тихо горіла', [('repeat', 'Лампа тихо горіла')])]
    assert repo.get_comment_set(scenes[1].id).comments[1].instruction == 'Повтор: „Лампа тихо горіла“ — ще в сценах 1, 3'
    prose(repo, scenes[2].id, 'Ніч.')
    review(repo, story, scenes[1], [])
    assert repo.get_comment_set(scenes[1].id).comments[0].instruction == 'Повтор: „Лампа тихо горіла“ — ще в сцені 1'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_dismissed_repeat_stays_out_of_its_scene_only(tmp_path):
    repo, story, scenes = book(tmp_path, *REPEATED)
    apply_repeats(repo, story.id, scenes[1].id)
    save(repo, scenes[1].id, drop=[repo.get_comment_set(scenes[1].id).comments[0].id])
    assert [d.kind for d in repo.get_comment_set(scenes[1].id).dismissed] == ['repeat']
    assert [apply_repeats(repo, story.id, scene.id).repeats for scene in scenes[1:]] == [0, 1]


@pytest.mark.req('LITERARY-EDITOR')
def test_only_repeats_leave_the_notes_and_the_author_alone_and_write_once(tmp_path):
    repo, story, scenes = book(tmp_path, *REPEATED)
    draft(repo, scenes[1].id, REPEATED[1])
    save(repo, scenes[1].id, extra=[mine(REPEATED[1], 'тихо')])
    review(repo, story, scenes[1], [note((2, 'Дощ'), title='А')])
    before = repo.get_comment_set(scenes[1].id)
    result = apply_repeats(repo, story.id, scenes[1].id)
    assert (result.repeats, repo.get_comment_set(scenes[1].id)) == (1, before)
    assert sorted(quote for quote, _ in left(repo, scenes[1])) == ['Дощ', 'горіла', 'тихо']


@pytest.mark.req('LITERARY-EDITOR')
def test_names_of_the_cards_do_not_make_a_repeat(tmp_path):
    from storygen.characters.service import save_character_material
    repo, story, scenes = book(tmp_path, 'Олена дала Гнатові чашку.', 'Олена дала Гнатові чашку.')
    assert apply_repeats(repo, story.id, scenes[1].id).repeats == 1
    save_character_material(repo, story.id, [{'name': 'Олена', 'entries': []}, {'name': 'Гнат', 'entries': []}],
                            repo.get_story(story.id).revision)
    assert (apply_repeats(repo, story.id, scenes[1].id).repeats, left(repo, scenes[1])) == (0, [])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_whole_book_review_writes_every_scene(tmp_path):
    repo, story, scenes = book(tmp_path, *REPEATED)
    review(repo, story, scenes[1], [note((2, 'Дощ'), title='По сценах')])
    result = whole(repo, story, scenes, [note((1, 'Кіт'), (3, 'Ніч'), title='Книга'), note((2, 'Немає'), title='Ніде')])
    assert (result.placed, result.repeats, [u.title for u in result.unplaced]) == (1, 2, ['Ніде'])
    assert left(repo, scenes[0]) == [('Кіт', [('note', 'Книга')])]
    assert left(repo, scenes[1]) == [('Дощ', [('note', 'По сценах')]), ('Лампа тихо горіла', [('repeat', 'Лампа тихо горіла')])]
    assert left(repo, scenes[2]) == [('Лампа тихо горіла', [('repeat', 'Лампа тихо горіла')]), ('Ніч', [('note', 'Книга')])]
    mark = repo.get_comment_set(scenes[2].id).comments[1].marks[0]
    assert (mark.reading, mark.origin_scene_id) == ('book', scenes[0].id)
    whole(repo, story, scenes, [], repeats=False)
    assert [left(repo, scene) for scene in scenes] == [
        [], [('Дощ', [('note', 'По сценах')]), ('Лампа тихо горіла', [('repeat', 'Лампа тихо горіла')])],
        [('Лампа тихо горіла', [('repeat', 'Лампа тихо горіла')])]]
    assert check_integrity(tmp_path).issues == []


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_changed_during_the_whole_book_review_gets_nothing_and_the_rest_do(tmp_path):
    repo, story, scenes = book(tmp_path, *THREE)
    result = whole(repo, story, scenes, [note((1, 'Кіт'), title='А'), note((2, 'Дощ'), title='Б')],
                   before=lambda: prose(repo, scenes[0].id, 'Кіт прокинувся.'))
    assert (result.placed, [(u.title, u.reason, u.scene) for u in result.unplaced]) == (1, [('А', 'source_changed', 1)])
    assert [left(repo, scene) for scene in scenes] == [None, [('Дощ', [('note', 'Б')])], None]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_comment_the_author_adds_during_the_whole_book_review_stays(tmp_path):
    repo, story, scenes = book(tmp_path, *THREE)
    draft(repo, scenes[0].id, THREE[0])
    result = whole(repo, story, scenes, [note((1, 'Кіт'), title='А')], before=lambda: save(repo, scenes[0].id, extra=[mine(THREE[0], 'спав')]))
    assert (result.placed, [quote for quote, _ in left(repo, scenes[0])]) == (1, ['Кіт', 'спав'])


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('spread', [True, False])
def test_another_scene_changed_at_the_moment_of_writing_does_not_undo_the_review(tmp_path, monkeypatch, spread):
    repo, story, scenes = book(tmp_path, *THREE)
    review(repo, story, scenes[2], [note((3, 'Лампа'), (1, 'Кіт'), title='Стара')])
    save_first = repo.save_draft_with_comments

    def racing(scene_id, *args, **options):
        if scene_id == scenes[0].id:
            monkeypatch.setattr(repo, 'save_draft_with_comments', save_first)
            draft(repo, scene_id, 'Кіт утік.')
        return save_first(scene_id, *args, **options)
    monkeypatch.setattr(repo, 'save_draft_with_comments', racing)
    result = review(repo, story, scenes[2], [note((3, 'Лампа'), (1, 'Кіт'), title='Нова'), note((1, 'спав'), title='Лише там')], spread=spread)
    reason = {True: 'source_changed', False: 'not_found'}[spread]
    assert (result.placed, [(u.title, u.reason) for u in result.unplaced]) == (1, [('Лише там', reason)])
    assert left(repo, scenes[2]) == [('Лампа', [('note', 'Нова')])]
    assert repo.read_text(repo.get_scene(scenes[0].id).heads['draft']) == 'Кіт утік.'
    assert check_integrity(tmp_path).issues == []


@pytest.mark.req('LITERARY-EDITOR')
def test_the_whole_book_review_leaves_a_blocked_scene_alone(tmp_path):
    repo, story, scenes = book(tmp_path, *REPEATED)
    proposal(repo, story, scenes[1], 'edit', {'editor_import': {'x': 1}})
    result = whole(repo, story, scenes, [note((2, 'Дощ'), title='А')])
    assert (result.placed, result.repeats, [(u.reason, u.scene) for u in result.unplaced]) == (0, 1, [('blocked', 2)])
    assert left(repo, scenes[1]) is None


@pytest.mark.req('LITERARY-EDITOR')
def test_an_english_book_names_its_repeats_in_english(tmp_path):
    repo, story, scenes = book(tmp_path, 'She sat on the old wooden bed.', 'She sat on the old wooden bed.', language='en')
    assert apply_repeats(repo, story.id, scenes[1].id).repeats == 1
    assert repo.get_comment_set(scenes[1].id).comments[0].instruction == 'Repeat: “She sat on the old wooden bed” — also in scene 1'


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('spread', [True, False])
def test_another_draft_that_cannot_be_read_does_not_stop_the_review(tmp_path, spread):
    repo, story, scenes = book(tmp_path, *THREE)
    review(repo, story, scenes[2], [note((3, 'Лампа'), (1, 'Кіт'), title='Стара')])
    save(repo, scenes[0].id, extra=[mine(THREE[0], 'спав')])
    draft(repo, scenes[0].id, '&#128;— Зовсім інше.', 'markdown')
    hidden = repo.get_comment_set(scenes[0].id)
    result = review(repo, story, scenes[2], [note((3, 'Лампа'), title='Нова')], spread=spread)
    assert (result.placed, left(repo, scenes[2])) == (1, [('Лампа', [('note', 'Нова')])])
    assert (hidden.revision, hidden.comments, repo.get_comment_set(scenes[0].id)) == (2, [], hidden)


@pytest.mark.req('LITERARY-EDITOR')
def test_an_old_draft_that_cannot_be_read_does_not_stop_the_review_of_newer_prose(tmp_path):
    repo, story, scenes = book(tmp_path, *THREE)
    review(repo, story, scenes[2], [note((3, 'Лампа'), title='Стара')])
    save(repo, scenes[2].id, extra=[mine(THREE[2], 'горіла')])
    draft(repo, scenes[2].id, '&#128;— Зовсім інше.', 'markdown')
    prose(repo, scenes[2].id, 'Свічка згасла.')
    assert review(repo, story, scenes[2], []).placed == 0
    assert (repo.get_comment_set(scenes[2].id).revision, left(repo, scenes[2])) == (2, [])


@pytest.mark.req('R23-COMMENTS')
def test_a_copy_of_the_prose_takes_no_comments_of_a_replaced_draft(tmp_path):
    repo, story, scenes = book(tmp_path, *THREE)
    draft(repo, scenes[2].id, THREE[2])
    save(repo, scenes[2].id, extra=[mine(THREE[2], 'горіла')])
    draft(repo, scenes[2].id, 'Свічка горіла.')
    prose(repo, scenes[2].id, 'Лампа горіла яскраво.')
    result = review(repo, story, scenes[2], [note((3, 'Лампа'), title='Нова')])
    assert (result.created_draft, left(repo, scenes[2])) == (True, [('Лампа', [('note', 'Нова')])])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_dismissed_repeat_stays_dismissed_when_only_an_ending_changes(tmp_path):
    repo, story, scenes = book(tmp_path, 'Стара лампа тихо горіла.', 'Стара лампа тихо горіла.')
    assert apply_repeats(repo, story.id, scenes[1].id).repeats == 1
    save(repo, scenes[1].id, drop=[repo.get_comment_set(scenes[1].id).comments[0].id])
    save(repo, scenes[1].id, text='Стара лампа тихо горіли.')
    assert (len(repo.get_comment_set(scenes[1].id).dismissed), apply_repeats(repo, story.id, scenes[1].id).repeats) == (1, 0)
    save(repo, scenes[1].id, text='Стара свічка тихо згасла.')
    assert repo.get_comment_set(scenes[1].id).dismissed == []


@pytest.mark.req('LITERARY-EDITOR')
def test_a_quote_is_looked_for_once_in_a_text_however_many_scenes_are_written(tmp_path, monkeypatch):
    from storygen.authoring import literary_notes
    repo, story, scenes = book(tmp_path, *THREE)
    asked, find = [], literary_notes.find_quote
    monkeypatch.setattr(literary_notes, 'find_quote', lambda parts, quote: asked.append(quote) or find(parts, quote))
    whole(repo, story, scenes, [note((1, 'Немає такого'))])
    assert asked == ['Немає такого'] * 3
