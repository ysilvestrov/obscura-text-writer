import {diagnostic,getLocale,t,uiText} from "/static/i18n.js";

const STATUS='/api/connect/codex/status';

export function installCodex({document,api,json,state,show,refreshWork}){
  const step=document.getElementById('welcome-codex');
  const connect=step.querySelector('#welcome-codex-connect');
  const next=step.querySelector('#welcome-codex-next');
  const verified=step.querySelector('#welcome-codex-verified');
  const status=step.querySelector('#welcome-codex-status');
  const config=step.querySelector('#welcome-codex-profile');
  const command=step.querySelector('#welcome-codex-command');
  const say=(node,key,params={})=>uiText(node,'textContent',()=>key?t(key,params):'');
  let manual=false,matched=false,connectionEpoch=0;
  let current=null,pending=false;

  function allowNext(){next.disabled=!matched&&!verified.checked}

  async function drawConnection(){
    const ask=++connectionEpoch;
    matched=false;
    verified.checked=manual;
    allowNext();
    config.textContent='';
    command.value='';
    command.closest('label').hidden=true;
    say(status,'welcome.codex.checking');
    try{
      const data=await api(STATUS,{fresh:true});
      if(ask!==connectionEpoch)return;
      matched=data.mcp?.state==='configured';
      config.textContent=data.mcp?.path||'';
      command.value=data.command||'';
      command.closest('label').hidden=!command.value;
      if(data.mcp?.detail)uiText(status,'textContent',()=>diagnostic(data.mcp.detail));
      else say(status,matched?'welcome.codex.saved':'welcome.codex.profile_check');
    }catch(error){
      if(ask===connectionEpoch)uiText(status,'textContent',()=>diagnostic(error.message));
    }
    if(ask===connectionEpoch)allowNext();
  }

  verified.addEventListener('change',()=>{manual=verified.checked;allowNext()});
  connect.addEventListener('click',async()=>{
    const ask=++connectionEpoch;
    connect.disabled=true;
    next.disabled=true;
    say(status,'welcome.codex.checking');
    try{
      const result=await api('/api/connect/codex',{method:'POST'});
      if(ask!==connectionEpoch)return;
      manual=false;
      verified.checked=false;
      matched=result.result==='configured'||result.result==='unchanged';
      config.textContent=result.path||'';
      say(status,'welcome.codex.saved');
    }catch(error){
      if(ask===connectionEpoch)uiText(status,'textContent',()=>diagnostic(error.message));
    }finally{
      connect.disabled=false;
      if(ask===connectionEpoch)allowNext();
    }
  });
  next.addEventListener('click',()=>show('mode'));

  function clear(){current=null}

  function actionControls(host,{action,label,working=false,rejected=0,restart=false}){
    const storyId=state().story?.id;
    const key=JSON.stringify([storyId,action,getLocale()]);
    if(current?.key!==key)current={key,query:'',notice:null,error:null,stale:false};
    const context=current;
    const node=(tag,key,className)=>{
      const element=document.createElement(tag);
      if(key)say(element,key);
      if(className)element.className=className;
      return element;
    };
    const button=(key,className)=>{const control=node('button',key,className);control.type='button';return control};
    const open=button(label),copy=button('welcome.codex.copy','secondary');
    const actions=node('p',null,'actions welcome-codex-actions');
    const field=node('label',null,'welcome-field');
    const textarea=node('textarea');
    textarea.readOnly=true;
    textarea.rows=6;
    field.append(node('span','welcome.codex.query'),textarea);
    const feedback=node('p',null,'muted');
    feedback.setAttribute('role','status');
    const error=node('p',null,'welcome-unavailable');
    error.setAttribute('role','alert');
    const reconnect=button('welcome.codex.reconnect','secondary');
    reconnect.onclick=()=>show('codex');
    const alternate=button('welcome.claude.to_openrouter','secondary');
    alternate.onclick=()=>show('way');
    actions.append(open,copy);
    if(restart){
      const startOver=button('welcome.first.restart','secondary');
      startOver.addEventListener('click',()=>perform(true,true));
      actions.append(startOver);
    }
    if(working)host.append(node('p','welcome.codex.waiting'));
    host.append(node('p','welcome.codex.send_hint'),node('p','welcome.codex.stop_previous','muted'));
    if(rejected>=3){
      const warning=node('p',null,'welcome-unavailable');
      say(warning,'welcome.codex.rejected',{p0:rejected});
      host.append(warning);
    }
    host.append(actions,field,feedback,error,reconnect,alternate);
    const valid=()=>current===context&&state().story?.id===storyId&&
      key===JSON.stringify([storyId,action,getLocale()]);
    function draw(){
      if(!valid())return;
      for(const control of actions.querySelectorAll('button'))control.disabled=pending;
      field.hidden=!context.query;
      textarea.value=context.query;
      say(feedback,context.notice);
      error.hidden=!context.error&&!context.stale;
      if(context.error)uiText(error,'textContent',()=>diagnostic(context.error));
      else say(error,context.stale?'welcome.codex.profile_stale':null);
      reconnect.hidden=!context.stale;
    }
    context.draw=draw;
    draw();
    open.onclick=()=>perform(true);
    copy.onclick=()=>perform(false);

    async function perform(launch,restartSearch=false){
      if(pending||!valid())return;
      pending=true;
      context.error=null;
      context.stale=false;
      context.notice=null;
      draw();
      try{
        const data=await api(STATUS,{fresh:true});
        if(!valid())return;
        if(data.mcp?.state!=='configured'&&!manual){
          context.query='';
          context.stale=true;
          return;
        }
        let prepared=false;
        if(launch||!context.query){
          const response=await api('/api/onboarding/codex/open',
            json('POST',{story_id:storyId,action,launch,restart:restartSearch}));
          if(!valid())return;
          context.query=response.query;
          context.notice=response.activation==='requested'?'welcome.codex.requested':
            response.activation==='unavailable'?'welcome.codex.activation_unavailable':null;
          prepared=true;
        }
        if(!launch){
          try{
            await navigator.clipboard.writeText(context.query);
            context.notice='welcome.codex.copied';
          }catch{context.notice='welcome.codex.copy_manual'}
        }
        if(valid()&&prepared)await refreshWork(action,valid);
      }catch(failure){
        if(valid()){
          context.query='';
          context.error=failure.message;
        }
      }finally{
        pending=false;
        current?.draw?.();
      }
    }
  }

  return {drawConnection,actionControls,clear};
}
