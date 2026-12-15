// R20-WORKSPACE: the label of the open material over the editor. A narrow toolbar cuts it with an ellipsis, so the
// same render also feeds its tooltip; both re-render on a locale switch. Every writer of the label goes through here.
import {uiText,uiAttr} from './i18n.js';

export function setMaterialLabel(render){
  const label=document.querySelector('#current-kind');
  uiText(label,'textContent',render);
  uiAttr(label,'title',render);
}
