"""LITERARY-EDITOR: a review writes comments of the draft in one transaction and never changes the prose."""
import pytest

from storygen.authoring.comments import CommentPayload, CommentSet
from storygen.domain import RevisionConflict, VersionRef
from storygen.generation.literary_material import working_text
from storygen.storage.comment_store import LiteraryWrite
from storygen.storage.integrity import check_integrity
from storygen.generation.literary_review import apply_review
from storygen.storage.material_status import material_status
from tests.authoring.test_literary_notes import note
from tests.generation.test_literary_context import book, draft, outline, prose, proposal


def texts_of(repo, story, target):
    view = repo.context_view(story.id)
    return [text for s in view.list_scenes(story.id) if s.position <= target.position and (text := working_text(view, s))]


def review(repo, story, scene, notes, *, before=lambda: None):
    """What the run does: capture the revisions with the texts, call the model (`before`), then write."""
    scene = repo.get_scene(scene.id)
    texts = texts_of(repo, story, scene)
    revision = repo.get_comment_state(scene.id)['expected_comments_revision']
    before()
    return apply_review(repo, texts[-1], texts, notes, scene_revision=scene.revision, comments_revision=revision)


def save(repo, scene_id, *, text=None, drop=(), change=None, author_save=True, extra=(), closed=None):
    """The author saves the draft with its comments: without `drop`, with new instructions from `change`; `closed` — why."""
    state = repo.get_comment_state(scene_id)
    scene, notes = state['scene'], state['comment_set']
    kept = [{'id': c.id, 'instruction': (change or {}).get(c.id, c.instruction), 'anchor': c.anchor.model_dump()}
            for c in (notes.comments if notes else []) if c.id not in drop]
    head = repo.get_version(scene.heads['draft'])
    return repo.save_draft_with_comments(
        scene_id, repo.read_text(head.id) if text is None else text, head.content_format, scene.revision, state['expected_comments_revision'],
        CommentPayload.model_validate({'general': notes.general if notes else '', 'comments': [*kept, *extra]}),
        expected_source_version_id=head.id, author_save=author_save, closed=closed)['comment_set']


def mine(text, quote, id='mine', instruction='Моє.'):
    start = text.index(quote)
    return {'id': id, 'instruction': instruction, 'anchor': {'start': start, 'end': start + len(quote), 'source_quote': quote, 'display_quote': quote}}


def status(repo, story):
    return material_status(repo.context_view(story.id))


