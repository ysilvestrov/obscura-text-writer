import json
import threading

from ..domain import StageAttempt, new_id
from ..memory.journal import load_memory, parse_memory_result
from ..memory.service import journal_before, validate_memory_journal
from ..run_models import NOTHING_TO_ACCEPT
from ..providers.policy import STAGE_POLICY_ROLE, check_consent, check_refusal, context_rating, record_refusal
from .audit_output import AUDIT_STAGES
from .fact_check_context import FACT_CHECK_REFUSED, FACT_CHECK_STAGES
from .stream_buffer import StreamBuffer


def execute_stage(
    repo,
    scene_id: str | None,
    stage: str,
    context,
    gateway,
    cancel: threading.Event,
    on_delta,
    run_id: str | None = None,
    task_cursor: int | None = None,
    external_origin=None,
) -> StageAttempt:
    """`external_origin` (MCP-BRIDGE package 3): the answer came from a chat client through `ExternalTextGateway`;
    the version and the attempt carry the client's claim."""
    # MODEL-003/MODEL-004: the single enforcement point for every model call except a chat answer.
    policy_role=policy_rating=None
    if external_origin is None and stage in STAGE_POLICY_ROLE:
        policy_role=STAGE_POLICY_ROLE[stage]
        policy_rating=context_rating(repo,context)
        provider=context.settings.provider
        check_refusal(repo,policy_role,provider,policy_rating)
        if provider.provider!='venice':  # Venice checks consent against its catalog in the gateway.
            check_consent(repo,policy_role,provider,policy_rating,None)
    from ..writing_mode import AUTHOR_WRITES, PROSE_STAGES, AuthorWritesBlocked, is_author
    # WRITING-MODE-S06 (R-49): no model and no chat answer writes prose in a «Пишу сам» story — whatever the bridge header.
    if stage in PROSE_STAGES and is_author(repo,context.story_id):
        raise AuthorWritesBlocked(AUTHOR_WRITES)
    id=new_id()
    attempt=StageAttempt(
        id=id,
        run_id=run_id,
        story_id=context.story_id,
        scene_id=scene_id,
        stage=stage,
        context=context.model_dump(),
        partial_path=f'stories/{context.story_id}/runs/{id}/partial.txt'
    )
    if stage=='classify':
        from .edit_classification import identity
        attempt.context.update({key:context.fragments[key] for key in ['classification_proposal_id','classification_fingerprint']})
        attempt.context['classification_identity']=identity(context.settings.provider)
    if stage=='publication_suggest' and 'publication_selection' in context.fragments:
        # R16-SUGGEST-S07: what was selected is known before dispatch; it is not proof that a model read it.
        attempt.context['publication_selection']=json.loads(context.fragments['publication_selection'])
    if task_cursor is not None:
        attempt.context['run_cursor']=task_cursor
    if external_origin is not None:
        attempt.context['external_origin']=external_origin.model_dump()
    repo.save_attempt(attempt)  # Persist exact inputs before a model can receive anything.
    if hasattr(gateway,'bind_accounting'):
        from ..providers.accounting import CallAccounting
        run=repo.get_run(run_id) if run_id else None
        gateway.bind_accounting(
            CallAccounting(
                repo,
                'story:' + context.story_id,
                run_id or attempt.id,
                attempt.id,
                attempt.id,
                run.request.budget_limit_usd if run else None,
            )
        )
    request=context if policy_role is None else context.model_copy(update={'policy_role':policy_role,'policy_rating':policy_rating})
    parts=[]
    terminal=None
    try:
        with StreamBuffer(repo.files.open_partial(attempt.partial_path), on_delta) as buffer:
            for event in gateway.stream(request,cancel):
                if event.type=='delta':
                    parts.append(event.text)
                    buffer.append(event.text)
                else:
                    terminal=event
    except Exception:
        attempt.state='cancelled' if cancel.is_set() else 'failed'
        attempt.error='Потік або збереження checkpoint перервано. Автоматичного повтору немає.'
        if stage=='publication_suggest':
            attempt.context['publication_failure']={'category':attempt.state if cancel.is_set() else 'technical','message':attempt.error}
        repo.save_attempt(attempt)
        raise
    if stage in PROSE_STAGES and is_author(repo,context.story_id):
        # The author switched while the response streamed: the call is paid, but no prose version is created (І1).
        if terminal:attempt.usage,attempt.finish_reason=terminal.usage,terminal.finish_reason
        if getattr(gateway,'accounting',None):attempt.context['accounting']=gateway.accounting.result
        attempt.state='cancelled' if cancel.is_set() else 'failed'
        attempt.error=AUTHOR_WRITES
        repo.save_attempt(attempt)
        raise AuthorWritesBlocked(AUTHOR_WRITES)
    text=''.join(parts)
    from . import broken_text
    guard=broken_text.stage_category(stage,context.settings.edit_mode)
    if guard:
        instructions,document=(broken_text.request_parts(context.api_request) if context.api_request else
            (context.system_text or '',context.user_text or ''))
        known=broken_text.known_words(document,instructions)
    else:
        known=frozenset()
    broken=broken_text.structured_broken(text,known) if guard==1 else []
    from .run_warnings import stage_retirement
    stage_retirement(attempt,gateway,context.settings.provider.model)
    accounting=getattr(gateway,'accounting',None)
    if accounting:
        attempt.context['accounting']=accounting.result
        if accounting.warning:
            attempt.context['accounting_warning']=accounting.warning
    if terminal:
        if terminal.type=='error' and terminal.failure:attempt.context['generation_failure']=terminal.failure
        elif terminal.type=='error' and terminal.refusal and stage in {'prepare','brief','draft','edit','memory'}:
            # STAGE-AUTO-RETRY (spec 2026-12-20 §2): a refusal the gateway marks only by its flag is recorded, so the run
            # loop does not retry a content refusal of the provider.
            attempt.context['generation_failure']={'category':'refusal_unknown','message':terminal.message}
        attempt.usage=terminal.usage
        attempt.finish_reason=terminal.finish_reason
        if stage=='classify' and terminal.refusal:
            attempt.context['classification_refusal']=True
        if stage=='classify' and terminal.type=='error':
            if terminal.finish_reason=='content_filter':
                terminal.message='Класифікатор відмовився через контент; автоматичного повтору немає.'
            failure = (
                {'category': 'refusal_content', 'message': terminal.message}
                if terminal.finish_reason == 'content_filter'
                else terminal.failure or {
                    'category': (
                        'refusal_unknown'
                        if terminal.refusal
                        else 'output_limit' if terminal.finish_reason == 'length' else 'technical'
                    ),
                    'message': terminal.message,
                }
            )
            attempt.context['classification_failure']=failure
            if failure['category'].startswith('refusal_'):
                attempt.context['classification_refusal']=True
        if context.api_request:
            try:
                from ..token_budget.service import record_usage
                record_usage(repo,context.settings.provider.provider,context.settings.provider.base_url,
                    context.api_request,attempt.usage,attempt.id)
            except Exception:
                attempt.context['token_observation_warning']='Не вдалося зберегти token usage; первинні дані лишилися у спробі.'
    if policy_role is not None and (attempt.finish_reason=='content_filter' or (terminal and terminal.refusal)):
        try:
            record_refusal(repo,policy_role,context.settings.provider,policy_rating,story_id=context.story_id,scene_id=scene_id,
                attempt_id=attempt.id,category='refusal_content' if attempt.finish_reason=='content_filter' else 'refusal_unknown')
        except Exception:
            attempt.context['model_policy_warning']='Не вдалося зберегти відмову моделі; наступні виклики не заблоковано.'
    if cancel.is_set() or (terminal and terminal.type=='cancelled'):
        attempt.state='cancelled'
    elif terminal is None or terminal.type!='terminal' or terminal.finish_reason!='stop' or not text.strip() or (stage=='rewrite' and terminal.refusal):
        attempt.state='failed'
        if (stage=='edit' and terminal and terminal.finish_reason=='stop' and not text.strip()
                and (terminal.type=='terminal' or terminal.failure.get('category')=='empty_output')):
            attempt.context['editor_failure']={'category':'empty_output','message':'Стиліст повернув порожню відповідь'}
            attempt.error=(terminal.message or 'Стиліст повернув порожню відповідь. Автоматичного повтору немає.')+NOTHING_TO_ACCEPT
        else:
            attempt.error=terminal.message if terminal else 'Потік не має підтвердженого завершення'
    elif broken:
        # Spec 2026-11-17-broken-letters-guard: a reply the author cannot edit is rejected whole; only the count is
        # reported, never the words (MEMORY-004 keeps document text out of diagnostics).
        attempt.state='failed'
        attempt.error=broken_text.failure_message(len(broken))
        terminal.failure={'category':'broken_output','message':attempt.error}
        attempt.context['classification_failure' if stage=='classify' else 'generation_failure']=dict(terminal.failure)
    elif guard==3 and stage not in {'brief','prepare'} and broken_text.new_broken_words(text,known):
        attempt.context['broken_text_warnings']=[broken_text.kept_warning(len(broken_text.new_broken_words(text,known)))]
    if attempt.state!='running':
        if stage=='rewrite':
            category=('cancelled' if attempt.state=='cancelled' else
                'refusal_content' if attempt.finish_reason=='content_filter' else
                'refusal_unknown' if terminal and terminal.refusal else
                'output_limit' if attempt.finish_reason=='length' else
                'empty_output' if terminal and terminal.finish_reason=='stop' and not text.strip() else
                terminal.failure.get('category','technical') if terminal else 'incomplete')
            if category=='empty_output':
                from ..providers.streaming import empty_output_message
                attempt.error=empty_output_message(context,attempt.usage)
            elif category.startswith('refusal_'):
                attempt.error=attempt.error or 'Белетрист відмовився; автоматичного повтору немає'
            attempt.error=attempt.error or 'Переписування не завершено; автоматичного повтору немає'
            attempt.context['rewrite_failure']={'category':category,'message':attempt.error}
        if stage=='edit' and attempt.state=='failed' and context.fragments.get('edit_loop_run_id'):
            attempt.context['edit_loop_failure_origin']='model_response'
        if stage=='publication_suggest':
            category=('cancelled' if attempt.state=='cancelled' else
                'output_limit' if attempt.finish_reason=='length' else
                'refusal_content' if attempt.finish_reason=='content_filter' else
                'refusal_unknown' if terminal and terminal.refusal else
                'empty_output' if terminal and terminal.finish_reason=='stop' and not text.strip() else
                (terminal.failure.get('category','technical') if terminal else 'incomplete'))
            attempt.error=attempt.error or {'empty_output':'Драматург повернув порожню відповідь','output_limit':'Вичерпано ліміт відповіді'}.get(category,'Пропозицію не завершено')
            attempt.context['publication_failure']={**(terminal.failure if terminal else {}),'category':category,'message':attempt.error}
        if stage=='character_extract':
            category=('cancelled' if attempt.state=='cancelled' else
                'output_limit' if attempt.finish_reason=='length' else
                'refusal_content' if attempt.finish_reason=='content_filter' else
                'refusal_unknown' if terminal and terminal.refusal else
                'empty_output' if terminal and terminal.finish_reason=='stop' and not text.strip() else
                (terminal.failure.get('category','technical') if terminal else 'incomplete'))
            from ..characters.extract import EXTRACT_REFUSED
            attempt.error=attempt.error or {'empty_output':'Модель не дала відповіді','output_limit':'Вичерпано ліміт відповіді',
                'refusal_content':EXTRACT_REFUSED,'refusal_unknown':EXTRACT_REFUSED}.get(category,'Пошук персонажів не завершено')
            attempt.context['extract_failure']={**(terminal.failure if terminal else {}),'category':category,'message':attempt.error}
        if stage=='memory_entities':
            category=('cancelled' if attempt.state=='cancelled' else
                'output_limit' if attempt.finish_reason=='length' else
                'refusal_content' if attempt.finish_reason=='content_filter' else
                'refusal_unknown' if terminal and terminal.refusal else
                'empty_output' if terminal and terminal.finish_reason=='stop' and not text.strip() else
                (terminal.failure.get('category','technical') if terminal else 'incomplete'))
            from .entities_context import ENTITIES_REFUSED
            attempt.error=attempt.error or {'empty_output':'Модель не дала відповіді','output_limit':'Вичерпано ліміт відповіді',
                'refusal_content':ENTITIES_REFUSED,'refusal_unknown':ENTITIES_REFUSED}.get(category,'Розмітку сутностей не завершено')
            attempt.context['entities_failure']={**(terminal.failure if terminal else {}),'category':category,'message':attempt.error}
        if stage=='place_setting':
            category=('cancelled' if attempt.state=='cancelled' else
                'output_limit' if attempt.finish_reason=='length' else
                'refusal_content' if attempt.finish_reason=='content_filter' else
                'refusal_unknown' if terminal and terminal.refusal else
                'empty_output' if terminal and terminal.finish_reason=='stop' and not text.strip() else
                (terminal.failure.get('category','technical') if terminal else 'incomplete'))
            from .setting_context import SETTING_REFUSED
            attempt.error={'empty_output':'Модель не дала відповіді','output_limit':'Вичерпано ліміт відповіді',
                'refusal_content':SETTING_REFUSED,'refusal_unknown':SETTING_REFUSED}.get(category,attempt.error or 'Обстановку місць не записано')
            attempt.context['place_setting_failure']={**(terminal.failure if terminal else {}),'category':category,'message':attempt.error}
        if stage=='place_compare':
            category=('cancelled' if attempt.state=='cancelled' else
                'output_limit' if attempt.finish_reason=='length' else
                'refusal_content' if attempt.finish_reason=='content_filter' else
                'refusal_unknown' if terminal and terminal.refusal else
                'empty_output' if terminal and terminal.finish_reason=='stop' and not text.strip() else
                (terminal.failure.get('category','technical') if terminal else 'incomplete'))
            from .compare_context import COMPARE_NOT_RECORDED, COMPARE_REFUSED
            attempt.error={'empty_output':'Модель не дала відповіді','output_limit':'Вичерпано ліміт відповіді',
                'refusal_content':COMPARE_REFUSED,'refusal_unknown':COMPARE_REFUSED}.get(category,attempt.error or COMPARE_NOT_RECORDED)
            attempt.context['place_compare_failure']={**(terminal.failure if terminal else {}),'category':category,'message':attempt.error}
        if stage=='literary':
            category=('cancelled' if attempt.state=='cancelled' else
                'output_limit' if attempt.finish_reason=='length' else
                'refusal_content' if attempt.finish_reason=='content_filter' else
                'refusal_unknown' if terminal and terminal.refusal else
                'empty_output' if terminal and terminal.finish_reason=='stop' and not text.strip() else
                (terminal.failure.get('category','technical') if terminal else 'incomplete'))
            from .literary_output import FAILURE_MESSAGES
            attempt.error=FAILURE_MESSAGES.get(category,attempt.error or 'Літературне редагування не завершено')
            attempt.context['literary_failure']={**(terminal.failure if terminal else {}),'category':category,'message':attempt.error}
        if stage=='memory_facts':
            category=('cancelled' if attempt.state=='cancelled' else
                'output_limit' if attempt.finish_reason=='length' else
                'refusal_content' if attempt.finish_reason=='content_filter' else
                'refusal_unknown' if terminal and terminal.refusal else
                'empty_output' if terminal and terminal.finish_reason=='stop' and not text.strip() else
                (terminal.failure.get('category','technical') if terminal else 'incomplete'))
            from .facts_context import FACTS_REFUSED
            attempt.error=attempt.error or {'empty_output':'Модель не дала відповіді','output_limit':'Вичерпано ліміт відповіді',
                'refusal_content':FACTS_REFUSED,'refusal_unknown':FACTS_REFUSED}.get(category,'Доповнення пам’яті не завершено')
            attempt.context['memory_facts_failure']={**(terminal.failure if terminal else {}),'category':category,'message':attempt.error}
        if stage in FACT_CHECK_STAGES:
            category=('cancelled' if attempt.state=='cancelled' else
                'output_limit' if attempt.finish_reason=='length' else
                'refusal_content' if attempt.finish_reason=='content_filter' else
                'refusal_unknown' if terminal and terminal.refusal else
                'empty_output' if terminal and terminal.finish_reason=='stop' and not text.strip() else
                (terminal.failure.get('category','technical') if terminal else 'incomplete'))
            attempt.error=attempt.error or {'empty_output':'Модель не дала відповіді','output_limit':'Вичерпано ліміт відповіді',
                'refusal_content':FACT_CHECK_REFUSED,'refusal_unknown':FACT_CHECK_REFUSED}.get(category,'Перевірку фактів не завершено')
            attempt.context['fact_check_failure']={**(terminal.failure if terminal else {}),'category':category,'message':attempt.error}
        if stage=='timeline_summary':
            attempt.error=attempt.error or ('Модель Архіваріуса повернула порожній підсумок' if attempt.state=='failed' and not text.strip() else 'Підсумок не завершено; автоматичного повтору немає')
            attempt.context['summary_failure']={'category':attempt.state,'message':attempt.error}
        if stage=='classify' and attempt.state=='failed' and not attempt.context.get('classification_failure'):
            attempt.context['classification_failure']={'category':'output_limit' if attempt.finish_reason=='length' else 'incomplete','message':attempt.error}
        return repo.save_attempt(attempt)
    try:
        if stage=='rewrite':
            from .assisted_writing import save_rewrite_result
            return save_rewrite_result(repo,attempt,context,text,known)
        proposed=False
        if stage=='timeline_summary':
            from .timeline_summary import finish_summary
            return finish_summary(repo,attempt,context,text,run_id)
        if stage=='character_extract':
            # CHARACTER-EXTRACT: the run (generation/extract_run) applies the answer; no version is written here.
            from ..characters.extract import parse_extract, parse_places
            parse=parse_places if context.fragments.get('extract_scope')=='places' else parse_extract  # LOCATION-ENTRIES §5
            attempt.context['extract_response']=parse(text).model_dump()
            attempt.state='completed'
            return repo.save_attempt(attempt)
        if stage=='memory_entities':
            # MEMORY-ENTITIES-S08: the run (generation/entities_run) applies the answer; no version is written here.
            from ..memory.entity_marking import parse_entity_response
            attempt.context['entities_response']=parse_entity_response(text).model_dump()
            attempt.state='completed'
            return repo.save_attempt(attempt)
        if stage=='place_setting':
            # LOCATION-ENTRIES: the answer goes into the location cards with the key and maps captured with the context;
            # no version is written. A stale key completes with `stale: True` and writes nothing.
            from ..location_setting import parse_setting
            from ..storage import location_setting as setting_store
            from .setting_context import SCENE_GONE
            items=parse_setting(text).entries
            key=context.fragments['place_setting_key']
            places=json.loads(context.fragments['place_setting_places'])
            refs=json.loads(context.fragments['place_setting_refs'])
            try:
                attempt.context['place_setting']=setting_store.apply_scene_setting(repo,context.story_id,scene_id,items,key,places,refs)
            except setting_store.SceneGone:
                raise ValueError(SCENE_GONE) from None
            attempt.state='completed'
            return repo.save_attempt(attempt)
        if stage=='place_compare':
            # LOCATION-ENTRIES-S16: open contradictions and marks go into the location cards; no version is written.
            from ..place_compare import parse_compare
            from ..storage import place_compare as compare_store
            from .compare_context import COMPARE_GONE
            asked=json.loads(context.fragments['place_compare_asked'])
            items=parse_compare(text,[len(new['marks']) for new in asked])
            try:
                attempt.context['place_compare']=compare_store.apply_comparison(repo,context.story_id,scene_id,asked,items)
            except compare_store.SceneGone:
                raise ValueError(COMPARE_GONE) from None
            attempt.state='completed'
            return repo.save_attempt(attempt)
        if stage=='literary':
            # LITERARY-EDITOR: the run (generation/literary_run) turns the notes into comments; no version is written here.
            from .literary_output import parse_literary
            if terminal.refusal:raise ValueError('refusal')
            attempt.context['literary_response']=parse_literary(text).model_dump()
            attempt.state='completed'
            return repo.save_attempt(attempt)
        if stage=='memory_facts':
            # MEMORY-FACTS-S04: the run (generation/facts_run) saves the layer; no version is written here.
            from .facts_context import parse_facts_answer
            attempt.context['memory_facts_events']=[e.model_dump(mode='json') for e in parse_facts_answer(repo,context,text)]
            attempt.state='completed'
            return repo.save_attempt(attempt)
        if stage in FACT_CHECK_STAGES:
            # FACT-CHECK-S03: the run (generation/fact_check_run) reads the answer, it knows the request; no version is written.
            from ..factcheck.models import read_answer
            if terminal.refusal:
                raise ValueError(FACT_CHECK_REFUSED)
            read_answer(text)
            attempt.context['fact_check_answer']=text
            attempt.state='completed'
            return repo.save_attempt(attempt)
        if stage in AUDIT_STAGES:
            # VALID-LINKS: the auditor reads, it does not write a version; audit.commit_audit_verdict writes the verdict.
            from .audit_output import outcome, parse_audit, verdict_discrepancies
            response=parse_audit(text)
            verdict_discrepancies(response)  # storage limits checked before the attempt counts as completed
            attempt.context['audit_verdict']={**response.model_dump(mode='json'),'outcome':outcome(response)}
            attempt.state='completed'
            return repo.save_attempt(attempt)
        if stage=='publication_suggest':
            from ..publication_suggestions import parse_suggestions, fingerprint
            proposal={'source_stamp':json.loads(context.fragments['publication_sources']),
                'eligible_fields':json.loads(context.fragments['publication_eligible'])}
            attempt.context['publication_warnings']=[]
            proposal['suggestions']=parse_suggestions(text,proposal['eligible_fields'],attempt.context['publication_warnings'])
            proposal['suggestions'],dropped=broken_text.drop_broken_suggestions(proposal['suggestions'],known)
            if dropped:
                if not proposal['suggestions']:
                    raise ValueError('Усі поля пропозиції мають пошкоджені літери «�»; сирий текст збережено')
                attempt.context['publication_warnings'].append(broken_text.dropped_warning(dropped))
            proposal['fingerprint']=fingerprint(proposal)
            attempt.context['publication_proposal']=proposal
            attempt.state='completed'
            return repo.save_attempt(attempt)
        elif stage=='classify':
            from .edit_classification import parse_classification,text_refusal
            try:
                result=parse_classification(text,int(context.fragments['classification_count']))
            except ValueError:
                if text_refusal(text):
                    attempt.context['classification_refusal']=True
                    raise ValueError('Класифікатор відмовився; ця модель більше не використовуватиметься для класифікації цього оповідання')
                raise
            attempt.context['classification_result']=result.model_dump()
            attempt.state='completed'
            return repo.save_attempt(attempt)
        elif stage=='brief':
            from .planner_output import parse_planner_output
            attempt.context['planner_warnings']=[]
            brief,text=parse_planner_output(text,stage,attempt.context['planner_warnings'])
            proposed=bool(brief.proposed_changes)
            if context.fragments.get('brief_fix_verdict_id'):  # CONSISTENCY-FIX §5: the author decides on every change
                from .link_fix import NO_CHANGE, same_brief
                if same_brief(repo.read_text(context.fragments['brief_fix_source_id']),brief):
                    attempt.context['planner_warnings'].append(NO_CHANGE)
                    attempt.state='completed'
                    return repo.save_attempt(attempt)
                proposed=True
            if broken_text.new_broken_words(text,known):
                attempt.context['broken_text_warnings']=[broken_text.kept_warning(len(broken_text.new_broken_words(text,known)))]
            if brief.introduced:
                try:
                    from ..book.protagonists import scene_hero
                    from ..characters.acquaintance import unexpected_introduced
                    from ..characters.models import load_characters
                    view=repo.context_view(context.story_id) if hasattr(repo,'context_view') else repo
                    scene=view.get_scene(scene_id)
                    story=view.get_story(context.story_id)
                    cards=load_characters(view.read_text(story.characters_version_id)) if story.characters_version_id else []
                    hero=scene_hero(story,cards,view.list_scenes(story.id),scene)
                    if unexpected_introduced(scene,hero,brief.introduced):
                        attempt.context['planner_warnings'].append('Драматург: introduced містить ID поза складом сцени або головного героя; їх не враховано.')
                except Exception:
                    pass  # попередження допоміжне: збій не має провалювати оплачений brief
        elif stage=='prepare':
            from .planner_output import parse_planner_output
            attempt.context['planner_warnings']=[]
            _,text=parse_planner_output(text,stage,attempt.context['planner_warnings'])
            if broken_text.new_broken_words(text,known):
                attempt.context['broken_text_warnings']=[broken_text.kept_warning(len(broken_text.new_broken_words(text,known)))]
        elif stage=='memory':
            scene=repo.get_scene(scene_id)
            previous = (
                load_memory(context.fragments['previous_memory'])
                if 'previous_memory' in context.fragments
                else journal_before(repo, scene_id)
            )
            from ..memory.series_start import read_source
            sources={id:read_source(repo,id) for id in previous.source_prose_ids}
            # Validate against the exact source passed in this attempt, not a concurrent replacement.
            expected = [
                id for id in context.input_refs
                if repo.get_version(id).scene_id == scene_id
                and repo.get_version(id).kind in {'edited', 'manual'}
            ]
            if len(expected)!=1:
                raise ValueError('Немає єдиного зафіксованого джерела прози')
            prose_id=expected[0]
            sources[prose_id]=repo.read_text(prose_id)
            memory_warnings=[]
            attempt.context['memory_warnings']=memory_warnings
            snapshot=parse_memory_result(text,previous,prose_id,sources[prose_id],context.settings.memory_mode,
                json.loads(context.fragments.get('memory_allowed_character_ids','[]')),warnings=memory_warnings,
                # Attempts captured before wire v3 have no key and keep the v2 parser; v4 checks against captured bounds.
                wire_version=int(context.fragments.get('memory_wire_version','2')),
                bounds=json.loads(context.fragments['memory_schema_bounds']) if context.fragments.get('memory_wire_version') in ('4','5') else None,
                # MEMORY-002-S23: the story language is the memory prompt's (locked once the story has model material).
                scene_id=scene_id,language=repo.get_story(context.story_id).language)
            validate_memory_journal(snapshot,sources,previous)
            try:
                # MEMORY-ENTITIES-S09: a thread closed outside its people is a warning for the author, never a rejection.
                from ..memory.thread_guard import closure_warnings
                view=repo.context_view(context.story_id) if hasattr(repo,'context_view') else repo
                memory_warnings+=closure_warnings(view,view.get_story(context.story_id),scene,previous,snapshot)
            except Exception:
                pass  # the warning is auxiliary: a failure must not fail a paid memory stage
            text=snapshot.model_dump_json()
        elif stage=='edit' and context.settings.edit_mode=='prose' and context.fragments.get('edit_loop_run_id'):
            from ..rewrite_diff import build_rewrite_diff
            from .editor_loop import save_pass_result
            original=repo.read_text(context.fragments['copyedit_draft_id'])
            build_rewrite_diff(original,text)
            return save_pass_result(repo,attempt,context,original,text)
        elif stage=='edit' and context.settings.edit_mode=='prose' and context.fragments.get('copyedit_draft_id'):
            # EDIT-DIAGNOSTICS-S03: a single edit commits prose without review, so an excerpt is rejected before saving.
            from .editor_output import shrink_check
            original=repo.read_text(context.fragments['copyedit_draft_id'])
            if text!=original:shrink_check(text,original,original)
        elif stage=='edit' and context.settings.edit_mode=='diff':
            from ..rewrite_diff import build_rewrite_diff, rewrite_warnings
            draft_id=context.fragments['copyedit_draft_id']
            original=repo.read_text(draft_id)
            proposal=build_rewrite_diff(original,text)
            bad=broken_text.broken_diff_edits(original,proposal,known)
            if bad:
                proposal=broken_text.drop_diff_edits(original,proposal,bad)
                if context.fragments.get('edit_loop_run_id'):
                    attempt.context['broken_text_warnings']=[broken_text.dropped_warning(len(bad))]
                elif proposal is None:
                    raise ValueError('Стиліст не запропонував змін')
                text=proposal.candidate_text if proposal else original
            if context.fragments.get('edit_loop_run_id'):
                from .editor_loop import save_pass_result
                return save_pass_result(repo,attempt,context,original,text)
            from ..copyediting import require_editor_changes
            require_editor_changes(original,text)
            from .editor_output import shrink_check
            shrink_check(text,original,original)  # EDIT-DIAGNOSTICS-S03
            attempt.context['copyedit_proposal']={'protocol_version':2,'draft_id':draft_id,'proposal':proposal.model_dump()}
            attempt.context['editor_warnings']=rewrite_warnings(original,text,proposal.edits)
            if bad:
                attempt.context['editor_warnings'].append(broken_text.dropped_warning(len(bad)))
            attempt.state='needs_review'
            attempt.error='Перегляньте зміни Стиліста та явно прийміть вибір. Поточну прозу не змінено.'
            return repo.save_attempt(attempt)
        elif stage=='edit' and context.settings.edit_mode=='patches':
            from .copyediting import apply_copyedits
            draft_id=context.fragments['copyedit_draft_id']
            from .editor_output import parse_editor_output
            editor_warnings=[]
            attempt.context['editor_warnings']=editor_warnings
            proposal,_=parse_editor_output(text,editor_warnings)
            original=repo.read_text(draft_id)
            kept=[edit for edit in proposal.edits if not broken_text.broken_patch(original,edit,known)]
            if len(kept)!=len(proposal.edits):
                warning=broken_text.dropped_warning(len(proposal.edits)-len(kept))
                if context.fragments.get('edit_loop_run_id'):
                    attempt.context['broken_text_warnings']=[warning]
                    if not kept:
                        from .editor_loop import save_pass_result
                        return save_pass_result(repo,attempt,context,original,original)
                elif not kept:
                    raise ValueError('Стиліст не запропонував змін')
                editor_warnings.append(warning)
                proposal=proposal.model_copy(update={'edits':kept})
            text=apply_copyedits(original,proposal)
            if context.fragments.get('edit_loop_run_id'):
                from .editor_loop import save_pass_result
                return save_pass_result(repo,attempt,context,original,text)
            from ..copyediting import require_editor_changes
            require_editor_changes(original,text)
            attempt.context['copyedit_proposal']={'protocol_version':1,'draft_id':draft_id,'proposal':proposal.model_dump()}
            from .language import language_warnings, scene_prose_language
            attempt.context['language_warnings']=language_warnings(text,scene_prose_language(repo,scene_id))
            if context.settings.edit_review=='review':
                attempt.state='needs_review'
                attempt.error='Оберіть точкові правки в панелі «Правки Стиліста» та застосуйте вибір. Поточну прозу не змінено.'
                return repo.save_attempt(attempt)
        if stage=='edit' and 'language_warnings' not in attempt.context:
            from .language import language_warnings, scene_prose_language
            attempt.context['language_warnings']=language_warnings(text,scene_prose_language(repo,scene_id))
        kind={'prepare':'canon','brief':'brief','draft':'draft','edit':'edited','memory':'memory'}[stage]
        ref=repo.save_version(
            context.story_id,
            scene_id,
            kind,
            text,
            context.input_refs,
            run_id,
            dependency_snapshot=context.dependency_snapshot,
            content_format=context.fragments.get('output_content_format','plain') if stage in {'draft','edit'} else 'plain',
            external_origin=external_origin,
            brief_fix=context.fragments.get('brief_fix_verdict_id'),
            draft_form='outline' if stage=='draft' and context.fragments.get('draft_variant')=='outline' else None,  # SCENE-OUTLINE
        )
        attempt.result_version_id=ref.id
        if proposed:
            attempt.state='needs_review'
            from .link_fix import REVIEW_BRIEF
            attempt.error=REVIEW_BRIEF if ref.brief_fix else 'Суттєві зміни потребують рішення автора'
            if ref.brief_fix and repo.get_scene(scene_id).heads.get('brief')!=context.fragments['brief_fix_source_id']:
                attempt.state,attempt.error='alternative',None  # the author changed the brief during the call
            return repo.save_attempt(attempt)
        repo.save_attempt(attempt)
        return repo.commit_stage_result(attempt.id,ref,context.scene_revision)
    except ValueError as exc:
        attempt.state='failed'
        if stage=='rewrite':
            attempt.error=str(exc)
            attempt.context['rewrite_failure']={'category':'protocol','message':str(exc)}
        elif stage=='publication_suggest':
            from ..publication_suggestions import text_refusal
            failure=text_refusal(text) or {'category':'protocol','message':str(exc)}
            attempt.error=failure['message']
            attempt.context['publication_failure']=failure
        elif stage=='timeline_summary':
            attempt.error=str(exc) # Only trusted validate_summary/save messages reach this branch.
            attempt.context['summary_failure']={'category':'protocol','message':attempt.error}
        elif stage=='classify':
            attempt.error=str(exc) # Only trusted parse_classification messages reach this branch.
            attempt.context['classification_failure']={'category':'refusal_unknown' if attempt.context.get('classification_refusal') else 'protocol','message':attempt.error}
        elif stage=='memory':
            from ..memory.diagnostics import memory_error
            from ..memory.violations import MemoryViolations
            if isinstance(exc,MemoryViolations):attempt.context['memory_violations']=exc.payload()
            attempt.error='Помилка пам’яті: '+memory_error(exc)+'. Оригінальну відповідь збережено; автоматичного повтору немає.'
        elif stage=='edit':
            from .editor_output import editor_failure
            failure=editor_failure(exc)
            attempt.context['editor_failure']=failure
            if context.fragments.get('edit_loop_run_id') and failure['category']!='publication':
                attempt.context['edit_loop_failure_origin']='model_response'
            attempt.error='Помилка Стиліста: '+failure['message']+'. Оригінальну відповідь збережено; автоматичного повтору немає.'
        elif stage=='character_extract':
            if terminal and terminal.refusal:  # a refusal in words is not a malformed answer: the run stops on it
                from ..characters.extract import EXTRACT_REFUSED
                attempt.error=EXTRACT_REFUSED
                attempt.context['extract_failure']={'category':'refusal_unknown','message':attempt.error}
            else:
                attempt.error=str(exc)  # Only trusted parse_extract/parse_places messages reach this branch.
                attempt.context['extract_failure']={'category':'protocol','message':attempt.error}
        elif stage=='memory_entities':
            if terminal and terminal.refusal:  # a refusal in words is not a malformed answer: the run stops on it
                from .entities_context import ENTITIES_REFUSED
                attempt.error=ENTITIES_REFUSED
                attempt.context['entities_failure']={'category':'refusal_unknown','message':attempt.error}
            else:
                attempt.error=str(exc)  # Only trusted parse_entity_response messages reach this branch.
                attempt.context['entities_failure']={'category':'protocol','message':attempt.error}
        elif stage=='place_setting':
            if terminal and terminal.refusal:  # a refusal in words is not a malformed answer
                from .setting_context import SETTING_REFUSED
                attempt.error=SETTING_REFUSED
                attempt.context['place_setting_failure']={'category':'refusal_unknown','message':attempt.error}
            else:
                from ..location_setting import SETTING_SCHEMA
                from .setting_context import SCENE_GONE, SETTING_FAILED
                # Only the known texts are shown; any other error could carry prose, so it gets a fixed message.
                attempt.error=str(exc) if str(exc) in {SETTING_SCHEMA,SCENE_GONE} else SETTING_FAILED
                attempt.context['place_setting_failure']={'category':'protocol','message':attempt.error}
        elif stage=='place_compare':
            from ..place_compare import COMPARE_SCHEMA
            from .compare_context import COMPARE_FAILED, COMPARE_GONE, COMPARE_REFUSED
            refused=bool(terminal and terminal.refusal)  # a refusal in words is not a malformed answer
            # Only the known texts are shown; any other error could carry prose, so it gets a fixed message.
            attempt.error=COMPARE_REFUSED if refused else str(exc) if str(exc) in {COMPARE_SCHEMA,COMPARE_GONE} else COMPARE_FAILED
            attempt.context['place_compare_failure']={'category':'refusal_unknown' if refused else 'protocol','message':attempt.error}
        elif stage=='literary':
            from .literary_output import FAILURE_MESSAGES
            category='refusal_unknown' if terminal and terminal.refusal else 'protocol'
            attempt.error=FAILURE_MESSAGES[category]
            attempt.context['literary_failure']={'category':category,'message':attempt.error}
        elif stage=='memory_facts':
            if terminal and terminal.refusal:  # a refusal in words is not a malformed answer: the run stops on it
                from .facts_context import FACTS_REFUSED
                attempt.error=FACTS_REFUSED
                attempt.context['memory_facts_failure']={'category':'refusal_unknown','message':attempt.error}
            else:
                attempt.error='Відповідь не відповідає схемі або правилам проходу сталих фактів; автоматичного збереження немає.'
                attempt.context['memory_facts_failure']={'category':'protocol','message':attempt.error}
        elif stage in FACT_CHECK_STAGES:
            refused=terminal and terminal.refusal  # a refusal in words is not a malformed answer: the run stops on it
            attempt.error=FACT_CHECK_REFUSED if refused else 'Відповідь перевірки фактів не є об’єктом JSON; автоматичного збереження немає.'
            attempt.context['fact_check_failure']={'category':'refusal_unknown' if refused else 'protocol','message':attempt.error}
        elif stage in AUDIT_STAGES:
            attempt.error=str(exc)+'. Висновку немає; автоматичного повтору немає.'  # trusted parse_audit message
            attempt.context['audit_failure']={'category':'protocol','message':attempt.error}
        elif stage in {'brief','prepare'}:
            from .planner_output import planner_failure
            failure=planner_failure(exc)
            attempt.context['planner_failure']=failure
            attempt.error='Помилка Драматурга: '+failure['message']+'. Оригінальну відповідь збережено; автоматичного повтору немає.'
        else:
            attempt.error='Результат не відповідає схемі або правилам збереження. Перегляньте частковий текст.'
        return repo.save_attempt(attempt)
