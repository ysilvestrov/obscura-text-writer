// ONBOARDING-WIZARD-S16: step 2 of the Claude way — the library's «Connect to Claude Desktop» actions (STORE-MCP-001) inside
// the wizard. Claude Desktop is never called «connected»: Obscura only proves the entry is in its settings file.
import {t,uiText,diagnostic} from "/static/i18n.js";
import {confirmDialog} from "/static/dialogs.js";

export function installClaudeStep({document,api}){
  const result=document.getElementById('welcome-claude-result');
  const line=(key,params={},tag='p')=>{const element=document.createElement(tag);uiText(element,'textContent',()=>t(key,params));return element};
  const text=(render,tag='p')=>{const element=document.createElement(tag);uiText(element,'textContent',render);return element};
  const button=(key,kind='')=>{const element=document.createElement('button');element.type='button';if(kind)element.className=kind;
    uiText(element,'textContent',()=>t(key));return element};
  const post=path=>api('/api/connect/'+path,{method:'POST'});
  const show=(...nodes)=>result.replaceChildren(...nodes);

  function restartChoice(){
    const box=document.createElement('p'),now=button('connect.restart_now'),self=button('connect.restart_self','secondary');
    const answer=document.createElement('p'),help=line('connect.restart_self_help');
    box.className='actions';help.hidden=true;
    now.addEventListener('click',async()=>{
      if(!await confirmDialog(t('connect.restart_warning'),{accept:t('connect.restart_now')}))return;
      now.disabled=true;
      try{const done=await post('claude-desktop/restart');uiText(answer,'textContent',()=>t(done.started?'connect.restarted':'connect.restart_failed'))}
      // No answer at all (no status): the restart took the page's connection with it; say what to do, not «Failed to fetch».
      catch(error){uiText(answer,'textContent',()=>error.status?diagnostic(error.message):t('connect.restart_lost'))}finally{now.disabled=false}
    });
    self.addEventListener('click',()=>{help.hidden=false});
    box.append(now,self);
    return [box,answer,help];
  }

  function fallback(error){
    const prepare=button('connect.fallback_prepare');
    show(text(()=>diagnostic(error.message)),line('connect.fallback_title',{},'h3'),line('connect.fallback_intro'),prepare);
    prepare.addEventListener('click',async()=>{
      prepare.disabled=true;
      try{const answer=await post('claude-desktop/bundle');show(line('connect.fallback_title',{},'h3'),line('connect.fallback_steps',{p0:answer.path}))}
      catch(failure){prepare.disabled=false;show(text(()=>diagnostic(failure.message)),prepare)}
    });
  }

  async function connect(){
    try{
      const answer=await post('claude-desktop');
      show(line(answer.result==='unchanged'?'connect.desktop_unchanged':'connect.desktop_added',{p0:answer.path}),...restartChoice());
    }catch(error){
      if(error.data?.fallback)fallback(error);else show(text(()=>diagnostic(error.message)));
    }
  }

  const start=document.getElementById('welcome-claude-connect');
  start.addEventListener('click',async()=>{start.disabled=true;try{await connect()}finally{start.disabled=false}});
  return {draw(){show()}};
}
