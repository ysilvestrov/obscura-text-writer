from contextlib import contextmanager
import hashlib
import json
from pathlib import Path

from ..domain import MemoryConfirmation, RevisionConflict, now, Scene, SceneCreate, Story, StoryCreate, VersionRef, StageAttempt, new_id
from ..paths import resolved
from .database import Database
from .files import FileStore


from .snapshots import HEAD_LINK


def insert_attempt(db,attempt: StageAttempt) -> None:
    """Insert or update a stage attempt on the caller's connection (and so inside its transaction)."""
    db.execute('INSERT INTO stage_attempts VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,payload=excluded.payload',
        (attempt.id,attempt.run_id,attempt.story_id,attempt.scene_id,attempt.state,attempt.model_dump_json()))


JSON_KINDS=frozenset({"character_cards","style","memory","evaluation","brief","timeline_summary","memory_merge","series_start","memory_facts"})


class Repository:
    def get_comment_state(self,scene_id):
        from .comment_store import get_comment_state
        return get_comment_state(self,scene_id)

    def get_comment_set(self,scene_id,id=None):
        from .comment_store import get_comment_set
        return get_comment_set(self,scene_id,id)

    def save_draft_with_comments(self,scene_id,text,content_format,expected_revision,expected_comments_revision,payload,*,expected_source_version_id,editor_import=None,attempt_factory=None,literary=None,author_save=False,closed=None):
        from .comment_store import save_draft_with_comments
        return save_draft_with_comments(self,scene_id,text,content_format,expected_revision,expected_comments_revision,payload,expected_source_version_id=expected_source_version_id,
                                        editor_import=editor_import,attempt_factory=attempt_factory,literary=literary,author_save=author_save,closed=closed)

    def rename_story(self,story_id,title,expected_revision):
        from .authoring import rename_story
        return rename_story(self,story_id,title,expected_revision)

    def unchanged_scene_text(self,scene_id,head,text,expected_revision,content_format=None):
        from .authoring import unchanged_scene_text
        return unchanged_scene_text(self,scene_id,head,text,expected_revision,content_format)

    def publication(self, action, **data):
        from .publication_store import operation
        return operation(self, action, **data)

    def publication_snapshot(self, story_id):
        from .publication_store import publication_snapshot
        return publication_snapshot(self, story_id)

    def role_profiles(self,action,**data):
        from .role_profile_store import operation
        return operation(self,action,**data)

    def onboarding(self,action,**data):
        from .onboarding_store import operation
        return operation(self,action,**data)

    def commit_copyedit_selection(self,attempt_id,result_ref,indices,expected_revision,fingerprint,warnings,split=(),mode='manual'):
        from .copyedit_store import commit_copyedit_selection
        return commit_copyedit_selection(self,attempt_id,result_ref,indices,expected_revision,fingerprint,warnings,split,mode)

    def update_scene_plan(self, scene_id, text, expected_revision, **read):
        from .authoring import update_scene_plan
        return update_scene_plan(self, scene_id, text, expected_revision, **read)

    def update_scene_metadata(self, scene_id, changes, expected_revision):
        from .authoring import update_scene_metadata
        return update_scene_metadata(self, scene_id, changes, expected_revision)

    def update_story_rating(self, story_id, rating, expected_revision):
        from .authoring import update_story_rating
        return update_story_rating(self, story_id, rating, expected_revision)

    def story_language_locked(self, story_id):
        from .authoring import story_language_locked
        return story_language_locked(self, story_id)

    def update_writing_mode(self, story_id, writing_mode, expected_revision):
        from .authoring import update_writing_mode
        return update_writing_mode(self, story_id, writing_mode, expected_revision)

    def update_story_language(self, story_id, language, expected_revision):
        from .authoring import update_story_language
        return update_story_language(self, story_id, language, expected_revision)

    def update_memory_kind(self, story_id, claim_id, kind, expected_revision, scene_id=None):
        from .memory_kinds import update_memory_kind
        return update_memory_kind(self, story_id, claim_id, kind, expected_revision, scene_id)

    def update_memory_entities(self, story_id, claim_id, participant_ids, location_ids, expected_revision):
        from .memory_entities import update_memory_entities
        return update_memory_entities(self, story_id, claim_id, participant_ids, location_ids, expected_revision)

    def apply_entity_marks(self, story_id, marks, expected_revision):
        from .memory_entities import apply_entity_marks
        return apply_entity_marks(self, story_id, marks, expected_revision)

    def clear_entity_marks(self, story_id, expected_revision, source='model'):
        from .memory_entities import clear_entity_marks
        return clear_entity_marks(self, story_id, expected_revision, source)

    def update_scene_rating(self, scene_id, rating, expected_revision):
        from .authoring import update_scene_rating
        return update_scene_rating(self, scene_id, rating, expected_revision)

    def update_scene_stylist_mode(self, scene_id, mode, expected_revision):
        from .authoring import update_scene_stylist_mode
        return update_scene_stylist_mode(self, scene_id, mode, expected_revision)

    def reorder_scenes(self, story_id, scene_ids, expected_revision):
        from .authoring import reorder_scenes
        return reorder_scenes(self, story_id, scene_ids, expected_revision)

    def update_fact_threshold(self, story_id, value, expected_revision):
        from .fact_check import update_fact_threshold
        return update_fact_threshold(self, story_id, value, expected_revision)

    def set_story_trashed(self, story_id, expected_revision, restore):
        from .authoring import set_story_trashed
        return set_story_trashed(self, story_id, expected_revision, restore)

    def set_scene_trashed(self, story_id, scene_id, expected_revision, restore):
        from .authoring import set_scene_trashed
        return set_scene_trashed(self, story_id, scene_id, expected_revision, restore)

    def publish_writing_settings(self,story_id,expected_revision,target_words,style_version_id):
        from .authoring import publish_writing_settings
        return publish_writing_settings(self,story_id,expected_revision,target_words,style_version_id)

    def publish_story_material(self, story_id, field, version_id, expected_revision):
        from .authoring import publish_story_material
        return publish_story_material(self, story_id, field, version_id, expected_revision)

    def publish_blueprint(self, story_id, canon_id, character_cards_id, scenes, expected_revision):
        from .authoring import publish_blueprint
        return publish_blueprint(self, story_id, canon_id, character_cards_id, scenes, expected_revision)

    def register_source(self, story_id, metadata):
        from .authoring import register_source
        return register_source(self, story_id, metadata)

    def read_role_settings(self, story_id):
        from .settings_store import read_role_settings
        return read_role_settings(self, story_id)

    def write_role_settings(self, story_id, updates, expected_revision):
        from .settings_store import write_role_settings
        return write_role_settings(self, story_id, updates, expected_revision)

    def token_records(self, kind):
        from .token_store import records
        return records(self, kind)

    def billing(self, action, **data):
        from .billing_store import operation
        return operation(self, action, **data)

    def billing_history(self, story_id):
        from .billing_history import history
        return history(self, story_id)

    def model_policy(self, action, **data):
        from .model_policy_store import operation
        return operation(self, action, **data)

    def record_token_observation(self, item):
        from .token_store import record
        return record(self, item)

    def token_profile_action(self, identity, action):
        from .token_store import profile_action
        return profile_action(self, identity, action)

    def get_run(self, id):
        from .run_store import get_run
        return get_run(self, id)

    def list_runs(self, story_id=None):
        from .run_store import list_runs
        return list_runs(self, story_id)

    def save_run(self, run):
        from .run_store import save_run
        return save_run(self, run)

    def story_runs_in_transaction(self, db, story_id):
        from .run_store import story_runs_in_transaction
        return story_runs_in_transaction(self, db, story_id)

    def save_run_in_transaction(self, db, run):
        from .run_store import save_run_in_transaction
        return save_run_in_transaction(self, db, run)

    def insert_run_in_transaction(self, db, run):
        from .run_store import insert_run_in_transaction
        return insert_run_in_transaction(self, db, run)

    def requeue_run(self, run):
        from .run_store import requeue_run
        return requeue_run(self, run)

    def find_run_by_request_id(self, request_id):
        from .run_store import find_run_by_request_id
        return find_run_by_request_id(self, request_id)

    def enqueue_run(self, candidate, prose_approval=None):
        from .run_store import enqueue_run
        return enqueue_run(self, candidate, prose_approval)

    def append_run_event(self, run_id, type, data):
        from .run_store import append_run_event
        return append_run_event(self, run_id, type, data)

    def list_run_events(self, run_id, after_seq=0, types=None):
        from .run_store import list_run_events
        return list_run_events(self, run_id, after_seq, types)

    def recover_running_attempts(self):
        from .run_store import recover_running_attempts
        return recover_running_attempts(self)

    def close_run_after_acceptance(self, attempt_id):
        from .run_store import close_run_after_acceptance
        return close_run_after_acceptance(self, attempt_id)

    def close_accepted_runs(self):
        from .run_store import close_accepted_runs
        return close_accepted_runs(self)

    def read_evaluator_settings(self, story_id):
        from .settings_store import read_evaluator_settings
        return read_evaluator_settings(self, story_id)

    def write_evaluator_settings(self, story_id, payload):
        from .settings_store import write_evaluator_settings
        return write_evaluator_settings(self, story_id, payload)

    def read_calibration(self, id):
        from .settings_store import read_calibration
        return read_calibration(self, id)

    def register_calibration(self, id, payload):
        from .settings_store import register_calibration
        return register_calibration(self, id, payload)

    def read_refusal_block(self, story_id, identity_hash):
        from .settings_store import read_refusal_block
        return read_refusal_block(self, story_id, identity_hash)

    def record_refusal_block(self, story_id, identity_hash, payload):
        from .settings_store import record_refusal_block
        return record_refusal_block(self, story_id, identity_hash, payload)

    def publish_evaluation(self, ref_id, expected_story_revision, input_refs, snapshot=None):
        from .context_view import ContextView
        from .snapshots import compare_snapshot
        with self.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            ref = self._get(db, 'versions', ref_id, VersionRef)
            story = self._active_story(db, ref.story_id)
            if ref.kind != 'evaluation' or ref.input_refs != input_refs:
                raise ValueError('Невідповідні джерела звіту')
            view = ContextView(self, db, story.id)
            if snapshot is not None:
                from ..dependency_models import DependencySnapshot
                snapshot = DependencySnapshot.model_validate(snapshot)
                if snapshot.scope != 'evaluation' or set(snapshot.refs) != set(input_refs):
                    raise ValueError('Невідповідний знімок оцінювання')
                ref.dependency_snapshot = snapshot
                ref.stale = bool(compare_snapshot(view, snapshot))
            else:
                inputs = [view.get_version(id) for id in input_refs]
                if any(v.story_id != story.id for v in inputs):
                    raise ValueError('Джерело іншого твору')
                ref.stale = ref.stale or any(v.stale for v in inputs) or story.revision != expected_story_revision
            db.execute('UPDATE versions SET payload=? WHERE id=?', (ref.model_dump_json(), ref.id))
            return ref

    def context_view(self, story_id, *, publish=True):
        from .shared_snapshot import read_view
        with self.db.connection() as db:
            db.execute('BEGIN')
            return read_view(self, db, story_id, publish=publish)

    def preview_acceptance(self, scene_id, version_id):
        from .acceptance import preview_acceptance
        return preview_acceptance(self, scene_id, version_id)

    def accept_version(self, scene_id, version_id, expected_revision, preview_fingerprint, note=None):
        from .acceptance import accept_version
        return accept_version(self, scene_id, version_id, expected_revision, preview_fingerprint, note)

    def preview_prose_acceptance(self, story_id):
        from .acceptance import preview_prose_acceptance
        return preview_prose_acceptance(self, story_id)

    def accept_all_prose(self, story_id, fingerprint):
        from .acceptance import accept_all_prose
        return accept_all_prose(self, story_id, fingerprint)

    def list_acceptances(self, story_id, version_id=None):
        from .acceptance import list_acceptances
        return list_acceptances(self, story_id, version_id)

    def continue_after_acceptance(self, id, version_id, expected_cursor, expected_scene_revision, acceptance_id=None):
        from .run_store import continue_after_acceptance
        return continue_after_acceptance(self,id,version_id,expected_cursor,expected_scene_revision,acceptance_id)

    def __init__(self,data_dir: Path):
        self.root=resolved(data_dir)
        if (self.root / '.restore-incomplete.json').exists():
            raise ValueError('Каталог містить незавершене відновлення. Відновіть резерв у новий каталог.')
        self.db=Database(self.root/"storygen.sqlite3")
        self.files=FileStore(self.root)
        from .shared_snapshot import ImmutableStore, SnapshotStore
        self.snapshots=SnapshotStore()
        self.immutable=ImmutableStore()

    def _get(self,db,table,id,model):
        row=db.execute(f"SELECT payload FROM {table} WHERE id=?",(id,)).fetchone()
        if row is None:
            raise KeyError("Матеріал не знайдено")
        return model.model_validate_json(row[0])

    def _active_story(self,db,id: str) -> Story:
        story=self._get(db,"stories",id,Story)
        if story.trashed_at:
            raise KeyError("Твір у кошику")
        return story

    def _active_scene(self,db,id: str) -> Scene:
        scene=self._get(db,"scenes",id,Scene)
        self._active_story(db,scene.story_id)
        if scene.trashed_at:
            raise KeyError("Сцена у кошику")
        return scene

    def get_story(self,id: str,include_trashed: bool=False) -> Story:
        with self.db.connection() as db:
            return self._get(db,"stories",id,Story) if include_trashed else self._active_story(db,id)

    def scene_view(self,scene_id: str):
        """One SQL snapshot for a scene request: the story view of an active scene (KeyError as get_scene)."""
        from .shared_snapshot import read_view
        with self.db.connection() as db:
            db.execute('BEGIN')
            scene=self._active_scene(db,scene_id)
            return read_view(self,db,scene.story_id)

    def active_scene_story_id(self,scene_id: str) -> str:
        """Story id of an active scene of an active story; KeyError like get_scene, without building a view."""
        with self.db.connection() as db:
            return self._active_scene(db,scene_id).story_id

    def get_scene(self,id: str,include_trashed: bool=False,*,view=None) -> Scene:
        """Scene by id; trashed scene or story -> KeyError unless include_trashed.

        With view: reads the view's rows. A scene of another story than the view's raises KeyError, also with
        include_trashed (the view-less path returns it). Callers pass the view of the scene's own story
        (scene_view(scene_id))."""
        if view is not None:
            # The view captured an active story; its scene rows give the same result as a fresh snapshot.
            scene=view.scenes.get(id)
            if scene is None:
                raise KeyError("Матеріал не знайдено")
            if include_trashed:
                return scene.model_copy(deep=True)
            if scene.trashed_at:
                raise KeyError("Сцена у кошику")
            return view.effective_scene(id)
        with self.db.connection() as db:
            db.execute('BEGIN')
            if include_trashed:
                return self._get(db,'scenes',id,Scene)
            scene=self._active_scene(db,id)
            from .shared_snapshot import read_view
            return read_view(self,db,scene.story_id).effective_scene(id)

    def get_version(self,id: str) -> VersionRef:
        with self.db.connection() as db:
            db.execute('BEGIN')
            ref=self._get(db,'versions',id,VersionRef)
            self._active_story(db,ref.story_id)
            if ref.scene_id:self._active_scene(db,ref.scene_id)
            # VALID-LINKS: a brief, prose or memory may be a head whose mark comes from its link, never the stored flag.
            if ref.dependency_snapshot is None and ref.manual_projection_policy is None and ref.kind not in HEAD_LINK:
                author_accepted=any(json.loads(r[0]).get('version_id')==ref.id for r in db.execute('SELECT payload FROM app_settings WHERE key LIKE ?',('acceptance:'+ref.story_id+':%',)))
                if not author_accepted:return ref
            from .shared_snapshot import read_view
            return read_view(self,db,ref.story_id).get_version(id)

    def list_stories(self,include_trashed: bool=False) -> list[Story]:
        with self.db.connection() as db:
            stories=[Story.model_validate_json(r[0]) for r in db.execute("SELECT payload FROM stories ORDER BY rowid DESC")]
            return stories if include_trashed else [s for s in stories if not s.trashed_at]

    def _active_source(self,db,story_id,kind):
        row=db.execute('SELECT version_id FROM active_sources WHERE story_id=? AND kind=?',(story_id,kind)).fetchone()
        return self._get(db,'versions',row[0],VersionRef) if row else None

    def list_source_files(self,story_id):
        with self.db.connection() as db:
            self._active_story(db,story_id)
            from .import_store import source_files
            return source_files(db,story_id)

    def publish_import(self,story_id,expected_revision,publication):
        from .import_store import publish_import
        return publish_import(self,story_id,expected_revision,publication)

    def active_source(self,story_id,kind):
        with self.db.connection() as db:
            self._active_story(db,story_id)
            return self._active_source(db,story_id,kind)

    def scene_revisions(self,story_id: str) -> dict[str,int]:
        # MCP-BRIDGE (#105): one query, no context view; the workspace compares it with its loaded view on focus.
        with self.db.connection() as db:
            self._active_story(db,story_id)
            rows=db.execute("SELECT id,COALESCE(json_extract(payload,'$.revision'),0) FROM scenes WHERE story_id=? AND json_extract(payload,'$.trashed_at') IS NULL",(story_id,)).fetchall()
        return {id:revision for id,revision in rows}

    def list_scenes(self,story_id: str,include_trashed: bool=False) -> list[Scene]:
        view=self.context_view(story_id)
        return [s.model_copy(deep=True) if s.trashed_at else view.effective_scene(s.id) for s in view.scenes.values() if include_trashed or not s.trashed_at]

    def export_snapshot(self, story_id: str) -> tuple[Story, list[tuple[Scene, VersionRef | None]]]:
        view=self.context_view(story_id)
        return view.get_story(story_id), [(view.effective_scene(s.id),view.get_version(s.heads['prose']) if s.heads.get('prose') else None) for s in view.list_scenes(story_id)]

    def list_versions(self,story_id: str,scene_id: str | None = None,kind: str | None = None,*,view=None) -> list[VersionRef]:
        if view is None:
            view=self.context_view(story_id)
        elif view.story.id!=story_id:
            raise ValueError('Знімок належить іншому твору')
        if scene_id:view.get_scene(scene_id)
        active_ids={s.id for s in view.list_scenes(story_id)}
        return [view.get_version(v.id) for v in view.versions.values() if (v.scene_id is None or v.scene_id in active_ids) and (scene_id is None or v.scene_id==scene_id) and (kind is None or v.kind==kind)]

    def _save_story(self,db,story):
        db.execute("UPDATE stories SET payload=? WHERE id=?",(story.model_dump_json(),story.id))

    def _save_scene(self,db,scene):
        db.execute("UPDATE scenes SET position=?,payload=? WHERE id=?",(scene.position,scene.model_dump_json(),scene.id))

    def _save_scene_order(self,db,scenes):
        for index,scene in enumerate(scenes):
            db.execute("UPDATE scenes SET position=? WHERE id=?",(-index-1,scene.id))
        for index,scene in enumerate(scenes):
            if scene.position!=index:
                scene.position=index
                scene.revision+=1
            self._save_scene(db,scene)

    def _touch_story(self,db,story_id):
        story=self._get(db,"stories",story_id,Story)
        story.revision+=1
        self._save_story(db,story)
        return story

    def create_story(self,data: StoryCreate) -> Story:
        from .authoring import _require_edition_limit
        _require_edition_limit(data.content_rating)
        story=Story(id=new_id(),**data.model_dump(),initial_content_rating=data.content_rating)
        with self.db.connection() as db:
            db.execute("INSERT INTO stories VALUES(?,?)",(story.id,story.model_dump_json()))
        return story

    def create_scene(self,story_id: str,data: SceneCreate,*,plan_template: bool=False) -> Scene:
        with self.db.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            story=self._active_story(db,story_id)
            scenes=[Scene.model_validate_json(r[0]) for r in db.execute("SELECT payload FROM scenes WHERE story_id=? ORDER BY position,id",(story_id,))]
            active=[s for s in scenes if not s.trashed_at]
            archived=[s for s in scenes if s.trashed_at]
            position=len(active) if data.position is None else min(data.position,len(active))
            scene=Scene(id=new_id(),story_id=story_id,**{**data.model_dump(),"position":len(scenes)})
            from .scene_metadata import apply_description,templated_plan
            if position<len(active):
                from .scene_numbering import renumber_active
                # SCENE-RENUMBER: an insertion renumbers the scenes first, as a reorder does, so the new scene's number is free.
                renumber_active(self,db,active[:position]+[None]+active[position:])
            if plan_template and not data.beats.strip():
                # SCENE-PLAN-TEMPLATE: an author-added scene starts from the previous scene's plan; a given plan is kept.
                scene.beats=templated_plan(self,db,story,active,position,data)
            apply_description(self,db,scene,scene.beats)
            db.execute("INSERT INTO scenes VALUES(?,?,?,?)",(scene.id,story_id,scene.position,scene.model_dump_json()))
            active.insert(position,scene)
            self._save_scene_order(db,active+archived)
            from .book_structure import bind_new_scene
            # BOOK-STRUCTURE: the arc binding is written with the scene, under the same story revision bump.
            if story.book_structure is not None:
                self._save_story(db,bind_new_scene(self._get(db,'stories',story_id,Story),active,scene,position))
            self._touch_story(db,story_id)
        return scene

    def save_version(self,story_id: str,scene_id: str | None,kind: str,text: str,input_refs: list[str],source_run_id: str | None = None,dependency_snapshot=None,prompt_contract=None,manual_projection_policy=None,content_format='plain',author_lineage=None,ghost_rewrite=None,external_origin=None,draft_form=None,brief_fix=None) -> VersionRef:
        if content_format not in {'plain','markdown'} or content_format=='markdown' and kind not in {'draft','edited','manual'}:
            raise ValueError('Markdown дозволено лише для чернетки та прози')
        if prompt_contract is not None and kind!='prompt':
            raise ValueError('Контракт дозволено лише для промпту')
        self.get_story(story_id)
        if scene_id and self.get_scene(scene_id).story_id != story_id:
            raise ValueError("Сцена належить іншому твору")
        source_view=self.context_view(story_id) if input_refs else None
        if any(source_view.get_version(id).story_id != story_id for id in input_refs):
            raise ValueError("Джерела належать іншому твору")
        format="json" if kind in JSON_KINDS else "text"
        id=new_id()
        data=text.encode("utf-8")
        version=VersionRef(id=id,story_id=story_id,scene_id=scene_id,kind=kind,format=format,content_format=content_format,sha256=hashlib.sha256(data).hexdigest(),
            relative_path=f"stories/{story_id}/versions/{id}.{'json' if format=='json' else 'txt'}",input_refs=input_refs,source_run_id=source_run_id,dependency_snapshot=dependency_snapshot,prompt_contract=prompt_contract,manual_projection_policy=manual_projection_policy,author_lineage=author_lineage,ghost_rewrite=ghost_rewrite,external_origin=external_origin,draft_form=draft_form,brief_fix=brief_fix)
        if author_lineage is not None:
            parent=self.get_version(author_lineage.parent_version_id)
            if scene_id is None or parent.scene_id!=scene_id or parent.story_id!=story_id:
                raise ValueError('Родовід автора має вказувати на версію тієї самої сцени')
        self.files.write(version.relative_path,data)
        with self.db.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._active_story(db,story_id)
            if scene_id:self._active_scene(db,scene_id)
            self._insert_version_row(db,version)
        return version

    @contextmanager
    def write_transaction(self):
        """One `BEGIN IMMEDIATE` write transaction; the yielded handle goes to the `*_in_transaction` methods only."""
        with self.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            yield db

    def story_in_transaction(self,db,story_id: str) -> Story:
        return self._active_story(db,story_id)

    def view_in_transaction(self,db,story_id: str):
        from .context_view import ContextView
        return ContextView(self,db,story_id)

    def publish_story_material_in_transaction(self,db,story_id,field,version_id,expected_revision):
        from .authoring import publish_story_material_in_transaction
        return publish_story_material_in_transaction(self,db,story_id,field,version_id,expected_revision)

    def save_version_in_transaction(self,db,story_id: str,kind: str,text: str,input_refs: list[str]) -> VersionRef:
        """A plain (scene-less) JSON-or-text version written on the caller's open write transaction; the file goes in first."""
        story=self._active_story(db,story_id)
        if any(self._get(db,'versions',id,VersionRef).story_id!=story.id for id in input_refs):
            raise ValueError("Джерела належать іншому твору")
        id=new_id()
        data=text.encode("utf-8")
        format="json" if kind in JSON_KINDS else "text"
        version=VersionRef(id=id,story_id=story_id,scene_id=None,kind=kind,format=format,sha256=hashlib.sha256(data).hexdigest(),
            relative_path=f"stories/{story_id}/versions/{id}.{'json' if format=='json' else 'txt'}",input_refs=input_refs)
        self.files.write(version.relative_path,data)
        try:self._insert_version_row(db,version)
        except BaseException:
            self.discard_unregistered_version(version)  # the caller never gets the version to discard it
            raise
        return version

    def discard_unregistered_version(self,version) -> None:
        """Removes the file of a version whose transaction rolled back: an unlisted file fails fsck (orphan_blob)."""
        try:self.files.resolve(version.relative_path).unlink(missing_ok=True)
        except OSError:pass

    def _insert_version_row(self,db,version):
        """The catalogue row and dependency edges of a version whose file is already written, on an open transaction."""
        db.execute("INSERT INTO versions VALUES(?,?,?,?,?)",(version.id,version.story_id,version.scene_id,version.kind,version.model_dump_json()))
        db.executemany("INSERT INTO dependency_edges VALUES(?,?)",[(source,version.id) for source in set(version.input_refs)])

    def read_text(self,version_id: str) -> str:
        version=self.get_version(version_id)
        return self.files.read(version.relative_path,version.sha256).decode("utf-8")

    def set_head(self,scene_id: str,head: str,version_id: str,expected_revision: int,restored_from_version_id: str | None = None) -> Scene:
        version=self.get_version(version_id)
        allowed={"brief":{"brief"},"draft":{"draft"},"prose":{"edited","manual"},"memory":{"memory"},"plan":{"scene_plan"}}
        if head not in allowed or version.kind not in allowed[head] or version.scene_id != scene_id or not version.complete or version.stale:
            raise ValueError("Ця версія не може стати поточною")
        self.read_text(version_id)
        with self.db.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            version=self._get(db,'versions',version_id,VersionRef)
            from .context_view import ContextView
            view=ContextView(self,db,version.story_id)
            if view.get_version(version_id).stale or not version.complete:
                raise ValueError('Версія застаріла або незавершена')
            scene=self._active_scene(db,scene_id)
            if scene.revision != expected_revision:
                raise RevisionConflict("Сцену вже змінено. Ваш текст збережіть окремою версією.")
            previous=scene.heads.get(head)
            if previous==version_id:return scene
            scene.heads[head]=version_id
            scene.head_revisions[head]=scene.head_revisions.get(head,0)+1
            scene.revision+=1
            if head=='draft':
                from .outline import outline_mode_after
                scene.outline_mode=outline_mode_after(scene,version,'accept')  # SCENE-OUTLINE, same transaction
                from .stylist_mode import stylist_mode_after
                restored=self._get(db,'versions',restored_from_version_id,VersionRef) if restored_from_version_id else None
                scene.stylist_mode=stylist_mode_after(scene,version,restored)  # STYLIST-MODE-S03, same transaction
            self._save_scene(db,scene)
            if previous and previous!=version_id:
                from .invalidation import invalidate_in_transaction
                invalidate_in_transaction(self,db,[previous],exclude=[version_id])
            if head=='prose':
                scene.needs_review=False
                self._save_scene(db,scene)
            if head=='brief':
                from .brief_fix import close_other_fixes
                close_other_fixes(self,db,scene_id,version_id)  # CONSISTENCY-FIX: in the transaction that changes the head
            if head=='memory':
                from .carry_queue import enqueue_carry
                enqueue_carry(db,scene,version_id)  # MEMORY-CARRY: in the transaction that changes the head
            self._touch_story(db,scene.story_id)
        return scene

    def commit_memory_carry(self,scene_id: str,text: str,*,carried_from: str,expected_revision: int,expected_previous_id: str,
                            input_refs: list[str],dependency_snapshot,source_run_id: str | None,memory_confirmation) -> VersionRef:
        """MEMORY-CARRY: one carry step — the carried memory version and the head in one transaction, CAS on the scene
        revision, the memory head it carries and the previous memory it was carried onto. Freshness is not re-checked
        (the version keeps its scene's snapshot, so validity is unchanged), dependents are not invalidated (the digest is
        the same) and no further carry is queued."""
        scene=self.get_scene(scene_id)
        data=text.encode('utf-8')
        id=new_id()
        version=VersionRef(id=id,story_id=scene.story_id,scene_id=scene_id,kind='memory',format='json',sha256=hashlib.sha256(data).hexdigest(),
            relative_path=f'stories/{scene.story_id}/versions/{id}.json',input_refs=input_refs,source_run_id=source_run_id,
            dependency_snapshot=dependency_snapshot,memory_confirmation=memory_confirmation,memory_carry_of=carried_from)
        self.files.write(version.relative_path,data)
        conflict='Сцену змінено під час переносу пам’яті'
        with self.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            scene=self._active_scene(db,scene_id)
            if scene.revision!=expected_revision or scene.heads.get('memory')!=carried_from:
                raise RevisionConflict(conflict)
            from .context_view import ContextView
            from ..memory.previous import previous_memory
            view=ContextView(self,db,scene.story_id)
            if previous_memory(view,view.peek_scene(scene_id),peek=True,require=False).memory_id!=expected_previous_id:
                raise RevisionConflict(conflict)
            self._insert_version_row(db,version)
            scene.heads['memory']=version.id
            scene.head_revisions['memory']=scene.head_revisions.get('memory',0)+1
            scene.revision+=1
            self._save_scene(db,scene)
            self._touch_story(db,scene.story_id)
        return version

    def confirm_memory(self,scene_id: str,version_id: str,expected_revision: int) -> VersionRef:
        """Author confirmation of the scene's current memory head: metadata only, no file/sha/revision change."""
        conflict='Пам’ять сцени вже змінилась. Оновіть панель; підтвердження не збережено.'
        with self.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            scene=self._active_scene(db,scene_id)
            if scene.revision!=expected_revision or scene.heads.get('memory')!=version_id:
                raise RevisionConflict(conflict)
            ref=self._get(db,'versions',version_id,VersionRef)
            if ref.kind!='memory' or ref.scene_id!=scene_id:
                raise RevisionConflict(conflict)
            ref.memory_confirmation=MemoryConfirmation(confirmed_at=now())
            db.execute('UPDATE versions SET payload=? WHERE id=?',(ref.model_dump_json(),version_id))
            return ref

    BRIEF_LINK_CONFLICT='Сцена вже змінилась. Оновіть панель; підтвердження не збережено.'

    def confirm_brief_link(self,scene_id: str,prose_version_id: str,brief_version_id: str,introduced: list[str],expected_revision: int,*,allowed: set[str]) -> VersionRef:
        """Author's word that the prose head rests on the brief head (#44): metadata only, no file/sha/revision/head change.

        `allowed` — the scene cast without the protagonist, computed by the caller from the same scene revision."""
        from ..domain import BriefLink
        if len(set(introduced))!=len(introduced) or any(cid not in allowed for cid in introduced):
            raise ValueError('Знайомства мають бути учасниками сцени, крім головного героя, без повторів.')
        with self.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            scene=self._active_scene(db,scene_id)
            if scene.revision!=expected_revision or scene.heads.get('prose')!=prose_version_id or scene.heads.get('brief')!=brief_version_id:
                raise RevisionConflict(self.BRIEF_LINK_CONFLICT)
            ref=self._get(db,'versions',prose_version_id,VersionRef)
            brief=self._get(db,'versions',brief_version_id,VersionRef)
            if ref.scene_id!=scene_id or ref.kind not in {'edited','manual','draft'} or brief.scene_id!=scene_id or brief.kind!='brief':
                raise RevisionConflict(self.BRIEF_LINK_CONFLICT)
            ref.brief_link=BriefLink(brief_version_id=brief_version_id,introduced=list(introduced),confirmed_at=now())
            db.execute('UPDATE versions SET payload=? WHERE id=?',(ref.model_dump_json(),prose_version_id))
            return ref

    def save_attempt(self,attempt: StageAttempt) -> StageAttempt:
        with self.db.connection() as db:
            insert_attempt(db,attempt)
        return attempt

    def get_attempt(self,id: str) -> StageAttempt:
        with self.db.connection() as db:
            return self._get(db,'stage_attempts',id,StageAttempt)

    ATTEMPT_CONTEXT_KEYS=frozenset({'copyedit_proposal','rewrite_proposal','copyedit_decisions','rewrite_decisions','classification_proposal_id','classification_refusal','editor_import'})

    def list_attempts(self,story_id: str,run_id: str | None = None,*,scene_id: str | None = None,context_key: str | None = None) -> list[StageAttempt]:
        if context_key is not None and context_key not in self.ATTEMPT_CONTEXT_KEYS:
            raise ValueError('Невідомий ключ контексту спроби')
        sql='SELECT payload FROM stage_attempts WHERE story_id=?'
        params: list = [story_id]
        if run_id is not None:
            sql+=' AND run_id=?';params.append(run_id)
        if scene_id is not None:
            sql+=' AND scene_id=?';params.append(scene_id)
        if context_key is not None:
            sql+=" AND json_extract(payload,'$.context.'||?) IS NOT NULL";params.append(context_key)
        with self.db.connection() as db:
            return [StageAttempt.model_validate_json(row[0]) for row in db.execute(sql+' ORDER BY rowid',params)]

    def commit_stage_result(self,attempt_id: str,result_ref: VersionRef,expected_revision: int | None) -> StageAttempt:
        self.read_text(result_ref.id)
        with self.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            attempt=self._get(db,'stage_attempts',attempt_id,StageAttempt)
            if attempt.state!='running' or result_ref.story_id!=attempt.story_id or result_ref.scene_id!=attempt.scene_id:
                raise ValueError('Спроба або результат не відповідають етапу')
            story=self._active_story(db,attempt.story_id)
            from .context_view import ContextView
            from .snapshots import compare_snapshot
            from ..dependency_models import DependencySnapshot, TargetCAS
            snapshot_raw=attempt.context.get('dependency_snapshot')
            snapshot=DependencySnapshot.model_validate(snapshot_raw) if snapshot_raw is not None else None
            view=ContextView(self,db,story.id)
            if snapshot is not None:
                if set(snapshot.refs)!=set(result_ref.input_refs):
                    raise ValueError('Знімок не відповідає входам результату')
                result_ref.dependency_snapshot=snapshot
                changed=bool(compare_snapshot(view,snapshot))
                db.execute('UPDATE versions SET payload=? WHERE id=?',(result_ref.model_dump_json(),result_ref.id))
            else:
                changed=story.revision!=attempt.context['story_revision']
                for source_id in result_ref.input_refs:
                    source=self._get(db,'versions',source_id,VersionRef)
                    accepted_stale=source_id in attempt.context.get('accepted_stale_prose_ids',[]) and source.kind in {'edited','manual'}
                    changed=changed or (source.stale and not accepted_stale)
            attempt.result_version_id=result_ref.id
            if attempt.scene_id:
                scene=self._active_scene(db,attempt.scene_id)
                if snapshot is not None:
                    target=TargetCAS.model_validate(attempt.context.get('target_cas'))
                    head={'brief':'brief','draft':'draft','edit':'prose','memory':'memory'}[attempt.stage]
                    if target.scene_id!=scene.id or target.head!=head:
                        raise ValueError('Невідповідна ціль публікації')
                    changed=changed or scene.heads.get(head)!=target.version_id or scene.head_revisions.get(head,0)!=target.head_revision
                else:
                    changed=changed or scene.revision!=expected_revision
                if not changed:
                    head={'brief':'brief','draft':'draft','edit':'prose','memory':'memory'}[attempt.stage]
                    previous=scene.heads.get(head)
                    scene.heads[head]=result_ref.id
                    scene.head_revisions[head]=scene.head_revisions.get(head,0)+1
                    scene.revision+=1
                    if head=='draft':
                        from .outline import outline_mode_after
                        scene.outline_mode=outline_mode_after(scene,result_ref,'stage')  # SCENE-OUTLINE, same transaction
                        from .stylist_mode import stylist_mode_after
                        scene.stylist_mode=stylist_mode_after(scene,result_ref)  # STYLIST-MODE-S03
                    self._save_scene(db,scene)
                    if previous and previous!=result_ref.id:
                        from .invalidation import invalidate_in_transaction
                        invalidate_in_transaction(self,db,[previous],exclude=[result_ref.id])
                    if attempt.stage=='memory':
                        from .carry_queue import enqueue_carry
                        enqueue_carry(db,scene,result_ref.id)  # MEMORY-CARRY: in the transaction that changes the head
                    if attempt.stage=='edit':
                        scene.needs_review=False
                        self._save_scene(db,scene)
                        if attempt.context.get('copyedit_proposal'):
                            from ..copyediting import record_decision
                            record_decision(attempt,scene,list(range(len(attempt.context['copyedit_proposal']['proposal']['edits']))),result_ref.id,'auto',attempt.context.get('language_warnings',[]))
                    self._touch_story(db,scene.story_id)
            attempt.state='alternative' if changed else 'completed'
            db.execute('UPDATE stage_attempts SET state=?,payload=? WHERE id=?',(attempt.state,attempt.model_dump_json(),attempt.id))
        return attempt

    def invalidate_dependents(self, changed_version_ids: list[str]) -> list[str]:
        from .invalidation import invalidate_in_transaction
        with self.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            return invalidate_in_transaction(self, db, changed_version_ids)
