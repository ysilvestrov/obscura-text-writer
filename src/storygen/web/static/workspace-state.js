import {t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML} from './i18n.js';
import {draftVariant,outlineHead} from './draft-variant.js';
export const stages=[{mode:'plan',get label(){return t("m_3146141c9367")}},{mode:'brief',get label(){return t("m_5a2ec5eaf0a1")}},{mode:'draft',get label(){return t("m_e9d875d4120b")}},
  {mode:'review',get label(){return t("m_c2320838b6df")}},{mode:'prose',get label(){return t("m_9c685577453c")}},{mode:'memory',get label(){return t("m_aa1cfb48cc30")}}];
export function assertReadyDispatch(state,captured){
  if(state.scene?.id!==captured.sceneId||state.bufferEpoch!==captured.epoch||state.mode!==captured.mode||state.dirty||state.saving)
    throw new Error(t("m_8ce9184a0c6a"));
  if((state.workspaceRuns||[]).some(run=>['queued','running','pause_requested','cancellation_requested'].includes(run.state)))
    throw new Error(t("m_506ce9f6bdfa"));
}
// R-49 (WRITING-MODE-S09): a «Пишу сам» story offers no prose run; the server refuses one anyway (S05).
export function authorMode(state){return state?.view?.story?.writing_mode==='author'}
// R20-WORKSPACE-S13: a rewrite whose shown selection is not applied yet; «Редагувати» accepts it before the Stylist runs.
export function rewriteToAccept(state){
  const review=state.rewriteReview;
  return review?.open&&review.sceneId===state.scene?.id&&state.mode==='draft'&&!state.dirty&&state.bufferOrigin!=='history'?review:null;
}
export function primaryAction(state){
  const save=state.dirty?t("m_f83e2d5dbe77"):'';
  // SCENE-OUTLINE-S11: an outline is written in Ghost Mode; it is never edited or taken as prose (in any writing mode).
  // R20-WORKSPACE-ICONS: `label` is the full name (aria-label, title); `short` and `icon` are what the button shows; `saves`
  // marks the dot: performPrimary saves a dirty buffer before any action.
  const saves=!!state.dirty;
  if(state.mode==='draft'&&outlineHead(state))return {action:'ghost',icon:'ghost',saves,get label(){return t('outline.open_ghost')},get short(){return t('toolbar.short.ghost')}};
  if(authorMode(state)&&['plan','brief','draft'].includes(state.mode)){
    if(state.mode==='draft'&&state.scene?.heads.draft)return {action:'use_draft',icon:'file-check-2',saves,get label(){return t('workspace.take_as_prose')},get short(){return t('toolbar.short.use')}};
    return {action:'write',icon:'pencil',saves,get label(){return t('workspace.write_prose')},get short(){return t('toolbar.short.write')}};
  }
  const last=(state.view?.scenes||[]).at(-1)?.id===state.scene?.id;
  const definitions={plan:{mode:'stage',stage:'brief',target:'brief',icon:'clipboard-list',short:'toolbar.short.brief',get name(){return t("m_680822e95b88")},get label(){return t("m_ff65b517b118")}},
    brief:{mode:'stage',stage:'draft',target:'draft',icon:'sparkles',short:'toolbar.short.draft',get name(){return t("m_a94fb4b9179e")},get label(){return t("m_bd2f8a0a0fd1")}},
    draft:{mode:'edit_loop',target:'prose',icon:'file-pen-line',short:'toolbar.short.edit',get name(){return t("m_b1062b0054e5")},get label(){return t("m_71957284c5de")}},
    review:{action:'accept',icon:'check-check',short:'toolbar.short.accept',get label(){return t("m_ae6ae32555fd")}},
    prose:{mode:'stage',stage:'memory',target:'memory',icon:'brain',short:'toolbar.short.memory',get name(){return t("m_d84ffc519180")},get label(){return t("m_a87ddd66760f")}},
    memory:last?{action:'next',icon:'book-up-2',short:'toolbar.short.publish',get label(){return t("m_0471f5c4220f")}}
      :{action:'next',icon:'arrow-right',short:'toolbar.short.next',get label(){return t("m_58a98c56a879")}}};
  const definition=definitions[state.mode];
  const result={...definition};
  if(definition){const key=definition.short;Object.defineProperty(result,'short',{get(){return t(key)},enumerable:true});result.saves=saves;}
  // R20-WORKSPACE: the repeat on the draft tab is a short «Редагувати».
  if(state.mode==='draft'&&state.scene?.heads.prose)result.label=state.dirty?t("m_71957284c5de"):t('workspace.edit_again');
  else if(result.target&&state.scene?.heads[result.target]){result.label=save+(state.dirty?t("m_7375d1ec2b7c"):t("m_0a68d6b25fce"))+t("m_85718479f450")+result.name;result.icon='refresh-cw'}
  if(result.mode==='edit_loop'&&rewriteToAccept(state)){result.label=t('workspace.accept_and_edit');result.accepts=true}
  // SCENE-OUTLINE-S01: «Конспект» chosen in the menu button of the brief step.
  if(state.mode==='brief'&&draftVariant(state.scene?.id)==='outline'){result.draft_variant='outline';Object.defineProperty(result,'short',{get(){return t('toolbar.short.outline')},enumerable:true});
    // like the prose label: a scene that already has a draft gets a new version, the old one stays in history
    result.label=state.scene?.heads.draft?save+(state.dirty?t("m_7375d1ec2b7c"):t("m_0a68d6b25fce"))+t("m_85718479f450")+t('outline.name'):t('outline.save_and_write')}
  return result;
}
export async function performPrimary({state,save,run,show,accept,next,useDraft,ghost,acceptRewrite,bufferVersion}){
  const proposal=primaryAction(state).accepts?rewriteToAccept(state):null;
  if(state.assistedReview&&!proposal)throw new Error(t('rewrite.resolve_first'));
  if(!state.scene||state.saving)throw new Error(t("m_4b79b55b4d28"));
  if(state.bufferOrigin==='history'||state.mode==='blueprint')throw new Error(t("m_2efd60917761"));
  const captured={id:state.scene.id,mode:state.mode,epoch:state.bufferEpoch};
  // SCENE-OUTLINE-S11: a save over an outline stays an outline, but the refreshed head ref arrives later; decide before saving.
  const ghostFirst=primaryAction(state).action==='ghost';
  if(state.dirty)await save();
  if(state.dirty||state.saving||state.scene?.id!==captured.id||state.mode!==captured.mode||state.bufferEpoch!==captured.epoch)
    throw new Error(t("m_99828af8cba1"));
  if(state.mode==='brief'&&state.pendingBrief)throw new Error(t('brief.accept_first'));
  const action=ghostFirst?{action:'ghost'}:primaryAction(state);
  if(action.action==='accept'){await accept();return;}
  if(action.action==='next'){await next();return;}
  if(action.action==='write'){await show('prose');return;}
  if(action.action==='use_draft'){await useDraft();return;}
  if(action.action==='ghost'){await ghost();return;}
  if(!action.mode)throw new Error(t("m_a506e2217d64"));
  if(action.mode==='edit_loop'){
    action.editor_source_head='draft';action.editor_source_version_id=state.scene.heads.draft;
    if(proposal){
      if(!proposal.ready)throw new Error(proposal.reason);
      const accepted=await acceptRewrite();
      if(!accepted)return;  // the panel has shown why
      if(state.dirty||state.saving||state.scene?.id!==captured.id||state.mode!==captured.mode||state.bufferOrigin==='history'||rewriteToAccept(state))throw new Error(t("m_99828af8cba1"));
      // The paid run edits the version of this very decision, never a draft another tab saved since.
      if(state.scene.heads.draft!==accepted||bufferVersion()!==accepted)throw new Error(t('workspace.draft_changed_after_accept'));
      action.editor_source_version_id=accepted;
    }
  }
  await run(action);
}
