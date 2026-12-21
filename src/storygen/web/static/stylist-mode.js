import {t,uiText,uiAttr,diagnostic} from './i18n.js';
import {liveScene} from './workspace-status.js';
// STYLIST-MODE-S01/S04: «Стиль і помилки ▾ / Тільки помилки» is stored on the scene (PUT /api/scenes/{id}/stylist-mode,
// CAS on the scene revision), so a batch run, another device and the chat see it; a Ghost Mode save turns it on on the server.
export function stylistMode(scene){
  if(!scene)return 'style';
  return scene.outline_mode||scene.stylist_mode==='errors'?'errors':'style';
}
// The menu button next to the edit action (WAI menu button, as the draft variant menu: aria-haspopup, aria-expanded,
// arrows, Home/End, Escape). In an outline-mode scene it shows «Тільки помилки» and is locked (aria-disabled).
export function installStylistModeMenu(document,state,{api,json,notice,refresh}){
  const wrap=document.querySelector('#workspace-stylist-mode-wrap'),toggle=document.querySelector('#workspace-stylist-mode'),menu=document.querySelector('#workspace-stylist-mode-menu');
  if(!wrap||!toggle||!menu)return ()=>{};
  const glyph=toggle.querySelector('.stylist-mode-icon'),items=[...menu.querySelectorAll('[role="menuitemradio"]')];
  let saving=false;
  const scene=()=>liveScene(state.scene,state.view?.scenes)||state.scene;
  const locked=()=>!!scene()?.outline_mode;
  const setOpen=(open,focus)=>{menu.hidden=!open;toggle.setAttribute('aria-expanded',String(open));if(open)(items.find(i=>i.getAttribute('aria-checked')==='true')||items[0])?.focus();else if(focus)toggle.focus()};
  const move=(from,step)=>{const index=items.indexOf(from);items[(index+step+items.length)%items.length].focus()};
  function sync(visible){
    if(visible!==undefined){wrap.hidden=!visible;if(!visible&&!menu.hidden)setOpen(false)}
    const current=stylistMode(scene()),name=()=>t(current==='errors'?'stylist.mode_errors':'stylist.mode_style');
    // R20-WORKSPACE-ICONS: the chosen mode's icon and ▾; the title is the name, then the hint (or why it is locked).
    if(glyph)glyph.className=`icon stylist-mode-icon icon-${current==='errors'?'spell-check':'wand-sparkles'}`;
    uiAttr(toggle,'aria-label',()=>t('stylist.mode_aria',{p0:name()}));
    const blocked=locked()||saving||state.dirty||state.saving||!!state.loading||!!state.loadFailed;
    toggle.setAttribute('aria-disabled',String(blocked));
    // WORKSPACE-TRANSITION §2 п. 2: a menu left open when the toggle turns off (a load starts from the mobile scene
    // picker, which is no click outside the menu) would offer modes choose() refuses.
    if(blocked&&!menu.hidden)setOpen(false);
    uiAttr(toggle,'title',()=>`${t('stylist.mode_aria',{p0:name()})}\n${locked()?t('stylist.locked_outline'):t('stylist.mode_hint')}`);
    for(const item of items)item.setAttribute('aria-checked',String(item.dataset.mode===current));
  }
  async function choose(mode){
    // The mode is scene metadata, not text: the CAS uses the refreshed view's revision (a 409 refreshes it, so a retry
    // succeeds), and a buffer that sat on that same revision moves to the new one, typed text or not (cross-review 1, 2).
    const target=scene();
    if(!target||saving||locked()||state.loading||state.loadFailed||stylistMode(target)===mode)return;
    saving=true;sync();
    try{
      const result=await api(`/api/scenes/${encodeURIComponent(target.id)}/stylist-mode`,json('PUT',{stylist_mode:mode,expected_revision:target.revision}));
      if(state.scene?.id===target.id&&state.scene.revision===target.revision)state.scene={...state.scene,stylist_mode:result.stylist_mode,revision:result.revision};
    }catch(error){notice(diagnostic(error.message),'error')}
    finally{saving=false;try{await refresh()}catch{}sync();document.dispatchEvent(new CustomEvent('stylist-mode-changed'))}
  }
  toggle.addEventListener('click',()=>{if(toggle.getAttribute('aria-disabled')!=='true')setOpen(menu.hidden)});
  toggle.addEventListener('keydown',event=>{if(toggle.getAttribute('aria-disabled')==='true')return;if(['ArrowDown','ArrowUp'].includes(event.key)){event.preventDefault();setOpen(true);if(event.key==='ArrowUp')items.at(-1).focus()}});
  menu.addEventListener('keydown',event=>{
    const item=event.target.closest('[role="menuitemradio"]');if(!item)return;
    if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();move(item,event.key==='ArrowDown'?1:-1)}
    else if(event.key==='Home'||event.key==='End'){event.preventDefault();(event.key==='Home'?items[0]:items.at(-1)).focus()}
    else if(event.key==='Escape'){event.preventDefault();event.stopPropagation();setOpen(false,true)}
    else if(event.key==='Tab')setOpen(false);
  });
  for(const item of items)item.addEventListener('click',()=>{setOpen(false,true);choose(item.dataset.mode)});
  document.addEventListener('click',event=>{if(!menu.hidden&&!menu.contains(event.target)&&!toggle.contains(event.target))setOpen(false)});
  sync();
  return sync;
}
