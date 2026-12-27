"""The publication package (PUBLISH-001): one capture of the story, EPUB and PDF from the same Book, and a manifest
of exactly the server's keys. Nothing internal (story, scene or version IDs, models, plan, idea) leaves the app."""
import hashlib
import json
import re
from dataclasses import dataclass

from ..publication.book import Book, capture
from ..publication.genres import genre_catalog
from ..publication.markup import chapter_paragraphs

ANNOTATION_LIMIT = 5000
TITLE_LIMIT = 300
LANGUAGE_TAG = re.compile(r'[A-Za-z]{2,3}(-[A-Za-z0-9]{2,4})?')
ADULT = {'16+', '18+'}

RATING_MISSING = 'Задайте віковий рейтинг твору'
TITLE_MISSING = 'Задайте назву твору'
TITLE_TOO_LONG = f'Назва довша за {TITLE_LIMIT} символів'
AUTHOR_MISSING = 'Додайте хоча б один підпис автора'
ANNOTATION_MISSING = 'Додайте анотацію'
COVER_MISSING = 'Додайте обкладинку'
ANNOTATION_TOO_LONG = f'Анотація довша за {ANNOTATION_LIMIT} символів'
LANGUAGE_INVALID = 'Мова картки має бути тегом на кшталт uk або en-US'
AI_MISSING = 'Вкажіть участь ШІ та збережіть картку'
NO_SCENES = 'Твір без сцен'
COVER_CONFIRMATION = 'Підтвердьте, що назва, обкладинка й анотація без вікових обмежень'
EROTICA_CONFIRMATION = 'Підтвердьте, що твір не присвячено еротиці'
TOKEN_MISSING = 'Задайте токен публікації'


def no_prose(title):return f'Сцена «{title}» ще без прози'


@dataclass(frozen=True)
class Confirmations:
    age_neutral_cover: bool = False
    not_erotica: bool = False
    # The `cover_key` of the state the author saw while ticking the cover confirmation.
    cover_key: str | None = None


@dataclass(frozen=True)
class Package:
    edition_id: str
    manifest: bytes
    epub: bytes
    pdf: bytes
    cover: bytes
    cover_mime: str
    age_rating: str
    title: str

    @property
    def package_sha256(self):return hashlib.sha256(self.manifest).hexdigest()


def _units(text):
    """Length in UTF-16 code units, as the server's zod limits count it."""
    return len(text.encode('utf-16-le'))//2


def _capture(repo,story_id):return capture(repo,story_id,'epub',allow_incomplete=True)


def _messages(book: Book,confirmations,token_present):
    publication=book.snapshot.publication;card=publication.card
    messages=[]
    if book.age_rating is None:messages.append(RATING_MISSING)
    if not book.title:messages.append(TITLE_MISSING)
    if _units(book.title)>TITLE_LIMIT:messages.append(TITLE_TOO_LONG)
    if not publication.authors:messages.append(AUTHOR_MISSING)
    if not card.annotation:messages.append(ANNOTATION_MISSING)
    if book.cover is None:messages.append(COVER_MISSING)
    if _units(card.annotation)>ANNOTATION_LIMIT:messages.append(ANNOTATION_TOO_LONG)
    if not LANGUAGE_TAG.fullmatch(card.language):messages.append(LANGUAGE_INVALID)
    if card.ai_involvement is None:messages.append(AI_MISSING)
    # Stale or unchecked prose is publishable; only a scene with no prose at all is not.
    messages.extend(no_prose(chapter.title) for chapter in book.chapters if chapter.entry['version_id'] is None)
    if not book.chapters:messages.append(NO_SCENES)
    if book.age_rating in ADULT and not confirmations.age_neutral_cover:messages.append(COVER_CONFIRMATION)
    if book.age_rating=='18+' and not confirmations.not_erotica:messages.append(EROTICA_CONFIRMATION)
    if not token_present:messages.append(TOKEN_MISSING)
    return messages


def snapshot(repo,story_id) -> Book:
    """The one capture that is judged and sent: `issues` and `package_from` take the same Book."""
    return _capture(repo,story_id)


def issues(book: Book,confirmations,*,token_present: bool) -> list[str]:
    """Every reason this snapshot cannot be sent yet, in a fixed order; [] means it is ready."""
    return _messages(book,confirmations,token_present)


def cover_key(book: Book) -> str | None:
    """What the cover confirmation is about: the rating, title, annotation and cover of this snapshot; None when the
    book asks no such confirmation or has no cover."""
    if book.age_rating not in ADULT or book.cover is None:return None
    parts=[book.age_rating,book.title,book.snapshot.publication.card.annotation,hashlib.sha256(book.cover).hexdigest()]
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()


def preflight(repo,story_id,confirmations,*,token_present: bool) -> list[str]:
    return issues(snapshot(repo,story_id),confirmations,token_present=token_present)


def _runs(paragraph):
    runs=[]
    for run in paragraph:
        item={'text':run.text}
        if run.bold:item['bold']=True
        if run.italic:item['italic']=True
        runs.append(item)
    return runs


def _section(chapter):
    return {'title':chapter.title,'paragraphs':[_runs(p) for p in chapter_paragraphs(chapter) if p]}


def _parts(book):
    """Parts follow the chapters as part_starts does: a new part where the part index changes; a flat book is one
    part without a title."""
    parts=[];previous=None
    for chapter in book.chapters:
        if chapter.part_index is not None and chapter.part_index!=previous:
            parts.append({'title':book.parts[chapter.part_index],'sections':[]})
        elif not parts:parts.append({'sections':[]})
        parts[-1]['sections'].append(_section(chapter))
        previous=chapter.part_index
    return parts or [{'sections':[]}]


def _file(content):return {'sha256':hashlib.sha256(content).hexdigest(),'size':len(content)}


def build_package(repo,story_id) -> Package:
    return package_from(snapshot(repo,story_id))


def package_from(book: Book) -> Package:
    publication=book.snapshot.publication;card=publication.card
    if book.age_rating is None:raise ValueError(RATING_MISSING)
    if book.cover is None:raise ValueError(COVER_MISSING)
    from ..publication import epub,pdf
    epub_bytes=epub.render(book);pdf_bytes=pdf.render(book)
    labels_uk=dict(genre_catalog('uk'));labels_en=dict(genre_catalog('en'))
    manifest={'schema':1,'title':book.title,'language':card.language,'annotation':card.annotation,
        'authors':[{'display_name':author.display_name} for author in publication.authors],
        'genres':[{'code':code,'label_uk':labels_uk[code],'label_en':labels_en[code]} for code in card.genres],
        'age_rating':book.age_rating}
    if card.ai_involvement is not None:manifest['ai_involvement']=card.ai_involvement
    if card.cycle_title:
        manifest['cycle_title']=card.cycle_title
        if card.cycle_number is not None:manifest['cycle_number']=card.cycle_number
    manifest['word_count']=sum(chapter.entry['word_count'] for chapter in book.chapters)
    manifest['parts']=_parts(book)
    manifest['files']={'epub':_file(epub_bytes),'pdf':_file(pdf_bytes),'cover':_file(book.cover)}
    return Package(book.edition_id,json.dumps(manifest,ensure_ascii=False,separators=(',',':')).encode('utf-8'),
        epub_bytes,pdf_bytes,book.cover,publication.cover.mime_type,book.age_rating,book.title)
