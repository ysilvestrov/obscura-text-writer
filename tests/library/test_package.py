"""The publication package for the Obscura library (PR 3, task 2): one capture, a manifest of exactly the server's keys."""
import hashlib
import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from storygen.application.exports import export_story
from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.generation.dependencies import save_manual_prose
from storygen.library.package import Confirmations, build_package, cover_key, preflight
from storygen.publication.book import capture
from storygen.publication_models import PublicationData
from storygen.storage import series as series_store
from storygen.storage.book_structure import put_structure
from storygen.storage.repository import Repository

ZERO = ContentRating(sexual=0, violence=0, themes=0)
PROSE = {
    'Ранок': ('Він **біг**.\n\nВона *спала* тихо.\n', 'markdown'),
    'Обід': ('Суп остиг.\n', 'plain'),
    'Вечір': ('Ніч прийшла.\n\nЗорі світили.\n', 'plain'),
}
SECTIONS = [
    {'title': 'Ранок', 'paragraphs': [
        [{'text': 'Він '}, {'text': 'біг', 'bold': True}, {'text': '.'}],
        [{'text': 'Вона '}, {'text': 'спала', 'italic': True}, {'text': ' тихо.'}],
    ]},
    {'title': 'Обід', 'paragraphs': [[{'text': 'Суп остиг.'}]]},
    {'title': 'Вечір', 'paragraphs': [[{'text': 'Ніч прийшла.'}], [{'text': 'Зорі світили.'}]]},
]
EMPTY_CARD = ['Задайте віковий рейтинг твору', 'Додайте хоча б один підпис автора', 'Додайте анотацію',
              'Додайте обкладинку', 'Вкажіть участь ШІ та збережіть картку', 'Сцена «Пролог» ще без прози', 'Задайте токен публікації']


def png():
    image = io.BytesIO()
    Image.new('RGB', (20, 30), 'red').save(image, format='PNG')
    return image.getvalue()


def written(repo):
    """A rated story with three scenes of prose: (story, scenes, version IDs)."""
    story = repo.create_story(StoryCreate(title='Робоча назва', content_rating=ZERO))
    scenes = [repo.create_scene(story.id, SceneCreate(title=title)) for title in PROSE]
    versions = [save_manual_prose(repo, scene.id, PROSE[scene.title][0], 0, PROSE[scene.title][1]).id for scene in scenes]
    return story, scenes, versions


def upload_cover(repo, story):
    return repo.publication('upload_cover', story_id=story.id, content=png()).id


def save_card(repo, story, cover_id, **fields):
    """A full card; `fields` override its defaults. Returns the author's signature ID."""
    author = repo.publication('create_signature', display_name='Ліна Вітер')
    values = {'title': 'Публічна назва', 'author_ids': [author.id], 'language': 'uk', 'genres': ['short_story'],
              'annotation': 'Про один день.', 'cover_id': cover_id, 'ai_involvement': 'assisted', **fields}
    repo.publication('save_card', story_id=story.id, data=PublicationData(**values), expected_revision=0,
                     expected_signature_revisions={author.id: 0})
    return author.id


def put_parts(repo, story, scenes):
    parts = [{'id': 'p1', 'title': 'Дім', 'arcs': [{'id': 'a1'}]},
             {'id': 'p2', 'title': 'Частина друга', 'arcs': [{'id': 'b1'}]}]
    put_structure(repo, story.id, parts, {scenes[0].id: 'a1', scenes[1].id: 'a1', scenes[2].id: 'b1'},
                  repo.get_story(story.id).revision)


def flat(root, **fields):
    """A flat book ready to publish: (repo, story, scenes, every internal ID)."""
    repo = Repository(root)
    story, scenes, versions = written(repo)
    cover_id = upload_cover(repo, story)
    author_id = save_card(repo, story, cover_id, **fields)
    return repo, story, scenes, [story.id, author_id, cover_id, *[s.id for s in scenes], *versions]


def seeded(root, **fields):
    """The same book in two parts, the second «Частина друга»."""
    repo, story, scenes, ids = flat(root, **fields)
    put_parts(repo, story, scenes)
    return repo, story, scenes, ids


