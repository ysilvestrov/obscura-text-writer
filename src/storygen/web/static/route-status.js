// ONBOARDING-ROUTE: the «Типові моделі не застосовано: <причина>» line in the story settings and in the workspace. The
// reason is the server's (GET /api/stories/{id}/route-status); «Застосувати ще раз» applies the route again and the line
// goes away once the server answers with no failure.
import {api,json,notice} from "/static/api.js";
import {t,uiText,diagnostic} from "/static/i18n.js";

export function installRouteStatus({document=globalThis.document}={}){
  const line=document.querySelector('#route-status'),storyId=document.querySelector('[data-story-id]')?.dataset.storyId;
  if(!line||!storyId)return null;
  const text=document.querySelector('#route-status-text'),button=document.querySelector('#route-status-apply');
  const path=`/api/stories/${encodeURIComponent(storyId)}`;
  function draw(failed){
    line.hidden=!failed;
    uiText(text,'textContent',()=>failed?t('route_status.failed',{p0:diagnostic(failed)}):'');
  }
  button.addEventListener('click',async()=>{
    button.disabled=true;
    try{
      const {failed}=await api(`${path}/route/apply`,json('POST',{}));
      draw(failed);
      if(!failed)notice(t('route_status.applied'));
    }catch(error){notice(error.message,'error')}finally{button.disabled=false}
  });
  const ready=api(`${path}/route-status`,{fresh:true}).then(({failed})=>draw(failed)).catch(()=>{/* the line stays hidden */});
  return {ready};
}

installRouteStatus();
