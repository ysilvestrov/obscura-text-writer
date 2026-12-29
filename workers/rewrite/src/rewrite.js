// REWRITE-SITE: the three screens of Ghost Rewrite. The rules of the rewrite are ghost-session.js, shared with Obscura's
// Ghost Mode; its screen (web/static/ghost-mode.js) is the model for this one, so a change of behaviour there belongs here too.
import catalog from './strings.js';
import * as model from './ghost-session.js';
import {createRewrite,resultText,saveRewrite,loadRewrite,dropRewrite,storageWorks} from './prepare.js';
import {overlap4gram} from './overlap.js';

const strings=catalog[document.documentElement.lang];
const t=(key,params={})=>strings[key].replace(/\{(\w+)\}/g,(_,name)=>params[name]);
const $=id=>document.getElementById(id);
const screens=['start-screen','write-screen','result-screen'];
const source=$('source'),author=$('author'),sourceBlock=$('source-block'),result=$('result'),writeScreen=$('write-screen'),peekButton=$('peek');
const storage=(()=>{try{return window.localStorage;}catch{return null;}})();
const kept=storageWorks(storage);
// On a touch screen a field with the focus brings the keyboard, which would cover the block to be read.
const touch=window.matchMedia('(pointer: coarse)').matches;

let session=null,peekSince=0,copied=false,warned=false;
const block=()=>session.blocks[session.index];
const notice=text=>{$('notice').textContent=text;};

function persist(){
  if(saveRewrite(storage,session)&&kept)return;
  if(!warned){warned=true;notice(t('not_saved'));}
}

function show(id){for(const name of screens)$(name).hidden=name!==id;}

function ask(text,yes){
  const dialog=$('confirm');
  $('confirm-text').textContent=text;$('confirm-yes').textContent=yes;
  return new Promise(resolve=>{
    let answer=false;
    $('confirm-yes').onclick=()=>{answer=true;dialog.close();};
    $('confirm-no').onclick=()=>dialog.close();
    dialog.onclose=()=>resolve(answer);
    // The key that opened the question may still be held down.
    dialog.onkeydown=event=>{if(event.repeat)event.preventDefault();};
    dialog.showModal();
  });
}

// Start.
function openStart(text){
  session=null;source.value=text;
  $('start').disabled=!text.trim();
  $('resume-box').hidden=!loadRewrite(storage);
  show('start-screen');
}
source.addEventListener('input',()=>{$('start').disabled=!source.value.trim();});
$('start').onclick=async()=>{
  const next=createRewrite(source.value);
  if(!next.blocks.some(item=>item.kind==='text')){notice(t('no_text'));return;}
  const old=loadRewrite(storage);
  if(old&&model.hasWork(old)&&!await ask(t('replace_confirm'),t('replace_yes')))return;
  dropRewrite(storage);session=next;notice('');openWrite();
};
$('resume').onclick=()=>{session=loadRewrite(storage);if(session)openWrite();else openStart(source.value);};

// Rewriting.
function openWrite(){session.done=false;source.value='';persist();show('write-screen');openBlock();}

function render(){
  const current=block(),{index}=session,count=session.blocks.length,{state}=current;
  const text=current.kind==='text',peeking=state==='peek',skipped=state==='skipped',removed=state==='removed';
  const progress=t('progress',{p0:index+1,p1:count,p2:model.writtenCount(session),p3:model.skippedCount(session)});
  // Written only when it changes: a screen reader reads out each write.
  if($('progress').textContent!==progress)$('progress').textContent=progress;
  $('separator-note').hidden=text||removed;$('removed-note').hidden=!removed;$('skipped-note').hidden=!skipped;
  // The original and the user's text are never on the screen together, except the empty field of a block not begun.
  $('source-box').hidden=!text||!(state==='reading'||peeking);
  $('author-box').hidden=!text||skipped||peeking;
  sourceBlock.textContent=text?current.source:'';
  if(author.value!==current.text)author.value=current.text;
  peekButton.disabled=state!=='writing'&&!peeking;
  peekButton.setAttribute('aria-pressed',String(peeking));
  $('back').disabled=peeking||index===0;$('next').disabled=peeking||index===count-1;
  $('skip').hidden=!text;$('skip').disabled=peeking;$('skip').textContent=t(skipped?'unskip':'skip');
  $('separator-toggle').hidden=text;$('separator-toggle').textContent=t(removed?'restore_separator':'remove_separator');
  $('finish').disabled=peeking||!model.canSave(session);$('cancel').disabled=peeking;
}

// Focus never stays on what is hidden or disabled, so the keys keep reaching the screen.
function focusAuthor(){
  if(!$('author-box').hidden)author.focus({preventScroll:true});
  else writeScreen.focus({preventScroll:true});
}

// Reading starts at the first line: the focus alone would scroll to the field and push the original off the screen.
function openBlock(){
  render();
  if(touch&&block().state==='reading')writeScreen.focus({preventScroll:true});else focusAuthor();
  const box=[...writeScreen.querySelectorAll('#source-box,#author-box')].filter(node=>!node.hidden).at(-1)||$('progress');
  if($('progress').getBoundingClientRect().top<0||box.getBoundingClientRect().bottom>window.innerHeight)$('progress').scrollIntoView({block:'start'});
}