def files_of(package):
    return {name: {'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)}
            for name, content in [('epub', package.epub), ('pdf', package.pdf), ('cover', package.cover)]}


def test_manifest_is_exactly_the_server_schema(tmp_path):
    repo, story, _, _ = seeded(tmp_path)
    package = build_package(repo, story.id)
    assert json.loads(package.manifest) == {
        'schema': 1, 'title': 'Публічна назва', 'language': 'uk', 'annotation': 'Про один день.',
        'authors': [{'display_name': 'Ліна Вітер'}],
        'genres': [{'code': 'short_story', 'label_uk': 'Оповідання', 'label_en': 'Short stories'}],
        'age_rating': '0+', 'ai_involvement': 'assisted', 'word_count': 11,
        'parts': [{'title': 'Дім', 'sections': SECTIONS[:2]}, {'title': 'Частина друга', 'sections': SECTIONS[2:]}],
        'files': files_of(package),
    }


def test_manifest_bytes_are_compact_utf8_and_carry_no_internal_ids(tmp_path):
    repo, story, _, ids = seeded(tmp_path)
    package = build_package(repo, story.id)
    assert package.manifest.startswith('{"schema":1,"title":"Публічна назва","language":"uk",'.encode('utf-8'))
    assert b'\n' not in package.manifest
    assert [id for id in ids if id.encode('ascii') in package.manifest] == []


def test_package_fields(tmp_path):
    repo, story, _, _ = seeded(tmp_path)
    package = build_package(repo, story.id)
    assert (package.title, package.age_rating, package.cover_mime, package.cover) == ('Публічна назва', '0+', 'image/png', png())
    assert package.epub.startswith(b'PK')
    assert package.pdf.startswith(b'%PDF')
    assert package.package_sha256 == hashlib.sha256(package.manifest).hexdigest()


def test_edition_id_matches_the_epub_export(tmp_path):
    repo, story, _, _ = seeded(tmp_path)
    path = export_story(repo, story.id, 'epub')
    exported = json.loads(path.with_suffix('.manifest.json').read_text(encoding='utf-8'))
    assert build_package(repo, story.id).edition_id == exported['edition_id']


def test_flat_book_has_one_part_without_title(tmp_path):
    repo, story, _, _ = flat(tmp_path)
    assert json.loads(build_package(repo, story.id).manifest)['parts'] == [{'sections': SECTIONS}]


def test_manifest_carries_ai_edited_as_chosen(tmp_path):
    repo, story, _, _ = flat(tmp_path, ai_involvement='ai_edited')
    assert json.loads(build_package(repo, story.id).manifest)['ai_involvement'] == 'ai_edited'


def test_book_outside_a_cycle_has_no_cycle_keys(tmp_path):
    repo, story, _, _ = seeded(tmp_path)
    manifest = json.loads(build_package(repo, story.id).manifest)
    assert ('cycle_title' in manifest, 'cycle_number' in manifest) == (False, False)


def test_book_in_a_series_takes_its_cycle(tmp_path):
    repo, story, _, _ = seeded(tmp_path)
    witches = series_store.create_series(repo, 'Відьми')
    series_store.set_story_series(repo, story.id, witches.id, 2, None, repo.get_story(story.id).revision)
    manifest = json.loads(build_package(repo, story.id).manifest)
    assert (manifest['cycle_title'], manifest['cycle_number']) == ('Відьми', 2)


def test_build_without_cover_is_refused(tmp_path):
    repo = Repository(tmp_path)
    story, _, _ = written(repo)
    save_card(repo, story, None)
    with pytest.raises(ValueError, match='^Додайте обкладинку$'):
        build_package(repo, story.id)


def test_ready_book_passes_preflight(tmp_path):
    repo, story, _, _ = seeded(tmp_path)
    assert preflight(repo, story.id, Confirmations(), token_present=True) == []


@pytest.mark.unrated_stories
def test_preflight_of_an_empty_card_lists_every_message_in_order(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Робоча назва'))
    repo.create_scene(story.id, SceneCreate(title='Пролог'))
    assert preflight(repo, story.id, Confirmations(), token_present=False) == EMPTY_CARD


def test_adult_book_with_cover_confirmation_still_needs_the_erotica_confirmation(tmp_path):
    repo, story, scenes, _ = seeded(tmp_path)
    scene = repo.get_scene(scenes[1].id)
    repo.update_scene_rating(scene.id, ContentRating(sexual=2, violence=0, themes=0), scene.revision)
    assert preflight(repo, story.id, Confirmations(age_neutral_cover=True), token_present=True) == [
        'Підтвердьте, що твір не присвячено еротиці']


def test_adult_book_with_both_confirmations_passes(tmp_path):
    repo, story, scenes, _ = seeded(tmp_path)
    scene = repo.get_scene(scenes[1].id)
    repo.update_scene_rating(scene.id, ContentRating(sexual=2, violence=0, themes=0), scene.revision)
    assert preflight(repo, story.id, Confirmations(age_neutral_cover=True, not_erotica=True), token_present=True) == []


def test_sixteen_plus_book_without_confirmations_needs_only_the_cover_confirmation(tmp_path):
    repo, story, scenes, _ = seeded(tmp_path)
    scene = repo.get_scene(scenes[1].id)
    repo.update_scene_rating(scene.id, ContentRating(sexual=1, violence=0, themes=0), scene.revision)
    assert preflight(repo, story.id, Confirmations(), token_present=True) == [
        'Підтвердьте, що назва, обкладинка й анотація без вікових обмежень']


@pytest.mark.req('LIBRARY-PUBLISH')
@pytest.mark.parametrize('rating,cover,key', [
    # Hashed outside the code: sha256 of ["18+","Маяк","Про море.","<sha256 of the cover bytes>"].
    pytest.param('18+', b'cover', 'ce4b898446781c3990b6d9d34c0537b86263858f5bdee2807d878a18a91eec13', id='18'),
    pytest.param('0+', b'cover', None, id='for-everyone'),
    pytest.param(None, b'cover', None, id='unrated'),
    pytest.param('18+', None, None, id='no-cover'),
])
def test_cover_key_is_a_fixed_fingerprint(rating, cover, key):
    publication = SimpleNamespace(card=SimpleNamespace(annotation='Про море.'))
    book = SimpleNamespace(age_rating=rating, title='Маяк', cover=cover, snapshot=SimpleNamespace(publication=publication))
    assert cover_key(book) == key


def test_scene_without_prose_is_named(tmp_path):
    repo, story, _, _ = flat(tmp_path)
    repo.create_scene(story.id, SceneCreate(title='Ніч'))
    assert preflight(repo, story.id, Confirmations(), token_present=True) == ['Сцена «Ніч» ще без прози']


def test_stale_prose_is_allowed(tmp_path):
    repo, story, scenes, _ = flat(tmp_path)
    # A brief saved after the manual prose leaves that prose unchecked: it needs review, yet it is still prose.
    brief = json.dumps({'objective': 'Інше', 'beats': ['Студія'], 'constraints': [], 'proposed_changes': []}, ensure_ascii=False)
    ref = repo.save_version(story.id, scenes[1].id, 'brief', brief, [])
    repo.set_head(scenes[1].id, 'brief', ref.id, repo.get_scene(scenes[1].id).revision)
    assert capture(repo, story.id, 'epub', True).warnings == ('Сцена застаріла або потребує перегляду',)
    assert preflight(repo, story.id, Confirmations(), token_present=True) == []


def test_annotation_over_the_limit(tmp_path):
    repo, story, _, _ = seeded(tmp_path, annotation='а' * 5001)
    assert preflight(repo, story.id, Confirmations(), token_present=True) == ['Анотація довша за 5000 символів']


def test_annotation_at_the_limit_passes(tmp_path):
    repo, story, _, _ = seeded(tmp_path, annotation='а' * 5000)
    assert preflight(repo, story.id, Confirmations(), token_present=True) == []


def test_annotation_limit_counts_utf16_units_like_the_server(tmp_path):
    repo, story, _, _ = flat(tmp_path, annotation='а' * 4999 + '😀')
    assert preflight(repo, story.id, Confirmations(), token_present=True) == ['Анотація довша за 5000 символів']


def test_annotation_with_an_astral_character_at_the_limit_passes(tmp_path):
    repo, story, _, _ = flat(tmp_path, annotation='а' * 4998 + '😀')
    assert preflight(repo, story.id, Confirmations(), token_present=True) == []


def test_title_over_the_limit_in_utf16_units(tmp_path):
    repo, story, _, _ = flat(tmp_path, title='а' * 299 + '😀')
    assert preflight(repo, story.id, Confirmations(), token_present=True) == ['Назва довша за 300 символів']


def test_title_at_the_limit_passes(tmp_path):
    repo, story, _, _ = flat(tmp_path, title='а' * 298 + '😀')
    assert preflight(repo, story.id, Confirmations(), token_present=True) == []


def test_story_without_scenes(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Робоча назва', content_rating=ZERO))
    save_card(repo, story, upload_cover(repo, story))
    assert preflight(repo, story.id, Confirmations(), token_present=True) == ['Твір без сцен']


def test_language_tag_outside_the_library_format(tmp_path):
    repo, story, _, _ = seeded(tmp_path, language='en-Latn-US')
    assert preflight(repo, story.id, Confirmations(), token_present=True) == [
        'Мова картки має бути тегом на кшталт uk або en-US']
