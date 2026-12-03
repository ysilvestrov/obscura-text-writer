import {t,msg,uiText} from './i18n.js';
// FACT-CHECK-S11: the confidence threshold of the story. It saves when the slider stops and starts nothing.
const STANDARD=80;
export function installFactThreshold({api,json,notice,document,storyId}){
  const form=document.querySelector('#fact-threshold-form'),input=document.querySelector('#fact-threshold'),value=document.querySelector('#fact-threshold-value');
  if(!form||!input||!storyId)return;
  const path=`/api/stories/${encodeURIComponent(storyId)}`;
  let shown=null;
  const of=story=>story.fact_threshold??STANDARD;  // the standard value is not stored
  const draw=()=>uiText(value,'textContent',()=>t('facts.ui.threshold',{p0:input.value}));
  async function load(){shown=of((await api(path)).story);input.value=String(shown);draw();input.disabled=false}
  form.addEventListener('submit',event=>event.preventDefault());
  input.addEventListener('input',draw);
  input.addEventListener('change',async()=>{
    const wanted=Number(input.value);
    if(shown==null||wanted===shown)return;
    input.disabled=true;
    try{
      // Other settings bump the story revision; take the current one, but only for the threshold the author saw.
      const current=(await api(path)).story;
      if(of(current)!==shown)throw new Error(t('conflict.story_changed'));
      await api(path+'/fact-threshold',json('PUT',{value:wanted,expected_revision:current.revision}));
      document.dispatchEvent(new CustomEvent('fact-threshold-changed'));
      notice(msg('facts.ui.threshold_saved'));
    }catch(error){notice(error.message,'error')}
    try{await load();input.focus()}catch(error){notice(error.message,'error');input.disabled=false}
  });
  load().catch(error=>notice(error.message,'error'));
}