@pytest.mark.req('LITERARY-EDITOR')
def test_notes_on_a_newer_draft_keep_its_version(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    ref = draft(repo, scene.id, 'Лампа горіла.')
    result = review(repo, story, scene, [note('Лампа')])
    stored = repo.get_comment_set(scene.id)
    assert (result.version_id, result.created_draft, result.placed) == (ref.id, False, 1)
    assert (stored.source_version_id, stored.revision, [c.anchor.source_quote for c in stored.comments]) == (ref.id, 1, ['Лампа'])
    assert stored.comments[0].marks[0].origin_scene_id == scene.id
    assert check_integrity(tmp_path).issues == []


@pytest.mark.req('LITERARY-EDITOR')
def test_notes_on_the_prose_create_a_draft_with_the_same_bytes(tmp_path):
    repo, story, scenes = book(tmp_path, None, 'Далі.')
    prose(repo, scenes[0].id, '**Лампа** горіла.\r\n\r\nТихо.', 'markdown')
    old = draft(repo, scenes[0].id, 'Стара чернетка.')
    outline(repo, old.id)
    from tests.generation.test_literary_context import stamp
    stamp(repo, old.id, '2020-01-01')
    head = repo.get_scene(scenes[0].id).heads['prose']
    before = status(repo, story)
    result = review(repo, story, scenes[0], [note('Лампа горіла')])
    ref, source = repo.get_version(result.version_id), repo.get_version(head)
    assert (result.created_draft, repo.get_scene(scenes[0].id).heads['draft']) == (True, ref.id)
    assert (ref.kind, ref.sha256, ref.content_format, ref.literary_copy_of, ref.draft_form) == ('draft', source.sha256, source.content_format, head, None)
    assert repo.get_scene(scenes[0].id).heads['prose'] == head
    after = status(repo, story)
    for item in (before, after):
        item[scenes[0].id].pop('draft_form', None)
    assert after == before
    assert check_integrity(tmp_path).issues == []


@pytest.mark.req('LITERARY-EDITOR')
def test_no_notes_write_nothing(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Лампа.')
    before = repo.get_scene(scene.id)
    result = review(repo, story, scene, [note('Чого немає')])
    assert (result.version_id, result.created_draft, [u.reason for u in result.unplaced]) == (None, False, ['not_found'])
    assert repo.get_scene(scene.id) == before and repo.get_comment_set(scene.id) is None


def blobs(root):
    return sorted(p.name for p in root.rglob('versions/*.txt'))


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('what', ['prose', 'draft', 'comments', 'proposal'])
def test_a_scene_changed_during_the_call_gets_nothing(tmp_path, what):
    repo, story, (scene,) = book(tmp_path, 'Лампа.')
    text = 'Чернетка.'
    draft(repo, scene.id, text)
    prose(repo, scene.id, 'Лампа горіла.')
    changes = {'prose': lambda: prose(repo, scene.id, 'Лампа згасла.'), 'draft': lambda: draft(repo, scene.id, 'Нова чернетка.'),
               'comments': lambda: save(repo, scene.id, extra=[mine(text, 'Чернетка')]),
               'proposal': lambda: proposal(repo, story, scene, 'edit', {'editor_import': {'x': 1}})}
    seen = {}

    def change():
        changes[what]()
        seen.update(scene=repo.get_scene(scene.id), notes=repo.get_comment_set(scene.id), files=blobs(tmp_path))
    with pytest.raises(RevisionConflict, match='Сцену змінено під час перевірки'):
        review(repo, story, scene, [note('Лампа')], before=change)
    assert (repo.get_scene(scene.id), repo.get_comment_set(scene.id), blobs(tmp_path)) == (seen['scene'], seen['notes'], seen['files'])


@pytest.mark.req('LITERARY-EDITOR')
def test_author_comments_move_to_the_copy_of_the_prose(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    text = 'Лампа горіла. Кіт спав. Дощ ішов.'
    old = draft(repo, scene.id, text)
    save(repo, scene.id, extra=[mine(text, 'Лампа', 'one'), mine(text, 'Кіт', 'two'), mine(text, 'Дощ', 'none')])
    prose(repo, scene.id, 'Лампа горить. Кіт і кіт. Кіт пішов.')
    review(repo, story, scene, [note('Лампа горить')])
    stored = {c.id: c.anchor for c in repo.get_comment_set(scene.id).comments}
    assert (stored['one'].state, stored['one'].start) == ('valid', 0)
    assert [(stored[id].state, stored[id].origin.version_id, stored[id].source_quote) for id in ('two', 'none')] == [
        ('needs_review', old.id, 'Кіт'), ('needs_review', old.id, 'Дощ')]
    assert len(stored) == 4 and check_integrity(tmp_path).issues == []


@pytest.mark.req('LITERARY-EDITOR')
def test_every_comment_of_an_old_draft_survives_the_review_of_a_newer_prose(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    text = ' '.join(f'слово{i:02}' for i in range(60))
    draft(repo, scene.id, text)
    save(repo, scene.id, extra=[mine(text, f'слово{i:02}', f'm{i:02}') for i in range(40)])
    prose(repo, scene.id, text.replace('слово07', 'інше') + ' кінець')
    review(repo, story, scene, [note('кінець')])
    comments = repo.get_comment_set(scene.id).comments
    assert sorted(c.id for c in comments if not c.marks) == [f'm{i:02}' for i in range(40)]
    assert [c.id for c in comments if c.anchor.state == 'needs_review'] == ['m07']


@pytest.mark.req('LITERARY-EDITOR')
def test_a_second_review_replaces_the_first_and_keeps_what_the_author_changed(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    text = 'Лампа горіла. Кіт спав.'
    draft(repo, scene.id, text)
    review(repo, story, scene, [note('Лампа', title='А'), note('Кіт', title='Б')])
    first = {c.marks[0].title: c.id for c in repo.get_comment_set(scene.id).comments}
    save(repo, scene.id, change={first['Б']: 'Переписав сам.'})
    review(repo, story, scene, [note('горіла', title='В')])
    assert [(c.instruction, [m.title for m in c.marks]) for c in repo.get_comment_set(scene.id).comments] == [
        ('Літературний редактор: В\nПояснення.', ['В']), ('Переписав сам.', [])]


@pytest.mark.req('LITERARY-EDITOR')
def test_an_empty_second_review_removes_the_old_notes(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    draft(repo, scene.id, 'Лампа горіла.')
    review(repo, story, scene, [note('Лампа')])
    review(repo, story, scene, [])
    assert repo.get_comment_set(scene.id).comments == [] and repo.get_comment_set(scene.id).dismissed == []


def reviewed(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    draft(repo, scene.id, 'Лампа горіла. Кіт спав.')
    review(repo, story, scene, [note('Лампа горіла', title='А')])
    return repo, story, scene, repo.get_comment_set(scene.id).comments[0].id


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_the_author_deleted_is_remembered_while_its_quote_stands(tmp_path):
    repo, story, scene, id = reviewed(tmp_path)
    assert [(d.kind, d.quote, d.title) for d in save(repo, scene.id, drop=[id]).dismissed] == [('note', 'Лампа горіла', 'А')]
    result = review(repo, story, scene, [note('Лампа горіла', title='Знову')])
    assert ([u.reason for u in result.unplaced], repo.get_comment_set(scene.id).comments) == (['dismissed'], [])
    assert save(repo, scene.id, text='Лампа світила. Кіт спав.').dismissed == []


def closings(notes):
    return [(item.comment_id, item.reason) for item in notes.closed], [item.quote for item in notes.dismissed]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_closed_as_fixed_may_come_back(tmp_path):
    repo, story, scene, id = reviewed(tmp_path)
    saved = save(repo, scene.id, text='Лампа горіла. Собака спав.', drop=[id], closed={id: 'fixed'})
    assert closings(saved) == ([(id, 'fixed')], [])
    review(repo, story, scene, [note('Лампа горіла', title='Знову')])
    assert [c.marks[0].title for c in repo.get_comment_set(scene.id).comments] == ['Знову']


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('text, dismissed', [('Лампа горіла. Кіт спав.', ['Лампа горіла']), ('Лампа світила. Кіт спав.', [])])
def test_a_note_closed_as_wrong_is_dismissed_while_its_quote_stands(tmp_path, text, dismissed):
    repo, _, scene, id = reviewed(tmp_path)
    assert closings(save(repo, scene.id, text=text, drop=[id], closed={id: 'invalid'})) == ([(id, 'invalid')], dismissed)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_the_author_rewrote_is_closed_but_not_dismissed(tmp_path):
    repo, _, scene, id = reviewed(tmp_path)
    save(repo, scene.id, change={id: 'Моє.'})
    assert closings(save(repo, scene.id, drop=[id], closed={id: 'invalid'})) == ([(id, 'invalid')], [])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_repeat_closed_as_fixed_is_not_dismissed(tmp_path):
    repo, _, scene, id = reviewed(tmp_path)
    notes = repo.get_comment_set(scene.id)
    mark = notes.comments[0].marks[0].model_copy(update={'kind': 'repeat'})
    payload = CommentPayload.model_validate({'comments': [notes.comments[0].model_dump()]})
    repo.save_draft_with_comments(scene.id, 'Лампа горіла. Кіт спав.', 'plain', repo.get_scene(scene.id).revision, notes.revision, payload,
                                  expected_source_version_id=notes.source_version_id, literary=LiteraryWrite(marks={id: [mark]}))
    assert closings(save(repo, scene.id, drop=[id], closed={id: 'fixed'})) == ([(id, 'fixed')], [])


@pytest.mark.req('LITERARY-EDITOR')
def test_only_a_comment_this_save_removed_is_closed_and_only_once(tmp_path):
    repo, story, scene, _ = reviewed(tmp_path)
    review(repo, story, scene, [note('Лампа горіла', title='А'), note('Кіт спав', title='Б')])
    first, second = repo.get_comment_set(scene.id).comments
    saved = save(repo, scene.id, drop=[first.id], closed={'ніколи-не-було': 'fixed', second.id: 'invalid', first.id: 'fixed'})
    assert closings(saved) == ([(first.id, 'fixed')], [])
    after = save(repo, scene.id, text='Лампа горіла. Кіт спав. Ніч.')
    assert (after.revision, after.closed) == (saved.revision + 1, [])
    assert 'closed' not in after.model_dump()


@pytest.mark.req('LITERARY-EDITOR')
def test_deleting_a_note_together_with_its_phrase_is_not_a_dismissal(tmp_path):
    repo, _, scene, id = reviewed(tmp_path)
    assert save(repo, scene.id, drop=[id], text='Лампа світила. Кіт спав.').dismissed == []


@pytest.mark.req('LITERARY-EDITOR')
def test_a_merged_comment_leaves_a_record_per_note(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    draft(repo, scene.id, 'Лампа горіла тьмяно.')
    review(repo, story, scene, [note('Лампа горіла', title='А'), note('горіла тьмяно', title='Б')])
    (comment,) = repo.get_comment_set(scene.id).comments
    assert [d.title for d in save(repo, scene.id, drop=[comment.id]).dismissed] == ['А', 'Б']


@pytest.mark.req('LITERARY-EDITOR')
def test_other_writers_add_no_dismissals_but_keep_them(tmp_path):
    repo, story, scene, id = reviewed(tmp_path)
    assert save(repo, scene.id, drop=[id], author_save=False).dismissed == []
    review(repo, story, scene, [note('Лампа горіла', title='А'), note('Кіт спав', title='Б')])
    first, second = repo.get_comment_set(scene.id).comments
    save(repo, scene.id, drop=[first.id])
    assert [d.title for d in save(repo, scene.id, drop=[second.id], author_save=False).dismissed] == ['А']


@pytest.mark.req('LITERARY-EDITOR')
def test_dismissals_are_not_limited_in_number(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    words = [f'слово{i:03}' for i in range(301)]
    draft(repo, scene.id, ' '.join(words))
    for start in range(0, 301, 100):
        review(repo, story, scene, [note(word) for word in words[start:start + 100]])
        save(repo, scene.id, drop=[c.id for c in repo.get_comment_set(scene.id).comments])
    assert [d.quote for d in repo.get_comment_set(scene.id).dismissed] == words


@pytest.mark.req('LITERARY-EDITOR')
def test_marks_from_the_client_are_ignored(tmp_path):
    repo, _, scene, id = reviewed(tmp_path)
    before = repo.get_comment_set(scene.id)
    forged = {**mine('Лампа горіла. Кіт спав.', 'Кіт'), 'marks': [{'kind': 'nonsense'}]}
    stored = save(repo, scene.id, extra=[forged])
    assert [c.marks for c in stored.comments] == [before.comments[0].marks, []]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_that_quotes_a_scene_changed_since_is_not_written(tmp_path):
    repo, story, scenes = book(tmp_path, 'Свічка.', 'Лампа.')
    result = review(repo, story, scenes[1], [note((2, 'Лампа'), (1, 'Свічка'))], before=lambda: prose(repo, scenes[0].id, 'Світло.'))
    assert [(u.reason, u.scene) for u in result.unplaced] == [('source_changed', 1)]
    assert repo.get_comment_set(scenes[1].id) is None


@pytest.mark.req('LITERARY-EDITOR')
def test_old_payloads_do_not_change(tmp_path):
    repo, _, (scene,) = book(tmp_path, 'Проза.')
    text = 'Лампа горіла.'
    ref = draft(repo, scene.id, text)
    stored = save(repo, scene.id, extra=[mine(text, 'Лампа')])
    assert set(stored.model_dump()) == {'id', 'story_id', 'scene_id', 'material_kind', 'revision', 'source_version_id', 'source_sha256',
                                        'content_format', 'general', 'comments', 'created_at'}
    assert set(stored.comments[0].model_dump()) == {'id', 'instruction', 'anchor'}
    assert 'literary_copy_of' not in ref.model_dump()
    assert CommentSet.model_validate_json(stored.model_dump_json()) == stored


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('broken', ['missing', 'other_scene', 'other_bytes'])
def test_fsck_reports_a_copy_of_the_wrong_version(tmp_path, broken):
    repo, story, scenes = book(tmp_path, 'Лампа.', 'Лампа.')
    result = review(repo, story, scenes[0], [note('Лампа')])
    source = {'missing': 'nope', 'other_scene': scenes[1].heads['prose'],
              'other_bytes': repo.save_version(story.id, scenes[0].id, 'manual', 'Інше.', []).id}[broken]
    ref = repo.get_version(result.version_id)
    with repo.db.connection() as db:
        db.execute('UPDATE versions SET payload=? WHERE id=?',
                   (VersionRef.model_validate({**ref.model_dump(), 'literary_copy_of': source}).model_dump_json(), ref.id))
    assert [(i.code, i.path) for i in check_integrity(tmp_path).issues] == [('invalid_literary_copy', ref.id)]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_dismissed_note_never_refuses_a_save(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    draft(repo, scene.id, 'Лампа горіла.', 'markdown')
    review(repo, story, scene, [note('Лампа горіла', title='А')])
    save(repo, scene.id, drop=[repo.get_comment_set(scene.id).comments[0].id])
    assert [d.title for d in save(repo, scene.id, text='\u00a0— Привіт. Лампа горіла.').dismissed] == ['А']
    assert save(repo, scene.id, text='Інший текст.').dismissed == []


@pytest.mark.req('LITERARY-EDITOR')
def test_a_comment_on_two_paragraphs_is_not_narrowed_to_the_first(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    text = 'Перший абзац.\n\nДругий абзац.'
    old = draft(repo, scene.id, text, 'markdown')
    save(repo, scene.id, extra=[mine(text, text)])
    prose(repo, scene.id, 'Перший абзац.\n\nДругий, інший. Кінець.', 'markdown')
    review(repo, story, scene, [note('Кінець')])
    comment = next(c for c in repo.get_comment_set(scene.id).comments if c.id == 'mine')
    assert (comment.anchor.state, comment.anchor.source_quote, comment.anchor.origin.version_id) == ('needs_review', text, old.id)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_changed_second_line_of_the_quote_is_not_a_dismissal(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    draft(repo, scene.id, 'Лампа горіла\nтьмяно.', 'markdown')
    review(repo, story, scene, [note('Лампа горіла тьмяно')])
    (comment,) = repo.get_comment_set(scene.id).comments
    assert save(repo, scene.id, drop=[comment.id], text='Лампа горіла\nяскраво.').dismissed == []
