from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from .dependency_models import DependencySnapshot


def new_id() -> str:
    return uuid4().hex


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DomainModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class RevisionConflict(ValueError):
    pass


class StorageCorruption(ValueError):
    pass


class ContentRating(DomainModel):
    sexual: Literal[0,1,2]
    violence: Literal[0,1,2]
    themes: Literal[0,1,2]


class MemoryEntityMark(DomainModel):
    """MEMORY-ENTITIES overlay of one memory record: participants and locations set by the model or the author."""
    participant_ids: list[str] = Field(default_factory=list, max_length=200)
    location_ids: list[str] = Field(default_factory=list, max_length=200)
    source: Literal['model','author']

    @model_validator(mode='after')
    def _check_ids(self):
        for ids in (self.participant_ids, self.location_ids):
            if len(ids)!=len(set(ids)) or any(not i.strip() for i in ids):
                raise ValueError('Некоректна розмітка сутностей')
        return self


class LocationDetailMark(DomainModel):
    """LOCATION-DETAILS: the author's mark of one memory record as a place detail (by claim_id)."""
    mode: Literal['auto','shown','hidden'] = 'auto'
    hidden_at: list[str] = Field(default_factory=list, max_length=500)

    @model_validator(mode='after')
    def _check_ids(self):
        if len(self.hidden_at)!=len(set(self.hidden_at)) or any(not i.strip() or len(i)>64 for i in self.hidden_at):
            raise ValueError('Некоректна позначка деталі місця')
        return self


class StoryCreate(DomainModel):
    title: str = Field(min_length=1,max_length=300)
    target_words: int = Field(default=7000,ge=5000)
    # STORY-LANGUAGE: prose and model instructions; fixed once the story has model output.
    language: Literal['uk','en'] = 'uk'
    # MCP-BRIDGE-S17: optional rating at creation, checked against the edition limit before the insert.
    content_rating: ContentRating | None = None
    # WRITING-MODE: who writes texts — the chat over the MCP bridge or Obscura's own models; stored stories read as 'chat'.
    # None (ONBOARDING-ROUTE): the default route's mode, else 'chat' (`onboarding.route.creation_mode`).
    writing_mode: Literal['chat','obscura','author'] | None = None


class Arc(DomainModel):
    id: str
    title: str = ''
    # BOOK-LINEAGE-S04: ID of the arc protagonist's card; None means the inferred protagonist of the book.
    protagonist_id: str | None = None


class Part(DomainModel):
    id: str
    title: str = ''
    arcs: list[Arc] = Field(default_factory=list)


class BookStructure(DomainModel):
    # BOOK-STRUCTURE: limits are checked by book.structure.validate_shape, so a stored payload always reads back.
    parts: list[Part] = Field(default_factory=list)


class SeriesStart(DomainModel):
    """SERIES: the `Початок` line of a book in its series — a time mark without an hour and the anchor book number."""
    offset: str = Field(min_length=1, max_length=200)
    anchor: int = Field(ge=1, le=1000000)


class MemoryFactRemoved(DomainModel):
    """MEMORY-FACTS: a record of the stable-facts layer the author removed; found again by claim_id; the quote is what the author saw."""
    scene_id: str = Field(min_length=1)
    claim_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)


