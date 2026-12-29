import {t,uiText,uiAttr} from './i18n.js';
import {liveScene} from './workspace-status.js';
import {materialLoadReason} from './run-readiness.js';
import {chainBlocked} from './draft-chain.js';
// SCENE-OUTLINE-S01: «Чернетка / Конспект» is remembered per scene (obscura.draftVariant.<sceneId>). A missing or throwing
// storage (a private window) gives 'prose' and a plain draft run; a choice made there lives only until the page reloads.
const PREFIX='obscura.draftVariant.',memory=new Map();
const storage=()=>{try{return globalThis.localStorage||null}catch{return null}};
export function draftVariant(sceneId){
  if(!sceneId)return 'prose';
  if(memory.has(sceneId))return memory.get(sceneId);  // a choice of this page wins over a storage that failed to take it
  try{const value=storage()?.getItem(PREFIX+sceneId);if(value==='outline'||value==='prose')return value}catch{}
  return 'prose';
}
export function setDraftVariant(sceneId,value){
  const variant=value==='outline'?'outline':'prose';memory.set(sceneId,variant);
  try{storage()?.setItem(PREFIX+sceneId,variant)}catch{}
  return variant;
}
// SCENE-OUTLINE-S11: the draft head is an outline. The history loader fills workspaceMaterials after a scene switch, so a ref of
// another head (the previous scene) is never trusted; until it arrives (or if it fails) the refreshed story view's
// material_status row of the scene answers, so the guards do not drop while the versions load.
export function outlineHead(state){
  const ref=state?.workspaceMaterials?.draft,head=liveScene(state?.scene,state?.view?.scenes)?.heads?.draft;
  if(!head)return false;
  if(ref?.id===head)return ref.draft_form==='outline';
  return state?.view?.material_status?.[state?.scene?.id]?.draft_form==='outline';
}
// The menu button next to the primary action (WAI menu button: aria-haspopup, aria-expanded, arrows, Home/End, Escape).
export function installDraftVariantMenu(document,state){
  const wrap=document.querySelector('#workspace-draft-variant-wrap'),toggle=document.querySelector('#workspace-draft-variant'),menu=document.querySelector('#workspace-draft-variant-menu');
  if(!wrap||!toggle||!menu)return ()=>{};
  const glyph=toggle.querySelector('.draft-variant-icon'),items=[...menu.querySelectorAll('[role="menuitemradio"]')];
  // DRAFT-CHAIN: «Чернетка з вичиткою…» is an action of the menu, not a remembered choice.
  const chain=menu.querySelector('[role="menuitem"]'),stops=chain?[...items,chain]:items;
  const setOpen=(open,focus)=>{menu.hidden=!open;toggle.setAttribute('aria-expanded',String(open));if(open)(items.find(i=>i.getAttribute('aria-checked')==='true')||items[0])?.focus();else if(focus)toggle.focus()};
  const move=(from,step)=>{const index=stops.indexOf(from);stops[(index+step+stops.length)%stops.length].focus()};
  // WORKSPACE-TRANSITION: the choice waits for the load; after a failed one it stays available.
  const blocked=()=>!!materialLoadReason(state);
  function sync(visible){
    if(visible!==undefined){wrap.hidden=!visible;if(!visible&&!menu.hidden)setOpen(false)}
    toggle.setAttribute('aria-disabled',String(blocked()));
    if(blocked()&&!menu.hidden)setOpen(false);  // a load started from the mobile scene picker, no click outside the menu
    const current=draftVariant(state.scene?.id);
    const name=()=>t(current==='outline'?'outline.variant_outline':'outline.variant_draft');
    // R20-WORKSPACE-ICONS: the button shows the chosen item's icon and ▾; its name is the aria-label and the title.
    if(glyph)glyph.className=`icon draft-variant-icon icon-${current==='outline'?'list-tree':'feather'}`;
    uiAttr(toggle,'aria-label',()=>t('outline.variant_aria',{p0:name()}));  // the ▾ is hidden; «Чернетка» alone is a stage tab too
    uiAttr(toggle,'title',()=>[t('outline.variant_aria',{p0:name()}),materialLoadReason(state)].filter(Boolean).join('\n'));
    for(const item of items)item.setAttribute('aria-checked',String(item.dataset.variant===current));
    if(chain){chain.setAttribute('aria-disabled',String(!!chainBlocked(state)));uiAttr(chain,'title',()=>chainBlocked(state))}
  }
  toggle.addEventListener('click',()=>{if(!blocked())setOpen(menu.hidden)});
  toggle.addEventListener('keydown',event=>{if(blocked())return;if(['ArrowDown','ArrowUp'].includes(event.key)){event.preventDefault();setOpen(true);if(event.key==='ArrowUp')stops.at(-1).focus()}});
  menu.addEventListener('keydown',event=>{
    const item=event.target.closest('[role^="menuitem"]');if(!item)return;
    if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();move(item,event.key==='ArrowDown'?1:-1)}
    else if(event.key==='Home'||event.key==='End'){event.preventDefault();(event.key==='Home'?stops[0]:stops.at(-1)).focus()}
    else if(event.key==='Escape'){event.preventDefault();event.stopPropagation();setOpen(false,true)}
    else if(event.key==='Tab')setOpen(false);
  });
  for(const item of items)item.addEventListener('click',()=>{
    if(state.scene)setDraftVariant(state.scene.id,item.dataset.variant);
    setOpen(false,true);sync();document.dispatchEvent(new CustomEvent('draft-variant-changed'));
  });
  chain?.addEventListener('click',()=>{if(chainBlocked(state))return;setOpen(false,true);document.dispatchEvent(new CustomEvent('draft-chain-open'))});
  document.addEventListener('click',event=>{if(!menu.hidden&&!menu.contains(event.target)&&!toggle.contains(event.target))setOpen(false)});
  sync();
  return sync;
}
