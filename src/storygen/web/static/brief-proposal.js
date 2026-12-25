import {t,uiText} from './i18n.js';
import {state,textEditor,saveBuffer,refresh} from './editor.js';
import {api,json,notice} from './api.js';
import {briefChanges} from './brief-changes.js';
import {invokeWorkspaceCommand} from './workspace-commands.js';
const host=document.querySelector('#brief-proposal');
if(host){
  const help=document.createElement('p'),changes=document.createElement('ul'),accept=document.createElement('button'),reject=document.createElement('button');accept.type=reject.type='button';reject.className='secondary';
  uiText(accept,'textContent',()=>t('m_26986720d655'));uiText(reject,'textContent',()=>t('link_fix.ui.reject'));
  const buttons=document.createElement('div');buttons.className='actions';buttons.append(accept);host.append(help,changes,buttons);
  let busy=false,current={id:null,text:null};
  // CONSISTENCY-FIX: the current brief the fixed one is compared with, read once.
  async function loadCurrent(id){
    current={id,text:null};
    try{const material=await api('/api/versions/'+id);if(current.id===id){current.text=material.text;render()}}
    catch(error){if(current.id===id){current.id=null;notice(error.message,'error')}}
  }
  function changeRow({field,kind,before,after}){
    const item=document.createElement('li'),name=document.createElement('strong');
    uiText(name,'textContent',()=>t('link_fix.ui.change',{p0:t('link_fix.ui.field_'+field),p1:t('link_fix.ui.kind_'+kind)}));item.append(name);
    for(const [tag,text] of kind==='moved'?[['p',after]]:[['del',before],['ins',after]])if(text!==null){const node=document.createElement(tag);node.textContent=field==='introduced'?state.view?.character_names?.[text]||text:text;item.append(node)}
    changes.append(item);
  }
  const pendingRef=()=>{
    const ref=textEditor.sourceRef();
    return state.mode==='brief'&&state.bufferOrigin==='current'&&ref?.kind==='brief'&&ref.scene_id===state.scene?.id&&ref.id!==state.scene.heads.brief?ref:null;
  };
  function render(){
    const ref=pendingRef(),pending=!!ref,changed=state.pendingBrief!==pending;state.pendingBrief=pending;host.hidden=!pending;
    // The followed run too: the list may already have its end, and the decision would complete it before the page tells of it.
    const active=[state.workspaceRun,...(state.workspaceRuns||[])].some(run=>['queued','running','pause_requested','cancellation_requested'].includes(run?.state));
    accept.disabled=!ref||busy||state.dirty||state.saving||ref.stale||!ref.complete||active;
    uiText(accept,'title',()=>state.dirty?t('m_a4c2e86ecc1a'):ref?.stale?t('m_63721412ce4c'):'');
    changes.replaceChildren();
    uiText(help,'textContent',()=>t(ref?.brief_fix?'link_fix.ui.proposal_help':'brief.proposal_help'));
    if(!ref?.brief_fix)reject.remove();else if(!reject.isConnected)buttons.append(reject);
    reject.disabled=!ref||busy||state.dirty||state.saving||active;
    uiText(reject,'title',()=>state.dirty?t('m_a4c2e86ecc1a'):'');
    if(ref?.brief_fix){
      const head=state.scene.heads.brief;
      if(current.id!==head)void loadCurrent(head);
      else if(current.text!==null)for(const row of briefChanges(current.text,textEditor.read()))changeRow(row);
    }
    if(ref){try{for(const text of JSON.parse(textEditor.read()).proposed_changes||[]){const item=document.createElement('li');item.textContent=text;changes.append(item);}}catch{}}
    if(changed)document.dispatchEvent(new CustomEvent('brief-review-state'));
  }
  accept.onclick=async()=>{
    render();if(accept.disabled)return;
    const ref=pendingRef(),sceneId=state.scene.id,readonly=textEditor.isReadOnly();busy=true;textEditor.readOnly(true);render();
    try{
      await saveBuffer(async snapshot=>{
        const scene=await api(`/api/scenes/${sceneId}/accept-brief`,json('POST',{version_id:ref.id,expected_revision:snapshot.scene.revision}));
        return {scene,version:ref};
      });
      notice(t(ref.brief_fix?'link_fix.ui.accepted':'brief.accepted'));
    }catch(error){notice(error.message,'error');}
    // The brief form follows the editor lock through editor-state-changed.
    finally{busy=false;if(state.scene?.id===sceneId&&state.mode==='brief')textEditor.readOnly(readonly);render();document.dispatchEvent(new CustomEvent('editor-state-changed'));}
  };
  reject.onclick=async()=>{
    render();if(reject.disabled)return;
    const ref=pendingRef(),scene=state.scene;busy=true;render();
    try{
      await api(`/api/scenes/${scene.id}/reject-brief`,json('POST',{version_id:ref.id,expected_revision:scene.revision}));
      notice(t('link_fix.ui.rejected'),'success');
    }catch(error){notice(error.message,'error')}
    finally{busy=false}
    // Also after a refusal: the brief may have been decided in another window.
    try{await refresh();if(state.scene?.id===scene.id&&state.mode==='brief'&&!state.dirty)await invokeWorkspaceCommand('show','brief')}
    catch(error){notice(error.message,'error')}
    render();
  };
  for(const event of ['editor-state-changed','scene-selected','story-refreshed','workspace-run-state','workspace-readiness'])document.addEventListener(event,render);
  render();
}