class Story(StoryCreate):
    # A stored story always has a mode: only a creation request may leave it to the default route, and every
    # Story built from a StoryCreate without one (create_story, publish_manuscript) is written in the chat.
    writing_mode: Literal['chat','obscura','author'] = 'chat'

    @field_validator('writing_mode', mode='before')
    @classmethod
    def chat_without_mode(cls, value):
        return 'chat' if value is None else value
    trashed_at: str | None = None
    initial_content_rating: ContentRating | None = None
    id: str
    revision: int = 0
    config_revision: int = 0
    style_version_id: str | None = None
    canon_version_id: str | None = None
    characters_version_id: str | None = None
    # Author marks for memory selection (#60, MEMORY-SELECT-S08); act only when selection runs.
    memory_kind_overrides: dict[str,Literal['core','atmosphere']] = Field(default_factory=dict,max_length=10000)
    # MEMORY-ENTITIES: overlay of participants and locations by claim_id; empty is not serialised (old payloads unchanged).
    memory_entities: dict[str,MemoryEntityMark] = Field(default_factory=dict,max_length=20000,exclude_if=lambda value: not value)
    # LOCATION-DETAILS (removed): kept only so books saved by an older version still parse; nothing reads or writes it any more. Empty is not serialised.
    location_detail_marks: dict[str,LocationDetailMark] = Field(default_factory=dict,max_length=10000,exclude_if=lambda value: not value)
    # BOOK-STRUCTURE: parts and arcs, and the arc of each scene; None is one implicit part and arc.
    book_structure: BookStructure | None = None
    # A string is one arc; a list of two or more arcs of one part is a meeting scene (read via book.structure.scene_arc_list).
    scene_arcs: dict[str,str|list[str]] = Field(default_factory=dict,max_length=100000)
    # MEMORY-SUMMARY: block key -> current timeline_summary version; CAS on the story revision.
    timeline_summary_heads: dict[str,str] = Field(default_factory=dict,max_length=1000)
    # MEMORY-MERGE: merge key -> current memory_merge version; CAS on the story revision.
    memory_merge_heads: dict[str,str] = Field(default_factory=dict,max_length=10000)
    # MEMORY-FACTS: scene id -> current memory_facts version, and the records the author removed; empty is not serialised.
    memory_facts_heads: dict[str,str] = Field(default_factory=dict,max_length=100000,exclude_if=lambda value: not value)
    memory_facts_removed: list[MemoryFactRemoved] = Field(default_factory=list,max_length=10000,exclude_if=lambda value: not value)
    # FACT-CHECK: findings with this confidence or higher are shown without the judge; the default is not serialised.
    fact_threshold: int = Field(default=80,ge=1,le=99,exclude_if=lambda value: value==80)
    # SERIES: the series of the book, its release number, its `Початок` and the current start snapshot (series_start).
    series_id: str | None = None
    series_number: int | None = Field(default=None,ge=1,le=1000000)
    series_start: SeriesStart | None = None
    series_start_version_id: str | None = None
    # SERIES-S15: story IDs of the books this book starts from, chosen by the author; None is the automatic rule (not
    # serialised, so older payloads are unchanged), an empty list is an independent book.
    series_sources: list[str] | None = Field(default=None,max_length=1000,exclude_if=lambda value: value is None)
    # SERIES-BIBLE: the world bible of its series — no number, no start, no snapshot; a source of every book's snapshot.
    series_bible: bool = False
    # MEMORY-LOCATIONS: phrases the author glued into one place name; the «Локація:» parse never cuts them. Not written
    # while empty, so a story without them keeps its payload byte for byte.
    location_glues: list[Annotated[str,StringConstraints(min_length=3,max_length=200)]] = Field(
        default_factory=list,max_length=500,exclude_if=lambda value: not value)
    created_at: str = Field(default_factory=now)


class SceneNarrator(DomainModel):
    """SCENE-NARRATOR (#214): who tells this scene; first person and limited third person need a hero, omniscient has none."""
    person: Literal['first','third_limited','third_omniscient']
    character_id: str | None = Field(default=None,min_length=1,max_length=200)

    @model_validator(mode='after')
    def hero_matches_person(self):
        if (self.person=='third_omniscient')!=(self.character_id is None):
            raise ValueError('Перша особа й третя особа через героя потребують героя; всезнаючий оповідач — без героя')
        return self


class SceneCreate(DomainModel):
    author_scene_number: int | None = Field(default=None,ge=0)
    title: str = Field(min_length=1,max_length=300)
    beats: str = ""
    position: int | None = Field(default=None,ge=0)
    target_words: int = Field(default=1000,ge=1)
    character_ids: list[str] = Field(default_factory=list)
    # STORY-LANGUAGE: prose language of this scene only; None follows the story language.
    prose_language: Literal['uk','en'] | None = None
    # STORY-TIME: a scene that remembers the past; the «(спогад)» mark in «Початок:» makes one too (is_flashback).
    flashback: bool = False
    # SCENE-NARRATOR: None follows point_of_view of the story style; a «Оповідач:» line of the plan wins over it.
    narrator: SceneNarrator | None = None


