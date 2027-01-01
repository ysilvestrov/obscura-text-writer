// WORKSPACE-TRANSITION: one transition per scene+tab choice. The editor switches to the target at once and shows
// «Завантаження…» until the material arrives; a failed load shows the reason and «Спробувати ще». Only the latest
// transition puts its material in: every await checks the token, and any other loadBuffer clears state.loading.
// The factory takes its dependencies so Node tests can drive it; the page instance binds editor.js and api.js lazily,
// because both touch the document when imported.
import {newerScene} from './scene-sync.js';
import {loadBriefMaterial} from './brief-material.js';
import {t,live,diagnostic,uiText} from './i18n.js';
import {setMaterialLabel} from './material-label.js';
import {draftCaret} from './draft-caret.js';

export const materialLabels={get plan(){return t("m_3146141c9367")},get brief(){return t("m_5a2ec5eaf0a1")},get draft(){return t("m_e9d875d4120b")},get review(){return t("m_c2320838b6df")},get prose(){return t("m_9c685577453c")},get memory(){return t("m_aa1cfb48cc30")}};
// Materials whose head may move while the version loads; a brief may show a proposal that is not its head.
const VERSIONED=['draft','prose','memory'];
const ATTEMPTS=3;

// The one loader of a scene's material, for the transition and for the quiet reload of a current buffer.
export async function fetchMaterial(api,loadBriefMaterial,scene,mode){
  if(mode==='brief'){const result=await loadBriefMaterial(api,scene);return {scene:result.scene,text:result.material?.text||'',ref:result.material?.version||null}}
  if(mode==='plan')return {scene,text:scene.beats,ref:null};
  if(mode==='review')return {scene,text:'',ref:null};
  const material=scene.heads?.[mode]?await api('/api/versions/'+scene.heads[mode]):null;
  return {scene,text:material?.text||'',ref:material?.version||null};
}
// The label over the editor and the save state of a material just put into the buffer.
export const labelMaterial=mode=>setMaterialLabel(()=>materialLabels[mode].toUpperCase());
export const markSaveState=(scene,mode)=>uiText(globalThis.document.querySelector('#save-state'),'textContent',()=>(scene.heads?.[mode]?t("m_4fc1598084c2"):''));

export function createTransition({state,api,loadBuffer,textEditor,loadBriefMaterial,render=()=>{},emit=()=>{},label=()=>{},loaded=()=>{},caret=draftCaret}){
  let counter=0,pending=null;
  const newest=scene=>newerScene(state.view?.scenes?.find(s=>s.id===scene.id),scene);
  async function run(token,scene,mode){
    const current=()=>state.loading?.token===token;
    const stale=()=>{render(state);return false};
    let result;
    try{
      for(let attempt=1,target=scene;;attempt++){
        result=await fetchMaterial(api,loadBriefMaterial,target,mode);
        if(!current())return stale();
        if(!VERSIONED.includes(mode))break;
        // The head moved while the version loaded: load the newer one, from the newer copy of the scene.
        const latest=newest(result.scene);
        if((latest.heads?.[mode]??null)===(result.ref?.id??null)){result={...result,scene:latest};break}
        if(attempt>=ATTEMPTS)throw new Error('workspace.load_failed');
        target=latest;
      }
    }catch(error){
      if(!current())return stale();
      caret.forbid();
      const reason=String(error?.message??error);
      state.loading=null;state.loadFailed={sceneId:scene.id,mode,reason};state.bufferOrigin='failed';
      textEditor.placeholder(live(()=>diagnostic(t(reason))));
      render(state);emit('editor-state-changed');
      return false;
    }
    loadBuffer(result.scene,mode,result.text,'current',result.ref);
    label(mode);loaded(result.scene,mode);render(state);
    return true;
  }
  // `by`: {opener} when the author opens the material to write in it (S06); null for arrow keys and other actions.
  function open(scene,mode,by=null){
    // A second click on the target that is already loading joins that transition; another action leaves its claim.
    if(pending&&state.loading?.token===pending.token&&state.loading.sceneId===scene.id&&state.loading.mode===mode){if(by)caret.open(by.opener);return pending.promise}
    if(by)caret.open(by.opener);else caret.forbid();
    const token=++counter,target=newest(scene),sceneChanged=state.scene?.id!==target.id;
    textEditor.write('',{material:mode});
    state.scene=target;state.mode=mode;state.dirty=false;state.externalChange=false;state.bufferEpoch++;
    state.bufferOrigin='loading';state.loading={token,sceneId:target.id,mode};state.loadFailed=null;
    textEditor.placeholder(live(()=>t('workspace.loading')));textEditor.readOnly(true);
    label(mode);render(state);
    if(sceneChanged)emit('scene-selected');
    emit('editor-state-changed');
    const promise=run(token,target,mode);pending={token,promise};
    return promise;
  }
  function retry(opener=null){
    const failed=state.loadFailed;if(!failed)return Promise.resolve(false);
    const scene=state.view?.scenes?.find(s=>s.id===failed.sceneId)||(state.scene?.id===failed.sceneId?state.scene:null);
    return scene?open(scene,failed.mode,{opener}):Promise.resolve(false);
  }
  return {open,retry};
}

