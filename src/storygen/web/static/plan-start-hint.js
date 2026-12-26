// STORY-TIME: the note above the saved scene plan whose «Початок:» line the app cannot read (#649).
import {t,uiText} from './i18n.js';
import {state} from './editor.js';

const hint=document.querySelector('#plan-start-hint');
function render(){
  // From the story view: the answer of a save has no such field.
  const value=state.mode==='plan'&&state.view?.scenes?.find(scene=>scene.id===state.scene?.id)?.start_unrecognized;
  hint.hidden=!value;
  uiText(hint,'textContent',()=>value?t('scene.start_unrecognized',{p0:value}):'');
}
for(const event of ['editor-state-changed','scene-selected','story-refreshed'])document.addEventListener(event,render);
render();
