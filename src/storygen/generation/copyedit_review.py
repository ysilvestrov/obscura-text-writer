"""Editor proposal read/selection service, using public repository methods."""
from ..sentence_groups import apply_author_variants,author_variant_keys,sentence_context,sentence_groups,validate_group_selection

from ..copyediting import proposal_data, ensure_selectable, validate_indices, apply_proposal
from ..dependency_models import DependencySnapshot
from ..storage.snapshots import compare_snapshot


def copyedit_preview(repo, scene_id, attempt_id):
    attempt = repo.get_attempt(attempt_id)
    if attempt.scene_id != scene_id:
        raise ValueError('Пропозиція належить іншій сцені')
    view = repo.context_view(attempt.story_id)
    scene, original, proposal, text, fingerprint = proposal_data(view, attempt)
    reason = None
    try:
        ensure_selectable(view, attempt, compare_snapshot(view, DependencySnapshot.model_validate(attempt.context["dependency_snapshot"])))
    except ValueError as exc:
        reason = str(exc)
    from ..writing_mode import proposal_refusal
    reason = reason or proposal_refusal(view.story, attempt)
    raw=attempt.context['copyedit_proposal']
    content_format=view.get_version(raw['draft_id']).content_format
    edits=[e.model_dump() for e in proposal.edits]
    from ..evidence import fragment_text
    fragments = {f.id: f for f in fragment_text(original)} if raw['protocol_version']==1 else {}
    for edit in edits:
        if raw['protocol_version']==2:
            start, end = edit['start'], edit['end']
            edit.update(category='unclassified')
        else:
            fragment = fragments[edit['fragment_id']]
            start = fragment.start + fragment.text.index(edit['original'])
            end = start + len(edit['original'])
        edit.update(sentence_context(original, start, end))
    from .edit_classification import classification_state
    advice=classification_state(repo,attempt,fingerprint) if raw['protocol_version']==2 else dict(classification=None,classification_history=[],can_classify=False,classification_reason='Доступно для редактури з diff')
    if text==original:
        advice.update(can_classify=False,classification_reason='Немає змін для класифікації')
    return dict(**advice,attempt_id=attempt.id, source='editor_import' if attempt.context.get('editor_import') else None, has_changes=text!=original,protocol_version=raw['protocol_version'],default_selected_indices=[] if raw['protocol_version']==2 else list(range(len(edits))),original=original, edits=edits,groups=sentence_groups(original,proposal,content_format),grouping_version=2 if content_format=='markdown' else 1,
                warnings=attempt.context.get('editor_warnings',[]),
                preview=text, proposal_fingerprint=fingerprint, expected_revision=scene.revision,
                decisions=attempt.context.get('copyedit_decisions', []), can_apply=reason is None, reason=reason)


def select_copyedits(repo, scene_id, attempt_id, selected_indices, expected_revision, proposal_fingerprint, split_groups=(), author_variants=None, mode='manual'):
    attempt = repo.get_attempt(attempt_id)
    if attempt.scene_id != scene_id:
        raise ValueError('Пропозиція належить іншій сцені')
    view = repo.context_view(attempt.story_id)
    _, original, proposal, _, fingerprint = proposal_data(view, attempt)
    if fingerprint != proposal_fingerprint:
        raise ValueError('Пропозиція змінилася; відкрийте її знову')
    indices = validate_indices(selected_indices, len(proposal.edits));split=sorted(set(split_groups))
    content_format=repo.get_version(attempt.context['copyedit_proposal']['draft_id']).content_format
    validate_group_selection(original,proposal,indices,content_format,split)
    variants=author_variant_keys(author_variants)
    author_text=apply_author_variants(original,proposal,indices,variants,content_format,split)  # EDIT-SENTENCE-GROUPS-S06: refused before any write
    ensure_selectable(view, attempt, compare_snapshot(view, DependencySnapshot.model_validate(attempt.context["dependency_snapshot"])))
    text = apply_proposal(original,proposal,indices)
    snapshot = DependencySnapshot.model_validate(attempt.context['dependency_snapshot'])
    source_ref=repo.get_version(attempt.context['copyedit_proposal']['draft_id'])
    origin = attempt.context.get('external_origin')  # a chat edit: the selection is still the model's text (VALID-LINKS)
    from ..domain import ExternalOrigin
    ref = repo.save_version(attempt.story_id, scene_id, 'edited', text, attempt.context['input_refs'],
                            attempt.run_id, dependency_snapshot=snapshot,content_format=source_ref.content_format,
                            external_origin=ExternalOrigin.model_validate(origin) if origin else None)
    from .language import language_warnings, scene_prose_language
    result = repo.commit_copyedit_selection(attempt_id, ref, indices, expected_revision, fingerprint, language_warnings(text, scene_prose_language(repo, scene_id)), split, mode=mode)
    if variants:
        # EDIT-SENTENCE-GROUPS-S06: the editor's version stays exactly the selected edits; the author's sentences are the
        # author's manual prose on top of it. A failure here keeps the accepted edits and hands the variants back.
        from . import dependencies
        try:
            manual = dependencies.save_manual_prose(repo, scene_id, author_text, result['scene'].revision, content_format)
            result.update(editor_version=result['version'], version=manual, scene=repo.get_scene(scene_id))  # `version`: the prose head
        except ValueError as exc:
            result['author_variant_error'] = str(exc)
            result['author_variants'] = {str(key): value for key, value in variants.items()}
    return result


def selection_preview(repo,scene_id,attempt_id,indices,expected_revision,fingerprint,split_groups=(),author_variants=None):
    preview=copyedit_preview(repo,scene_id,attempt_id)
    if preview['expected_revision']!=expected_revision or preview['proposal_fingerprint']!=fingerprint:
        from ..domain import RevisionConflict
        raise RevisionConflict('Сцену або пропозицію змінено; відкрийте перегляд знову')
    if not preview['can_apply']:
        raise ValueError(preview['reason'])
    attempt=repo.get_attempt(attempt_id)
    _,original,proposal,_,_=proposal_data(repo.context_view(attempt.story_id),attempt)
    indices=validate_indices(indices,len(proposal.edits))
    content_format=repo.get_version(attempt.context['copyedit_proposal']['draft_id']).content_format
    validate_group_selection(original,proposal,indices,content_format,sorted(set(split_groups)))
    text=apply_author_variants(original,proposal,indices,author_variants or {},content_format,sorted(set(split_groups)))
    from ..rewrite_diff import rewrite_warnings
    return dict(text=text,selected_indices=indices,proposal_fingerprint=fingerprint,warnings=rewrite_warnings(original,text,[proposal.edits[i] for i in indices]) if preview['protocol_version']==2 else [])
