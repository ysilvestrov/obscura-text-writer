from ..domain import Scene, VersionRef


def invalidate_dependents(repo,changed_version_ids: list[str]) -> list[str]:
    return repo.invalidate_dependents(changed_version_ids)


def select_prose(repo,scene_id: str,version_id: str,expected_revision: int) -> Scene:
    return repo.set_head(scene_id,'prose',version_id,expected_revision)


def save_manual_prose(repo,scene_id: str,text: str,expected_revision: int,content_format=None) -> VersionRef:
    if not text.strip():
        raise ValueError('Проза не може бути порожньою')
    unchanged=repo.unchanged_scene_text(scene_id,'prose',text,expected_revision,content_format)
    if unchanged:return unchanged[1]
    scene=repo.get_scene(scene_id)
    content_format=_author_format(repo,scene,'prose',content_format)
    from ..memory.forwarding import projection_policy
    policy=projection_policy(repo.context_view(scene.story_id),scene.id)
    snapshot=_manual_snapshot(repo,scene,'prose')
    ref=repo.save_version(scene.story_id,scene.id,'manual',text,list(snapshot.refs),dependency_snapshot=snapshot,manual_projection_policy=policy,content_format=content_format,author_lineage=_lineage(scene,'prose'))
    repo.set_head(scene.id,'prose',ref.id,expected_revision)
    return ref


def writing_fingerprint(repo,scene) -> str:
    """MCP-BRIDGE: the context fingerprint of `GET /api/scenes/{id}/writing-context` (application.writing_context)."""
    from ..application.writing_context import context_fingerprint
    return context_fingerprint(repo,scene.id)


CONTEXT_CHANGED='Контекст сцени змінився — прочитайте його знову'


_NOT_READ=object()
STALE_DRAFT='Чернетку змінено після того, як її прочитали — прочитайте її знову (get_scene_text)'


def save_manual_draft(repo,scene_id: str,text: str,expected_revision: int,content_format=None,*,author_lineage=None,ghost_rewrite=None,external_origin=None,expected_context_fingerprint=None,expected_draft_version_id=_NOT_READ,draft_form=_NOT_READ,restored_from_version_id=None) -> VersionRef:
    """`author_lineage` overrides the previous draft head as the parent; a Ghost Mode save always creates a version (#55).

    MCP-BRIDGE: a draft with `external_origin` must name the context fingerprint it was written from and always creates a version."""
    if not text.strip():
        raise ValueError('Чернетка не може бути порожньою')
    if external_origin is not None:
        # BUILD-EDITION-001: a draft from an external client is model-written; the author's own draft is not checked.
        from ..rating.guard import enforce_edition_limit
        target=repo.get_scene(scene_id)
        enforce_edition_limit(repo.get_story(target.story_id),target)
    if external_origin is not None and expected_context_fingerprint is None:
        raise ValueError('Чернетка із зовнішнього клієнта потребує відбитка контексту')
    if external_origin is not None and expected_draft_version_id is _NOT_READ:
        raise ValueError('Чернетка із зовнішнього клієнта потребує ідентифікатора прочитаної чернетки')
    if expected_context_fingerprint is not None:
        from ..domain import RevisionConflict
        current=repo.get_scene(scene_id)
        if current.revision!=expected_revision:raise RevisionConflict('Сцену вже змінено')
        # #108: a fresh revision does not prove the client rewrote the current draft rather than its own old copy.
        if expected_draft_version_id is not _NOT_READ and current.heads.get('draft')!=expected_draft_version_id:raise RevisionConflict(STALE_DRAFT)
        if writing_fingerprint(repo,current)!=expected_context_fingerprint:raise RevisionConflict(CONTEXT_CHANGED)
    if ghost_rewrite is None and external_origin is None and draft_form is _NOT_READ:
        unchanged=repo.unchanged_scene_text(scene_id,'draft',text,expected_revision,content_format)
        # a restore with the same text but another outline marker is still a change (SCENE-OUTLINE §1.1)
        if unchanged and not (restored_from_version_id and repo.get_version(restored_from_version_id).draft_form!=unchanged[1].draft_form):
            return unchanged[1]
    scene=repo.get_scene(scene_id)
    if draft_form is _NOT_READ:draft_form=_inherited_form(repo,scene,ghost_rewrite,external_origin,restored_from_version_id)
    content_format=_author_format(repo,scene,'draft',content_format)
    from ..memory.forwarding import projection_policy
    policy=projection_policy(repo.context_view(scene.story_id),scene.id)
    snapshot=_manual_snapshot(repo,scene,'draft',day_selectors=external_origin is not None)
    ref=repo.save_version(scene.story_id,scene.id,'draft',text,list(snapshot.refs),dependency_snapshot=snapshot,manual_projection_policy=policy,content_format=content_format,author_lineage=author_lineage or _lineage(scene,'draft'),ghost_rewrite=ghost_rewrite,external_origin=external_origin,draft_form=draft_form)
    repo.set_head(scene.id,'draft',ref.id,expected_revision,restored_from_version_id=restored_from_version_id)  # STYLIST-MODE-S03
    return ref


def _inherited_form(repo,scene,ghost_rewrite,external_origin,restored_from_version_id):
    """SCENE-OUTLINE §1.1: an author save keeps the outline marker of the version it was made from; Ghost Mode and a chat
    draft are prose."""
    if ghost_rewrite is not None or external_origin is not None:return None
    source=restored_from_version_id or scene.heads.get('draft')
    if not source:return None
    ref=repo.get_version(source)
    if ref.story_id!=scene.story_id or ref.scene_id!=scene.id:raise ValueError('Версія належить іншій сцені')
    return ref.draft_form


def unmark_outline(repo,scene_id: str,version_id: str,expected_revision: int) -> VersionRef:
    """SCENE-OUTLINE «Це вже мій текст»: the same text as a new draft without the outline marker, lineage to the outline."""
    from ..domain import AuthorLineage
    from ..storage.outline import is_outline
    ref=repo.get_version(version_id)
    if ref.scene_id!=scene_id or not is_outline(ref):raise ValueError('Зняти позначку можна лише з конспекту цієї сцени')
    return save_manual_draft(repo,scene_id,repo.read_text(version_id),expected_revision,ref.content_format,author_lineage=AuthorLineage(parent_version_id=version_id),draft_form=None)


def _lineage(scene,head):
    """The current head of the same material: the version this manual save was made from (metadata only, #44)."""
    from ..domain import AuthorLineage
    parent=scene.heads.get(head)
    return AuthorLineage(parent_version_id=parent) if parent else None


def _author_format(repo,scene,head,requested):
    """Old clients preserve the selected material's explicit interpretation."""
    if requested is not None:return requested
    current=scene.heads.get(head)
    return repo.get_version(current).content_format if current else 'plain'


def _manual_snapshot(repo,scene,head,*,day_selectors=False):
    """The author_text snapshot of a manual save, from a fresh view (storage.snapshots.author_text_snapshot)."""
    from ..storage.snapshots import author_text_snapshot
    return author_text_snapshot(repo.context_view(scene.story_id),scene,day_selectors=day_selectors)
