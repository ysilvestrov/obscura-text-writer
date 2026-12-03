import {t,msg,uiText} from './i18n.js';
// FACT-CHECK-S11: the confidence threshold of the story. It saves when the slider stops and starts nothing.
const STANDARD=80;
export function installFactThreshold({api,json,notice,document,storyId,delay=500}){
  const form=document.querySelector('#fact-threshold-form'),input=document.querySelector('#fact-threshold'),value=document.querySelector('#fact-threshold-value');
  if(!form||!input||!storyId)return;
  const path=`/api/stories/${encodeURIComponent(storyId)}`;
  let shown=null,timer=null,busy=false;
  const of=story=>story.fact_threshold??STANDARD;  // the standard value is not stored
  const draw=()=>uiText(value,'textContent',()=>t('facts.ui.threshold',{p0:input.value}));
  async function load(){shown=of((await api(path)).story);input.value=String(shown);draw();input.disabled=false}
  form.addEventListener('submit',event=>event.preventDefault());
  input.addEventListener('input',draw);
  async function save(){
    timer=null;
    if(busy){later();return}
    const wanted=Number(input.value);
    if(shown==null||wanted===shown)return;
    busy=true;
    let failed=false;
    try{
      // Other settings bump the story revision; take the current one, but only for the threshold the author saw.
      const current=(await api(path)).story;
      if(of(current)!==shown)throw new Error(t('conflict.story_changed'));
      await api(path+'/fact-threshold',json('PUT',{value:wanted,expected_revision:current.revision}));
      shown=wanted;
      document.dispatchEvent(new CustomEvent('fact-threshold-changed'));
      notice(msg('facts.ui.threshold_saved'));
    }catch(error){failed=true;notice(error.message,'error')}
    if(failed)await load().catch(error=>notice(error.message,'error'));  // the author chooses again from the current value
    busy=false;
  }
  // A keyboard step is a change too: a row of steps is one save, and the slider keeps the focus and the next steps.
  const later=()=>{clearTimeout(timer);timer=setTimeout(()=>void save(),delay)};
  input.addEventListener('change',later);
  input.addEventListener('blur',()=>{if(timer!=null){clearTimeout(timer);void save()}});
  load().catch(error=>notice(error.message,'error'));
}
