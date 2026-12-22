// Ghost Mode (#55): rewrite the current AI draft from memory, block by block.
// At any moment the author either reads the AI block (before typing, or while holding Tab / the Peek button) or writes.
import {t,msg,uiText,uiAttr,diagnostic} from './i18n.js';
import {api,json,notice} from './api.js';
import {state,refresh} from './editor.js';
import {liveScene} from './workspace-status.js';
import {confirmDialog} from './dialogs.js';
import {createTextEditor} from './text-editor.js';
import {invokeWorkspaceCommand,registerWorkspaceCommand} from './workspace-commands.js';
import {outlineHead} from './draft-variant.js';
import * as model from './ghost-session.js';
import {captureState,choseOther,refusalReason} from './action-refusal.js';
import {startGhostLink,ghostLinkRefusal,clearGhostLink,sameDraftBuffer} from './ghost-link.js';

const start=document.querySelector('#workspace-ghost'),entry=document.querySelector('#ghost-entry'),root=document.querySelector('#ghost-mode');
const storage=(()=>{try{return globalThis.localStorage;}catch{return null;}})();

if(start&&entry&&root){
  const el=(tag,className,render)=>{const n=document.createElement(tag);if(className)n.className=className;if(render)uiText(n,'textContent',render);return n;};
  const btn=(render,onclick,className='secondary')=>{const b=el('button',className,render);b.type='button';b.onclick=onclick;return b;};

  // The entry: an icon on the stage toolbar (GHOST-REWRITE, R20-WORKSPACE-ICONS).
  // WORKSPACE-TRANSITION §2 п. 2: the entry stands from the start of the load (visible), inert until the draft is in (active).
  const visible=()=>state.mode==='draft'&&state.bufferOrigin!=='history'&&!!state.scene?.heads?.draft;
  const active=()=>visible()&&!['loading','failed'].includes(state.bufferOrigin);
  // The history loader fills workspaceMaterials after a scene switch: until then the ref is of the previous scene.
  const headDraft=()=>{const ref=state.workspaceMaterials?.draft;return ref&&ref.id===liveScene(state.scene,state.view?.scenes)?.heads?.draft?ref:null;};
  const resumable=()=>!!(state.scene&&model.findSession(storage,state.scene.id));
  const name=()=>t(resumable()?'ghost.toolbar_resume':'ghost.toolbar_start');
  const entryStats=el('p','muted ghost-entry-stats');
  entry.append(entryStats);
  start.onclick=()=>void open();
  function syncEntry(){
    const ref=headDraft();
    // SCENE-OUTLINE-S11: over an outline head Ghost Mode is the primary action itself.
    start.hidden=!visible()||outlineHead(state);
    start.disabled=!active()||state.dirty||state.saving||!!(ref&&!ref.complete);
    uiAttr(start,'aria-label',name);
    uiAttr(start,'title',()=>state.dirty?`${name()}\n${t('ghost.save_first')}`:name());
    // Under the text only the statistics of a rewritten head remain.
    entry.hidden=!visible()||!ref?.ghost_rewrite;
    uiText(entryStats,'textContent',()=>model.ghostStatsText(ref?.ghost_rewrite,t));
  }
  for(const event of ['editor-state-changed','scene-selected','story-refreshed','workspace-statistics'])document.addEventListener(event,syncEntry);

  // The full-screen mode.
  root.className='ghost-mode';root.setAttribute('role','dialog');root.setAttribute('aria-modal','true');root.tabIndex=-1;
  const title=el('h2',null,()=>t('ghost.title'));uiAttr(root,'aria-label',()=>t('ghost.title'));
  const progress=el('p','ghost-progress');progress.setAttribute('aria-live','polite');
  const changed=el('p','ghost-warning',()=>t('ghost.draft_changed'));
  const hint=el('p','muted ghost-hint',()=>t('ghost.hint'));
  const aiBox=el('section','ghost-ai');
  const aiLabel=el('h3',null,()=>t('ghost.ai_block'));
  const separatorNote=el('p','ghost-separator',()=>t('ghost.separator'));
  const skippedNote=el('p','ghost-skipped',()=>t('ghost.skipped_note'));
  const removedNote=el('p','ghost-removed',()=>t('ghost.separator_removed_note'));
  const authorBox=el('section','ghost-author');
  const authorLabel=el('h3',null,()=>t('ghost.your_text'));
  const aiHosts=el('div','ghost-ai-hosts'),authorHosts=el('div','ghost-author-hosts');
  aiBox.append(aiLabel,aiHosts);authorBox.append(authorLabel,authorHosts);
  const peekButton=btn(()=>t('ghost.peek'),null,'secondary ghost-peek');
  const back=btn(()=>t('ghost.back'),()=>move(-1));
  const next=btn(()=>t('ghost.next'),()=>move(1));
  const skipButton=btn(()=>t('ghost.skip'),()=>toggleSkip());
  const separatorButton=btn(()=>t('ghost.remove_separator'),()=>toggleSeparator(),'secondary ghost-separator-toggle');
  const save=btn(()=>t('ghost.save'),()=>void submit(),'ghost-save');
  const cancel=btn(()=>t('ghost.cancel'),()=>void close(true));
  const nav=el('div','actions ghost-nav');nav.append(back,peekButton,skipButton,separatorButton,next);
  const finish=el('div','actions ghost-finish');finish.append(save,cancel);
  const header=el('header','ghost-header');header.append(title,progress);
  root.append(header,changed,hint,aiBox,separatorNote,removedNote,skippedNote,authorBox,nav,finish);

  let session=null,busy=false,peekSince=0;
  const aiEditors=new Map(),authorEditors=new Map();
  const block=()=>session?.blocks[session.index];

  function editorFor(map,host,index,text,readOnly){
    if(!map.has(index)){
      const area=document.createElement('textarea');area.hidden=true;
      const wrap=el('div','ghost-editor');wrap.dataset.index=String(index);wrap.append(area);host.append(wrap);
      const editor=createTextEditor(area);
      editor.write(text,{material:'draft',content_format:readOnly?session.format:session.blocks[index].format||session.format});
      editor.readOnly(readOnly);
      if(!readOnly){
        editor.placeholder(t('ghost.placeholder'));
        editor.onInput(()=>{if(index!==session?.index)return;const snap=editor.snapshot();if(model.input(session,snap.source,snap.content_format))persist();render();});
      }
      map.set(index,{editor,wrap});
    }
    return map.get(index);
  }

  const persist=()=>model.saveSession(storage,session);

  function render(){
    if(!session)return;
    const current=block(),index=session.index,count=session.blocks.length;
    uiText(progress,'textContent',()=>t('ghost.progress',{p0:index+1,p1:count,p2:model.writtenCount(session),p3:model.skippedCount(session)}));
    changed.hidden=state.scene?.heads?.draft===session.draftId;
    const text=current.kind==='text',peeking=current.state==='peek',reading=current.state==='reading',skipped=current.state==='skipped';
    for(const [i,{wrap}] of aiEditors)wrap.hidden=i!==index;
    for(const [i,{wrap}] of authorEditors)wrap.hidden=i!==index;
    const removed=current.state==='removed';
    separatorNote.hidden=text||removed;removedNote.hidden=!removed;skippedNote.hidden=!skipped;
    // The AI block is visible before typing and during a peek; the author's text never at the same time.
    aiBox.hidden=!text||!(reading||peeking);aiBox.setAttribute('aria-hidden',String(aiBox.hidden));
    authorBox.hidden=!text||skipped||peeking;
    if(text){
      editorFor(aiEditors,aiHosts,index,current.source,true);
      const author=editorFor(authorEditors,authorHosts,index,current.text,false);
      author.editor.readOnly(peeking||busy);
    }
    root.classList.toggle('peeking',peeking);
    peekButton.disabled=!text||current.state!=='writing'&&!peeking;
    peekButton.setAttribute('aria-pressed',String(peeking));
    back.disabled=peeking||index===0;next.disabled=peeking||index===count-1;
    skipButton.hidden=!text;skipButton.disabled=peeking;
    uiText(skipButton,'textContent',()=>t(skipped?'ghost.unskip':'ghost.skip'));
    separatorButton.hidden=text;
    uiText(separatorButton,'textContent',()=>t(removed?'ghost.restore_separator':'ghost.remove_separator'));
    save.disabled=busy||peeking||!model.canSave(session);
    cancel.disabled=busy;
  }

  // A block without an author field (separator, skipped) keeps focus on the mode, so Ctrl+Enter and the other keys still reach it.
  function focusAuthor(){
    const current=block();
    if(current?.kind==='text'&&['writing','reading'].includes(current.state))authorEditors.get(session.index)?.editor.focus();
    else if(!root.contains(document.activeElement)||document.activeElement.disabled||document.activeElement.closest('[hidden]'))root.focus({preventScroll:true});
  }

  function move(delta){if(!session||!model.go(session,delta))return;persist();render();focusAuthor();}
  function toggleSeparator(){if(!session)return;if(!model.removeSeparator(session))model.restoreSeparator(session);persist();render();}
  function toggleSkip(){if(!session)return;const current=block();if(current.state==='skipped')model.unskip(session);else model.skip(session);persist();render();if(current.state!=='skipped')focusAuthor();}

  function peekOn(){
    if(!session||!model.peekStart(session))return false;
    peekSince=performance.now();root.focus({preventScroll:true});render();return true;
  }
  function peekOff(){
    if(!session||block()?.state!=='peek')return;
    model.peekEnd(session,performance.now()-peekSince);persist();render();focusAuthor();
  }

  root.addEventListener('keydown',event=>{
    if(!session)return;
    const current=block();
    if(current?.state==='peek'){
      // Nothing edits the text while the AI block is visible.
      event.preventDefault();event.stopPropagation();return;
    }
    if(event.key==='Tab'&&!event.ctrlKey&&!event.altKey&&!event.metaKey&&authorHosts.contains(event.target)){
      event.preventDefault();event.stopPropagation();
      if(!event.repeat&&!event.isComposing)peekOn();
      return;
    }
    // Ctrl+Enter: the next block; on the last one it saves, like «Зберегти як чернетку» (nothing happens while saving is unavailable).
    if(event.key==='Enter'&&(event.ctrlKey||event.metaKey)){
      event.preventDefault();event.stopPropagation();
      if(event.repeat)return;
      if(session.index===session.blocks.length-1)void submit();else move(1);
      return;
    }
    if(event.key==='Escape'&&authorHosts.contains(event.target)){event.preventDefault();event.stopPropagation();root.focus({preventScroll:true});}
  },true);
  // Peek ends on releasing the key that started it: Tab in the field, or Space/Enter held on the Peek button (focus moves to the mode).
  root.addEventListener('keyup',event=>{if(['Tab',' ','Enter'].includes(event.key))peekOff();},true);
  globalThis.addEventListener?.('blur',peekOff);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)peekOff();});
  peekButton.addEventListener('pointerdown',event=>{event.preventDefault();if(peekOn())try{peekButton.setPointerCapture(event.pointerId);}catch{}});
  for(const type of ['pointerup','pointercancel','pointerleave'])peekButton.addEventListener(type,peekOff);
  peekButton.addEventListener('keydown',event=>{if((event.key===' '||event.key==='Enter')&&!event.repeat){event.preventDefault();peekOn();}});

  // Pasting and dropping into the author's text are blocked; the AI text cannot be copied.
  for(const type of ['paste','drop'])authorHosts.addEventListener(type,event=>{
    event.preventDefault();event.stopPropagation();
    if(session){model.blockPasted(session);persist();}
    notice(t('ghost.paste_blocked'),'error');
  },true);
  for(const type of ['copy','cut','dragstart'])aiHosts.addEventListener(type,event=>{event.preventDefault();event.stopPropagation();},true);

  // SCENE-OUTLINE-S11: «Відкрити Ghost Mode», the primary action over an outline head.
  registerWorkspaceCommand('open-ghost',()=>open());
  async function open(){
    if(!active()||state.dirty||state.saving)return;
    const scene=state.scene,captured=captureState(state);
    // The newest known head: the buffer may still hold the previous draft while a newer one loads.
    const head=()=>liveScene(state.scene,state.view?.scenes)?.heads?.draft,source=head();
    try{
      const resumeId=model.findSession(storage,scene.id);
      const draftId=resumeId||source;
      const material=await api('/api/versions/'+draftId);
      // The author may have moved to another scene or started editing while the version loaded.
      // Their own newer choice, even back to this draft, drops this request in silence; any other change is named.
      if(choseOther(state,captured))return;
      const reason=refusalReason(state,captured,{fields:['sceneId','mode'],changed:!sameDraftBuffer(scene.id,state)||head()!==source});
      if(reason){notice(msg(reason),'warning');return}
      if(!material.version.complete||material.version.kind!=='draft')throw new Error(t('ghost.invalid_source'));
      session=(resumeId&&model.loadSession(storage,scene.id,resumeId))||model.createSession({sceneId:scene.id,draftId,format:material.version.content_format,text:material.text,minChars:material.version.draft_form==='outline'?0:undefined});
      if(!session.blocks.some(b=>b.kind==='text'))throw new Error(t('ghost.empty_draft'));
      persist();
      aiEditors.clear();authorEditors.clear();aiHosts.replaceChildren();authorHosts.replaceChildren();
      root.hidden=false;document.body.classList.add('ghost-open');
      render();focusAuthor();
    }catch(error){
      // A broken resume never leaves the full-screen layer up without a session.
      if(session)model.dropSession(storage,session.sceneId,session.draftId);
      session=null;root.hidden=true;document.body.classList.remove('ghost-open');
      aiHosts.replaceChildren();authorHosts.replaceChildren();aiEditors.clear();authorEditors.clear();
      notice(diagnostic(error.message),'error');syncEntry();
    }
  }

  async function close(ask){
    if(!session||busy)return;
    if(ask&&model.hasWork(session)&&!await confirmDialog(t('ghost.cancel_confirm'),{accept:t('ghost.cancel_accept'),cancel:t('ghost.cancel_keep')}))return;
    if(ask)model.dropSession(storage,session.sceneId,session.draftId);
    session=null;root.hidden=true;document.body.classList.remove('ghost-open');
    aiHosts.replaceChildren();authorHosts.replaceChildren();aiEditors.clear();authorEditors.clear();
    syncEntry();
  }

  async function submit(){
    if(!session||busy||!model.canSave(session))return;
    const skipped=model.skippedCount(session);
    if(skipped&&!await confirmDialog(t('ghost.skipped_confirm',{p0:skipped})))return;
    busy=true;render();
    const captured=session;
    try{
      const scene=state.view?.scenes?.find(item=>item.id===captured.sceneId)||state.scene;
      const result=await api(`/api/scenes/${captured.sceneId}/ghost-rewrite`,json('POST',{source_draft_id:captured.draftId,text:model.resultText(captured),
        content_format:model.resultFormat(captured),expected_revision:scene.revision,client_stats:model.clientStats(captured)}));
      model.dropSession(storage,captured.sceneId,captured.draftId);
      busy=false;await close(false);
      notice(model.ghostStatsText(result.version.ghost_rewrite,t));
      await refresh();
      if(state.scene?.id===captured.sceneId&&!state.dirty)await invokeWorkspaceCommand('show','draft');
    }catch(error){busy=false;notice(diagnostic(error.message),'error');try{await refresh();}catch{}render();}
  }

  globalThis.addEventListener?.('beforeunload',event=>{if(session&&model.hasWork(session)){persist();event.preventDefault();event.returnValue='';}});
  syncEntry();

  // MCP-BRIDGE-S23/S24: a link from the chat opens the mode once the draft tab of its scene is loaded, as the button would.
  const link=startGhostLink();
  if(link){
    clearGhostLink();
    let opened=false;
    const stop=()=>{for(const event of ['editor-state-changed','story-refreshed'])document.removeEventListener(event,waitForDraft);};
    const waitForDraft=()=>{
      // The page opens the scene of the address when the book has it; another scene first, or none, means it has not.
      if(state.scene?.id===link.sceneId)opened=true;
      else if(state.scene||state.view&&!state.view.scenes.length){
        stop();
        if(!opened&&!state.view?.scenes?.some(scene=>scene.id===link.sceneId))notice(t('ghost.link_refused',{p0:t('ghost.link_no_scene')}),'error');
        return;
      }
      if(state.scene?.id!==link.sceneId||state.mode!=='draft'||state.saving||state.loading||state.loadFailed)return;
      stop();
      const headDraft=state.scene.heads?.draft||null;
      const reason=ghostLinkRefusal({hasDraft:!!headDraft,history:state.bufferOrigin==='history',dirty:state.dirty,saving:state.saving,
        headDraft,expectedDraftId:link.draftId,resumeDraftId:model.findSession(storage,state.scene.id)});
      if(reason)notice(t('ghost.link_refused',{p0:t('ghost.link_'+reason)}),'error');
      else void open();
    };
    for(const event of ['editor-state-changed','story-refreshed'])document.addEventListener(event,waitForDraft);
  }
}
