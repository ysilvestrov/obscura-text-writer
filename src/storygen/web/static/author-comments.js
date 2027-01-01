import {t,uiText,uiAttr,diagnostic} from './i18n.js';
import {notePayload,notesFingerprint,instructionLimit} from './comment-state.js';
import {state,textEditor,registerAuthorComments} from './editor.js';
import {api,notice} from './api.js';
import {draftCaret} from './draft-caret.js';

export function mountAuthorComments({host,state,editor,api,notice,document}){
  const node=(tag,key)=>{const element=document.createElement(tag);if(key)uiText(element,'textContent',()=>t(key));return element;};
  const label=node('label','comments.general');label.htmlFor='author-general';
  const general=node('textarea');general.id='author-general';general.rows=3;uiAttr(general,'placeholder',()=>t('comments.general_placeholder'));
  const help=node('p','comments.save_help');help.className='muted';
  const status=node('p');status.setAttribute('role','status');
  const details=node('details'),summary=node('summary','comments.fragments'),list=node('div');details.append(summary,list);
  host.append(label,general,help,status,details);
  const popup=node('section');popup.id='author-comment-popover';popup.setAttribute('popover','manual');popup.setAttribute('role','dialog');popup.setAttribute('aria-labelledby','author-comment-title');
  const title=node('h3','comments.fragment');title.id='author-comment-title';
  const quote=node('blockquote');quote.setAttribute('aria-live','polite');const inputLabel=node('label','comments.instruction');inputLabel.htmlFor='author-comment-input';
  const input=node('textarea');input.id='author-comment-input';input.rows=4;
  const error=node('p');error.setAttribute('role','alert');
  const actions=node('div');actions.className='actions';
  const save=node('button','comments.save'),cancel=node('button','comments.cancel');
  // Both remove the comment; the reason goes with the next save of the draft.
  const closing=(reason,icon)=>{
    const button=node('button'),mark=node('span'),name=()=>t('comments.close_'+reason);
    button.className='secondary icon-button comment-close';mark.className='icon icon-'+icon;mark.setAttribute('aria-hidden','true');button.append(mark);
    uiAttr(button,'aria-label',name);uiAttr(button,'title',name);button.onclick=()=>removeAs(reason);return button;
  };
  const closers=[closing('invalid','x'),closing('fixed','check')],closeHelp=node('p','comments.close_help');closeHelp.className='comment-close-help';
  for(const button of [save,cancel,...closers])button.type='button';cancel.className='secondary';
  const pair=node('span');pair.className='comment-closers';pair.append(...closers);
  // COMMENT-NAVIGATION: to the neighbour in text order; the window stays open.
  const moving=(step,name,icon)=>{
    const button=node('button'),mark=node('span');
    button.type='button';button.className='secondary icon-button comment-move';mark.className='icon icon-'+icon;mark.setAttribute('aria-hidden','true');button.append(mark);
    uiAttr(button,'aria-label',()=>t(name));uiAttr(button,'title',()=>t(name));button.onclick=()=>move(step);return button;
  };
  const back=moving(-1,'comments.previous','arrow-left'),forth=moving(1,'comments.next','arrow-right');
  const movers=node('span');movers.className='comment-closers comment-movers';movers.append(back,forth);
  actions.append(save,cancel,pair,movers);popup.append(title,quote,inputLabel,input,error,actions,closeHelp,node('p','comments.save_help'));document.body.append(popup);
  let context=null,loading=false,ready=false,locked=false,epoch=0,revision=0,baseline='',lastWorking='',instructions=new Map(),mutating=false;
  // `stored`: the comments the server has; `closed`: why the author removed some of them since.
  let stored=new Set(),closed=new Map();
  let popupId=null,candidate=null,popupChanged=false,popupOriginal='';
  // After a move: where the bottom edge belongs, and where the last move could put it.
  let home=null;
  // WORKSPACE-TRANSITION §2 п. 2: the frame stands from the start of the load (visible), empty and inert until the draft is in (active).
  const visible=()=>state.mode==='draft'&&state.bufferOrigin!=='history'&&!!state.scene;
  const active=()=>visible()&&!['loading','failed'].includes(state.bufferOrigin);
  const key=()=>state.scene?.id+':'+(editor.identity().version_id||'-');
  const capturePayload=()=>notePayload(general.value,instructions,editor.captureComments());
  function dirty(){return ready&&(editor.isDirty()||notesFingerprint(capturePayload())!==baseline||popupChanged);}
  function changed(){
    if(mutating||!active()||!ready)return;
    const fingerprint=notesFingerprint(capturePayload())+(popupChanged?'\n'+input.value:'');
    if(fingerprint!==lastWorking)state.bufferEpoch++;
    lastWorking=fingerprint;state.dirty=dirty();
    uiText(document.querySelector('#save-state'),'textContent',()=>t(state.dirty?'m_ee929a68273c':'m_4fc1598084c2'));
    document.dispatchEvent(new CustomEvent('editor-state-changed'));render();
  }
  // The focus returns to the text only from an open popover: a load that starts must not take it off the tab list.
  function close(){
    const wasOpen=popup.matches(':popover-open');if(wasOpen)popup.hidePopover();
    popupChanged=false;popupId=null;candidate=null;if(wasOpen)editor.focus();
  }
  function controls(){
    host.hidden=!visible();host.inert=!active();general.disabled=loading||locked||!ready;
    for(const button of [save,...closers])button.disabled=locked||loading;
    back.disabled=locked||loading||!neighbour(-1);forth.disabled=locked||loading||!neighbour(1);
    if(active()&&(loading||locked))document.querySelector('#save-text').disabled=true;
  }
  function neighbour(step){
    if(!ready||!popupId||candidate)return null;
    const ids=capturePayload().comments.map(comment=>comment.id),at=ids.indexOf(popupId);
    return at<0?null:ids[at+step]||null;
  }
  function render(){
    controls();list.replaceChildren();if(!active()||!ready)return;
    const payload=capturePayload();details.hidden=!payload.comments.length;
    const pending=payload.comments.filter(comment=>comment.anchor.state==='needs_review').length;
    uiText(status,'textContent',()=>pending?t('comments.pending_count',{p0:pending}):state.dirty?t('comments.unsaved'):t('comments.saved'));
    if(pending)details.open=true;
    for(const comment of payload.comments){
      const row=node('div');row.className='author-comment-row';
      const excerpt=node('p');excerpt.textContent=comment.anchor.display_quote;
      const instruction=node('p');instruction.textContent=comment.instruction;
      const edit=node('button','comments.edit');edit.type='button';edit.className='secondary';edit.disabled=locked;edit.onclick=()=>open(comment.id);
      row.append(excerpt,instruction,edit);
      if(comment.anchor.state==='needs_review'){
        row.append(node('p','comments.needs_reattachment'));
        const attach=node('button','comments.reattach');attach.type='button';attach.className='secondary';attach.disabled=locked||!editor.canComment().allowed;
        attach.onclick=()=>{
          try{const value=editor.prepareComment(comment.id);mutating=true;editor.upsertComment(value);mutating=false;changed();}
          catch(reason){mutating=false;notice(diagnostic(reason.message),'error');}
        };row.append(attach);
      }
      list.append(row);
    }
  }
  function show(text,instruction){quote.textContent=text;input.value=popupOriginal=instruction;popupChanged=false;uiText(error,'textContent',()=>'');}
  function open(id=null){
    if(!ready||loading||locked||!active())return;
    if(id&&!instructions.has(id))return;
    try{
      popupId=id||crypto.randomUUID();candidate=id?null:editor.prepareComment(popupId);
      if(id)editor.selectComment(id);
      show(id?editor.commentQuote(id):candidate.origin.anchor.display_quote,id?instructions.get(id)||'':'');
      for(const part of [...closers,closeHelp,movers])part.hidden=!id;
      home=null;controls();
      const selection=window.getSelection();popup.anchorRect=selection?.rangeCount?selection.getRangeAt(0).getBoundingClientRect():host.getBoundingClientRect();
      popup.style.width=popup.style.height='';popup.showPopover();positionPopup();input.focus();
    }catch(reason){notice(diagnostic(reason.message),'error');}
  }
  popup.addEventListener('toggle',event=>{if(event.newState==='closed'){popupChanged=false;popupId=null;candidate=null;changed();}});
  document.addEventListener('pointerdown',event=>{
    if(popup.matches(':popover-open')&&!popup.contains(event.target)&&!event.target.closest?.('[data-ui-locale]')){close();changed();}
  },true);
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&popup.matches(':popover-open')){event.preventDefault();close();changed();}
  },true);
  // The window grows with the text; the author resizes it by its corner (CSS `resize` writes the size into its style).
  const EDGE=16,GAP=8;
  let popupWidth=0;
  function fitInput(){
    const scrolled=input.scrollTop;
    input.style.flex='none';input.style.height='auto';
    const height=input.scrollHeight+input.offsetHeight-input.clientHeight;
    input.style.flex='';input.style.height=height+'px';input.scrollTop=scrolled;
    popupWidth=popup.offsetWidth;
  }
  // `anchored`: next to the selection; otherwise the window stays and moves only as far as the screen edge pushes it.
  // `bottom`: the edge to keep instead of the top one, so that the row of buttons does not move.
  function placePopup(anchored,bottom=null){
    if(!popup.matches(':popover-open'))return;
    // The visible part of the page: the keyboard and a pinch make it smaller and shift it.
    const view=window.visualViewport,width=view?.width||window.innerWidth,height=view?.height||window.innerHeight;
    const minLeft=(view?.offsetLeft||0)+EDGE,minTop=(view?.offsetTop||0)+EDGE,maxRight=minLeft+width-2*EDGE,maxBottom=minTop+height-2*EDGE;
    popup.style.minWidth=Math.min(280,width-2*EDGE)+'px';popup.style.minHeight=Math.min(320,height-2*EDGE)+'px';
    if(anchored||!popup.style.width)popup.style.maxWidth=width-2*EDGE+'px';
    if(anchored||!popup.style.height)popup.style.maxHeight=height-2*EDGE+'px';
    fitInput();
    const box=popup.getBoundingClientRect(),rect=popup.anchorRect,below=rect.bottom+8;
    const wanted=bottom!==null?bottom-box.height:!anchored?box.top:below+box.height<=maxBottom?below:rect.top-box.height-8;
    const left=Math.max(minLeft,Math.min(anchored?rect.left:box.left,maxRight-box.width)),top=Math.max(minTop,Math.min(wanted,maxBottom-box.height));
    popup.style.left=left+'px';popup.style.top=top+'px';
    // The corner cannot be pulled past the edge, so nothing has to move under the pointer.
    popup.style.maxWidth=maxRight-left+'px';popup.style.maxHeight=maxBottom-top+'px';
  }
  const positionPopup=()=>placePopup(true);
  // Only the width rewraps the text; the height is what fitInput itself changes.
  new ResizeObserver(()=>{if(popup.matches(':popover-open')&&popup.offsetWidth!==popupWidth)fitInput();}).observe(popup);
  // Shows the fragment of a comment in the larger free strip, over the window or under it.
  function reveal(id){
    const marks=[...document.querySelectorAll('.ProseMirror [data-comment-id]')].filter(mark=>mark.dataset.commentId===id);
    if(!marks.length)return;
    const view=window.visualViewport,top=(view?.offsetTop||0)+(document.querySelector('.workspace-sticky')?.offsetHeight||0),bottom=(view?.offsetTop||0)+(view?.height||window.innerHeight);
    const box=popup.getBoundingClientRect(),strip=box.top-top>bottom-box.bottom?[top+GAP,box.top-GAP]:[box.bottom+GAP,bottom-GAP],room=strip[1]-strip[0];
    const place=()=>({top:marks[0].getBoundingClientRect().top,bottom:marks.at(-1).getBoundingClientRect().bottom});
    const {top:from,bottom:to}=place(),narrow=room<marks[0].getClientRects()[0].height;
    // Into view in every box first; of a fragment taller than the strip the author sees the beginning.
    marks[0].scrollIntoView({block:!narrow&&to-from>room?'start':'center',behavior:'instant'});
    if(narrow)return;
    const page=document.scrollingElement,scrollers=[];
    for(let element=marks[0].parentElement;element&&element!==page&&element!==document.body;element=element.parentElement)
      if(/auto|scroll/.test(window.getComputedStyle(element).overflowY)&&element.scrollHeight>element.clientHeight)scrollers.unshift(element);
    // The outer ones first: they carry the draft with them; an inner one must not push the fragment (a tall one: its start) out of its own box.
    for(const scroller of [page,...scrollers]){
      const at=place(),height=at.bottom-at.top;
      let by=at.top-(strip[0]+Math.max(0,(room-height)/2));
      if(scroller!==page){const edge=scroller.getBoundingClientRect();by=Math.min(at.top-edge.top-GAP,Math.max(at.top+Math.min(height,room)-edge.bottom+GAP,by));}
      scroller.scrollTop+=by;
    }
  }
  // After a move the window has left the fragment it was opened at.
  function resized(){if(home){placePopup(false);reveal(popupId);}else positionPopup();}
  window.visualViewport?.addEventListener('resize',resized);
  window.visualViewport?.addEventListener('scroll',()=>placePopup(false));
  window.addEventListener('resize',resized);
  input.oninput=()=>{popupChanged=input.value!==popupOriginal;placePopup(false);changed();};
  // Puts what is typed into the working notes; false: it does not fit, and the window says why.
  function apply(){
    if(!input.value.trim()||[...input.value].length>8000){uiText(error,'textContent',()=>t('comments.limit_instruction'));return false;}
    const old=instructions.get(popupId);
    try{
      mutating=true;instructions.set(popupId,input.value);
      if(candidate)editor.upsertComment(candidate);
      const issue=instructionLimit(capturePayload());if(issue)throw new Error(t(issue));
      mutating=false;return true;
    }catch(reason){
      if(old===undefined){instructions.delete(popupId);if(candidate)editor.removeComment(popupId);}else instructions.set(popupId,old);
      mutating=false;error.textContent=diagnostic(reason.message);return false;
    }
  }
  save.onclick=()=>{if(popupId&&!locked&&apply()){close();changed();}};
  function move(step){
    const id=neighbour(step);
    if(!id||locked||loading||popupChanged&&!apply())return;
    const edge=popup.getBoundingClientRect().bottom,bottom=home&&Math.abs(edge-home.placed)<1?home.bottom:edge;
    popupId=id;editor.selectComment(id);show(editor.commentQuote(id),instructions.get(id)||'');
    placePopup(false,bottom);home={bottom,placed:popup.getBoundingClientRect().bottom};
    changed();reveal(id);
    const [pressed,other]=step<0?[back,forth]:[forth,back];(pressed.disabled?other:pressed).focus({preventScroll:true});
  }
  cancel.onclick=()=>{close();changed();};
  function removeAs(reason){if(!popupId||locked)return;if(stored.has(popupId))closed.set(popupId,reason);mutating=true;instructions.delete(popupId);editor.removeComment(popupId);mutating=false;close();changed();}
  general.oninput=changed;
  // ProseMirror handleClick runs during mouseup; open after native light-dismiss.
  editor.setCommentHandlers({onCreate:()=>open(),onClick:id=>setTimeout(()=>open(id),0),onChange:()=>{if(!mutating)changed();}});
  editor.onTransaction(()=>{if(ready&&!loading&&!locked)render();});
  // Nothing of the previous scene stays in the frame: neither the notes nor the list of its fragments.
  function clear(){instructions=new Map();stored=new Set();closed=new Map();general.value='';list.replaceChildren();details.hidden=true;}
  async function load(){
    const captured=key(),requestEpoch=++epoch;context=captured;loading=true;ready=false;clear();
    // S06: a locked editor cannot keep the focus, so the caret waits for the comments. An open comment counts as the text.
    if(editor.hasFocus()||popup.contains(document.activeElement))draftCaret.hold();
    draftCaret.take();close();
    editor.readOnly(true);controls();uiText(status,'textContent',()=>t('comments.loading'));
    try{
      const data=await api(`/api/scenes/${state.scene.id}/comments`);
      if(requestEpoch!==epoch||!active()||captured!==key())return;
      if(data.source_version_id!==editor.identity().version_id&&!(data.source_version_id===null&&!editor.identity().version_id))throw new Error(t('comments.source_changed'));
      revision=data.expected_comments_revision;general.value=data.comment_set?.general||'';
      instructions=new Map((data.comment_set?.comments||[]).map(comment=>[comment.id,comment.instruction]));
      stored=new Set(instructions.keys());
      editor.setComments(data.comment_set);
      baseline=notesFingerprint(capturePayload());lastWorking=baseline;ready=true;
    }catch(reason){if(requestEpoch===epoch&&active()&&captured===key())status.textContent=diagnostic(reason.message);}
    finally{if(requestEpoch===epoch&&active()&&captured===key()){loading=false;editor.readOnly(locked);if(ready){document.querySelector('#save-text').disabled=false;render();document.dispatchEvent(new CustomEvent('editor-state-changed'));}else controls();if(ready&&!locked)draftCaret.place(editor.focus);else draftCaret.forbid();}}
  }
  function sync(){
    if(!active()){if(context!==null){draftCaret.release();epoch++;context=null;ready=false;loading=false;clear();close();}
      uiText(status,'textContent',()=>t(state.loadFailed?'workspace.load_failed':'comments.loading'));controls();return;
    }
    if(context!==key()){void load();return;}
    controls();
  }
  for(const event of ['editor-state-changed','scene-selected','story-refreshed'])document.addEventListener(event,sync);
  // LITERARY-EDITOR: a review wrote new notes on the same version. Unsaved work stays; its Save then meets the notes conflict.
  document.addEventListener('draft-comments-changed',()=>{if(active()&&ready&&!loading&&!locked&&!dirty())void load();});
  const controller={
    capture(){
      if(!active()||!ready||loading||context!==key())throw new Error(t('comments.wait_loading'));
      if(popup.matches(':popover-open')&&popupChanged)throw new Error(t('comments.finish_popup'));
      const payload=capturePayload(),issue=instructionLimit(payload);if(issue)throw new Error(t(issue));
      return {comment_set:payload,...(closed.size?{closed_comments:Object.fromEntries(closed)}:{}),expected_comments_revision:revision,expected_source_version_id:editor.identity().version_id};
    },
    isDirty:()=>ready&&notesFingerprint(capturePayload())!==baseline,
    lock(value){locked=Boolean(value);if(active())editor.readOnly(locked||loading||!ready);controls();},
    saved(result){
      revision=result.comment_set?.revision||0;general.value=result.comment_set?.general||'';
      instructions=new Map((result.comment_set?.comments||[]).map(comment=>[comment.id,comment.instruction]));
      stored=new Set(instructions.keys());closed=new Map();
      editor.setComments(result.comment_set);context=key();baseline=notesFingerprint(capturePayload());lastWorking=baseline;ready=true;render();
    },
  };
  sync();return controller;
}

const host=document.querySelector('#author-comments');
if(host)registerAuthorComments(mountAuthorComments({host,state,editor:textEditor,api,notice,document}));