function step(change){if(change){copied=false;if($('notice').textContent===t('paste_blocked'))notice('');persist();openBlock();}}
$('back').onclick=()=>step(model.go(session,-1));
$('next').onclick=()=>step(model.go(session,1));
$('skip').onclick=()=>step(model.unskip(session)||model.skip(session));
$('separator-toggle').onclick=()=>step(model.restoreSeparator(session)||model.removeSeparator(session));
author.addEventListener('input',()=>{copied=false;if(model.input(session,author.value))persist();render();});

function peekOn(){
  if(!model.peekStart(session))return false;
  peekSince=performance.now();render();writeScreen.focus({preventScroll:true});return true;
}
function peekOff(){
  if(!session||!model.peekEnd(session,performance.now()-peekSince))return;
  persist();render();focusAuthor();
}
writeScreen.addEventListener('keydown',event=>{
  // Nothing is edited while the original is shown.
  if(block().state==='peek'){event.preventDefault();return;}
  if(event.key==='Tab'&&event.target===author&&!event.ctrlKey&&!event.altKey&&!event.metaKey&&!event.shiftKey){
    event.preventDefault();
    if(!event.repeat&&!event.isComposing)peekOn();
  }else if(event.key==='Enter'&&(event.ctrlKey||event.metaKey)){
    event.preventDefault();
    if(event.repeat)return;
    if(session.index===session.blocks.length-1)void finish();else step(model.go(session,1));
  }else if(event.key==='Enter'&&event.target===author&&event.repeat&&block().state==='reading'){
    // Enter still held from the start button.
    event.preventDefault();
  }else if(event.key==='Escape'&&event.target===author){
    // On to the buttons after the field, since Tab in the field is the peek.
    event.preventDefault();writeScreen.querySelector('.actions button:enabled:not([hidden])').focus();
  }
});
document.addEventListener('keyup',event=>{if(['Tab',' ','Enter'].includes(event.key))peekOff();});
window.addEventListener('blur',peekOff);
document.addEventListener('visibilitychange',()=>{if(document.hidden)peekOff();});
peekButton.addEventListener('pointerdown',event=>{event.preventDefault();if(peekOn())try{peekButton.setPointerCapture(event.pointerId);}catch{}});
for(const type of ['pointerup','pointercancel','pointerleave'])peekButton.addEventListener(type,peekOff);
peekButton.addEventListener('contextmenu',event=>event.preventDefault());
peekButton.addEventListener('keydown',event=>{if([' ','Enter'].includes(event.key)&&!event.ctrlKey&&!event.metaKey&&!event.repeat){event.preventDefault();event.stopPropagation();peekOn();}});

for(const type of ['paste','drop'])author.addEventListener(type,event=>{event.preventDefault();model.blockPasted(session);notice(t('paste_blocked'));persist();});
for(const type of ['copy','cut','dragstart'])sourceBlock.addEventListener(type,event=>event.preventDefault());

async function finish(){
  if(!model.canSave(session))return;
  const skipped=model.skippedCount(session);
  if(skipped&&!await ask(t('skipped_confirm',{p0:skipped}),t('skipped_yes')))return;
  session.done=true;copied=false;notice('');persist();openResult();
}
$('finish').onclick=()=>void finish();
$('cancel').onclick=async()=>{
  if(model.hasWork(session)&&!await ask(t('cancel_confirm'),t('cancel_yes')))return;
  const {input}=session;dropRewrite(storage);notice('');openStart(input);source.focus();
};

// Result.
function openResult(){
  result.value=resultText(session);
  $('stats').textContent=model.ghostStatsText({blocks:model.writtenCount(session)+model.skippedCount(session),blocks_written:model.writtenCount(session),
    ...model.clientStats(session),overlap_4gram:overlap4gram(result.value,session.input)},t);
  show('result-screen');$('result-title').focus();
}
$('copy').onclick=async()=>{
  try{await navigator.clipboard.writeText(result.value);copied=true;notice(t('copied'));}
  catch{result.focus();result.select();notice(t('copy_failed'));}
};
// Ctrl+C on the selected text after a refusal is a copy as well.
result.addEventListener('copy',()=>{if(result.selectionStart===0&&result.selectionEnd===result.value.length)copied=true;});
$('edit').onclick=()=>{notice('');openWrite();};
$('another').onclick=async()=>{
  if(!copied&&!await ask(t('another_confirm'),t('another_yes')))return;
  dropRewrite(storage);notice('');openStart('');source.focus();
};

// Only a rewrite the browser does not keep is worth a question on leaving.
window.addEventListener('beforeunload',event=>{if(warned&&session&&!copied&&model.hasWork(session))event.preventDefault();});

session=loadRewrite(storage);
if(session?.done)openResult();else openStart(source.value);