class Scene(SceneCreate):
    memory_forwarding: dict[str,bool] = Field(default_factory=dict,max_length=10000)
    trashed_at: str | None = None
    trashed_position: int | None = None
    id: str
    story_id: str
    position: int
    revision: int = 0
    heads: dict[str,str] = Field(default_factory=dict)
    head_revisions: dict[str,int] = Field(default_factory=dict)
    needs_review: bool = False
    content_rating: ContentRating | None = None
    # MEMORY-LOCATIONS: the scene's location cards, in order. `plan`: the «Локація:» line of the plan, set by
    # apply_description; `model`: places accepted from a CHARACTER-EXTRACT proposal, kept while the plan names no place.
    location_ids: list[str] = Field(default_factory=list)
    # The default stays out of the payload: an older build forbids unknown fields and still reads every scene without
    # model places.
    location_source: Literal['plan','model'] = Field(default='plan', exclude_if=lambda value: value=='plan')
    # LOCATION-ENTRIES: the key (prose head + places) the `place_setting` stage was last applied for; its write moves no
    # revision and stales nothing. None stays out of the payload for the same reason as location_source.
    place_setting_key: str | None = Field(default=None, exclude_if=lambda value: value is None)
    # SCENE-OUTLINE: the scene is written from an outline (storage.outline.outline_mode_after); the default stays out of
    # the payload for the same reason as location_source.
    outline_mode: bool = Field(default=False, exclude_if=lambda value: value is False)
    # STYLIST-MODE: «Стиль і помилки» / «Тільки помилки» (storage.stylist_mode); the default stays out of the payload too.
    stylist_mode: Literal['style','errors'] = Field(default='style', exclude_if=lambda value: value=='style')


VersionKind = Literal["source_plan","source_characters","character_cards","scene_plan","canon","style","prompt","brief","draft","edited","manual","memory","evaluation","timeline_summary","memory_merge","series_start","memory_facts","source_locations"]


class PromptContract(DomainModel):
    stage: Literal['prepare', 'brief', 'draft', 'edit', 'memory', 'audit_brief', 'audit_prose', 'audit_memory', 'literary']
    mode: Literal['blueprint', 'brief', 'prose', 'patches', 'diff', 'snapshot', 'evidence_delta', 'json']
    schema_version: Literal[1, 2, 3, 4, 5]


class MemoryConfirmation(DomainModel):
    confirmed_at: str
    by: Literal['author'] = 'author'


class BriefLink(DomainModel):
    """Author's word that the prose rests on this brief, with who was introduced in the scene (#44)."""
    brief_version_id: str = Field(min_length=1)
    introduced: list[str] = Field(default_factory=list,max_length=1000)
    confirmed_at: str
    by: Literal['author'] = 'author'


class AuthorLineage(DomainModel):
    """Same-scene version a manual save was made from; metadata only, never a dependency (#44)."""
    parent_version_id: str = Field(min_length=1)


class ExternalOrigin(DomainModel):
    """MCP-BRIDGE: the external client (Claude, Codex…) that says it wrote this version. The client's claim, not verified;
    metadata only: not in sha256, dependencies, budget or the run trace."""
    client: str = Field(min_length=1,max_length=64,pattern=r'^[A-Za-z0-9 ._-]+$')
    model: str | None = Field(default=None,max_length=128)


class EditorImportOrigin(DomainModel):
    """IMPORT-DOCX: the draft came from an editor's DOCX (spec §5.1). Metadata only: not in sha256, dependencies or the
    link state of the version."""
    import_id: str = Field(pattern=r'^[0-9a-f]{32}$')
    export_id: str | None = Field(default=None,pattern=r'^[0-9a-f]{32}$')


class ManuscriptImportOrigin(DomainModel):
    """MANUSCRIPT-IMPORT: the prose came from the author's own manuscript file (spec §4.3). Metadata only: not in sha256,
    dependencies or the link state; the raw file is not kept, its name and sha256 record where the text came from."""
    file_name: str = Field(min_length=1,max_length=255)
    file_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    imported_at: datetime