// The panel follows state.loading / state.loadFailed only, so any render after any loadBuffer leaves it right.
// The failure block (role="alert") is rebuilt only for a new failure object, so a render over the same failure neither
// re-announces it nor takes the focus off «Спробувати ще».
export function createMaterialRender(doc,{onRetry}){
  let shown=null,shownBox=null;
  return function render(state){
    const material=doc.querySelector('#workspace-material');if(!material)return;
    material.setAttribute('aria-busy',String(!!state.loading));
    if(state.loading||state.loadFailed){const save=doc.querySelector('#save-text');if(save)save.disabled=true}
    const current=material.querySelector('.material-load-failure');
    if(state.loadFailed&&state.loadFailed===shown&&current&&current===shownBox)return;
    // Its own click removes «Спробувати ще»: the focus it held goes to the panel instead of the page body.
    const held=!!current?.contains(doc.activeElement);
    current?.remove();shown=null;shownBox=null;
    if(held)material.focus({preventScroll:true});
    if(!state.loadFailed)return;
    const reason=state.loadFailed.reason;
    const box=doc.createElement('div');box.className='material-load-failure';box.setAttribute('role','alert');
    const text=doc.createElement('p');uiText(text,'textContent',()=>diagnostic(t(reason)));
    const button=doc.createElement('button');button.type='button';button.className='secondary';
    uiText(button,'textContent',()=>t('workspace.load_retry'));button.onclick=()=>onRetry(button);
    box.append(text,button);material.prepend(box);shown=state.loadFailed;shownBox=box;
  };
}

let instance=null,binding=null;
function bind(){
  binding??=Promise.all([import('./editor.js'),import('./api.js')]).then(([editor,{api,notice}])=>{
    const doc=globalThis.document;
    const render=createMaterialRender(doc,{onRetry:button=>retryMaterial(button).catch(error=>notice(error.message,'error'))});
    doc.addEventListener('editor-state-changed',()=>render(editor.state));
    instance=createTransition({state:editor.state,api,loadBuffer:editor.loadBuffer,textEditor:editor.textEditor,loadBriefMaterial,render,
      emit:name=>doc.dispatchEvent(new CustomEvent(name)),
      label:labelMaterial,loaded:markSaveState});
    return instance;
  });
  return binding;
}
// On the page the binding resolves right after the modules load, so later clicks switch the editor synchronously.
if(globalThis.document?.querySelector?.('#workspace-material'))void bind();
export function openMaterial(scene,mode,by=null){return instance?instance.open(scene,mode,by):bind().then(ready=>ready.open(scene,mode,by))}
export function retryMaterial(opener=null){return instance?instance.retry(opener):bind().then(ready=>ready.retry(opener))}
