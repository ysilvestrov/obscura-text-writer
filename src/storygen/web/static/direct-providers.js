// DIRECT-PROVIDERS: Anthropic and OpenAI called with the author's own key. Shared by the role form and the connection widget.
import {t,uiText} from './i18n.js';

export const DIRECT_ENDPOINTS={anthropic:'https://api.anthropic.com',openai:'https://api.openai.com/v1'};
export const PROVIDER_KEYS={openrouter:'OPENROUTER_API_KEY',venice:'VENICE_API_KEY',anthropic:'ANTHROPIC_API_KEY',openai:'OPENAI_API_KEY'};
export const defaultKey=provider=>PROVIDER_KEYS[provider]||'OPENROUTER_API_KEY';
export const isDirect=provider=>provider==='anthropic'||provider==='openai';
const EFFORTS={anthropic:['low','medium','high','xhigh','max'],openai:['none','minimal','low','medium','high','xhigh','max']};
const FIELD={anthropic:'anthropic_effort',openai:'openai_reasoning_effort'};

// The payload value: each field travels only with its own provider (the server rejects it elsewhere).
export function directEffort(provider,values){
  return {anthropic_effort:provider==='anthropic'&&values.anthropic_effort?values.anthropic_effort:null,
    openai_reasoning_effort:provider==='openai'&&values.openai_reasoning_effort?values.openai_reasoning_effort:null};
}

export const providerOptions='<option value="anthropic">Anthropic</option><option value="openai">OpenAI</option>';

// host: where the fieldsets go; providerField / temperatureField: the form's inputs (temperature may be absent).
export function mountDirectProviders(host,{prefix='',providerField,temperatureField=null}){
  const sets={};
  for(const provider of ['anthropic','openai']){
    const set=document.createElement('fieldset'),legend=document.createElement('legend'),label=document.createElement('label'),caption=document.createElement('span'),select=document.createElement('select'),hint=document.createElement('p');
    set.className='direct-options direct-'+provider;legend.textContent=provider==='anthropic'?'Anthropic':'OpenAI';
    select.name=prefix+FIELD[provider];caption.textContent='Effort ';
    for(const value of ['',...EFFORTS[provider]]){const option=document.createElement('option');option.value=value;if(value)option.textContent=value;else uiText(option,'textContent',()=>t('direct.effort.default'));select.append(option)}
    hint.className='settings-hint';uiText(hint,'textContent',()=>t(provider==='anthropic'?'direct.anthropic.hint':'direct.openai.hint'));
    label.append(caption,select);set.append(legend,label,hint);host.append(set);sets[provider]=set;
  }
  const temperatureHint=document.createElement('small');temperatureHint.className='settings-hint direct-temperature-hint';uiText(temperatureHint,'textContent',()=>t('direct.temperature.hint'));
  if(temperatureField)temperatureField.after(temperatureHint);
  function update(){
    const provider=providerField.value;
    for(const [name,set] of Object.entries(sets))set.hidden=provider!==name;
    if(temperatureField){temperatureField.disabled=isDirect(provider);temperatureHint.hidden=!isDirect(provider)}
  }
  function write(value={}){for(const provider of ['anthropic','openai'])sets[provider].querySelector('select').value=value[FIELD[provider]]||'';update()}
  function read(){return directEffort(providerField.value,{anthropic_effort:sets.anthropic.querySelector('select').value,openai_reasoning_effort:sets.openai.querySelector('select').value})}
  providerField.addEventListener('change',update);
  update();
  return {update,write,read,names:[prefix+'anthropic_effort',prefix+'openai_reasoning_effort']};
}
