// ONBOARDING-WIZARD: the library invite of an install with books; «Закрити» hides it for good (PUT /api/onboarding/state).
import {api,json,notice} from "/static/api.js";

export function installInvite(document=globalThis.document){
  const box=document.querySelector('#welcome-invite'),close=document.querySelector('#welcome-invite-close');
  if(!box||!close)return;
  close.addEventListener('click',async()=>{
    try{
      const {record}=await api('/api/onboarding/state');
      await api('/api/onboarding/state',json('PUT',{expected_revision:record.revision,dismissed:true}));
      box.remove();
    }catch(error){notice(error.message,'error')}
  });
}