class GhostRewriteStats(DomainModel):
    """Ghost Mode rewrite of an AI draft (#55). Metadata only: not in sha256, dependencies or request hashes.

    blocks/overlap are computed by the server; peeks, peek_ms and pastes_blocked are the browser's word."""
    source_draft_id: str = Field(min_length=1)
    blocks: int = Field(ge=0)
    blocks_written: int = Field(ge=0)
    blocks_skipped: int = Field(ge=0)
    peeks: int = Field(ge=0)
    peek_ms: int = Field(ge=0)
    pastes_blocked: int = Field(ge=0)
    overlap_4gram: float | None = Field(default=None,ge=0,le=1)
    min_block_chars: int = Field(ge=0)  # 0: an outline source, one block per paragraph (SCENE-OUTLINE-S03)


class VersionRef(DomainModel):
    id: str
    story_id: str
    scene_id: str | None
    kind: VersionKind
    format: Literal["text","json"] = "text"
    content_format: Literal['plain','markdown'] = 'plain'
    sha256: str
    relative_path: str
    source_run_id: str | None = None
    complete: bool = True
    stale: bool = False
    manual_projection_policy: list[str] | None = Field(default=None,max_length=10000)
    dependency_snapshot: DependencySnapshot | None = None
    prompt_contract: PromptContract | None = None
    input_refs: list[str] = Field(default_factory=list)
    memory_confirmation: MemoryConfirmation | None = None
    brief_link: BriefLink | None = None
    author_lineage: AuthorLineage | None = None
    ghost_rewrite: GhostRewriteStats | None = None
    external_origin: ExternalOrigin | None = None
    editor_import: EditorImportOrigin | None = None
    manuscript_import: ManuscriptImportOrigin | None = None
    # MEMORY-CARRY: the memory version this one carries onto a new previous journal (same own events and digest).
    memory_carry_of: str | None = None
    # SCENE-OUTLINE: a draft that is a step outline, not prose; kept out of the payload when absent (an older build
    # forbids unknown fields).
    draft_form: Literal['outline'] | None = Field(default=None, exclude_if=lambda value: value is None)
    # LITERARY-EDITOR: a draft made from this prose version, byte for byte, to hold the editor's notes.
    literary_copy_of: str | None = Field(default=None, exclude_if=lambda value: value is None)
    # CONSISTENCY-FIX: a brief the Plotter fixed by this verdict of the auditor; it is never valid by construction.
    brief_fix: str | None = Field(default=None, exclude_if=lambda value: value is None)
    # EDIT-SENTENCE-GROUPS-S07: a rewrite draft of the model with the author's own sentences in it: the code point spans
    # of the words the author added.
    author_words: list[tuple[int, int]] | None = Field(default=None, exclude_if=lambda value: value is None)
    created_at: str = Field(default_factory=now)

    @model_validator(mode='after')
    def author_text_format(self):
        if self.content_format=='markdown' and (self.kind not in {'draft','edited','manual'} or self.format!='text'):
            raise ValueError('Markdown дозволено лише для текстових версій чернетки та прози')
        if self.draft_form is not None and self.kind!='draft':
            raise ValueError('Конспектом може бути лише чернетка')
        if self.literary_copy_of is not None and self.kind!='draft':
            raise ValueError('Копією прози для зауваг може бути лише чернетка')
        if self.brief_fix is not None and self.kind!='brief':
            raise ValueError('Виправленим завданням може бути лише завдання')
        if self.author_words is not None:
            if self.kind!='draft':
                raise ValueError('Слова автора позначає лише чернетка')
            edges=[-1]+[edge for span in self.author_words for edge in span]
            if not self.author_words or any(right<=left for left,right in self.author_words) or edges!=sorted(edges) or edges[1]<0:
                raise ValueError('Неприпустимі проміжки слів автора')
        return self


class StageAttempt(DomainModel):
    id: str
    run_id: str | None = None
    story_id: str
    scene_id: str | None
    stage: str
    state: str = 'running'
    context: dict
    partial_path: str
    result_version_id: str | None = None
    usage: dict = Field(default_factory=dict)
    finish_reason: str | None = None
    error: str | None = None
    created_at: str = Field(default_factory=now)
