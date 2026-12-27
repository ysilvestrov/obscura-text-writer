// LIBRARY-PUBLISH (PUBLISH-001/002): the «Бібліотека» block of the publication page.
// The server judges and sends one snapshot of the saved card; this block shows its state, asks the age confirmations
// and never sees the token: the token block is the SECURITY-002 key block under a fixed name.
import {mountProviderKey} from './provider-key.js';
import {mountLibraryStats} from './library-stats.js';

export const TOKEN_NAME='OBSCURA_LIBRARY_TOKEN';
const COVER_RATINGS=new Set(['16+','18+']);
const TOKEN_TEXTS={'keys.field.label':'library_publish.token.label','keys.field.hint':'library_publish.token.hint','keys.save':'library_publish.token.save',
  'keys.delete':'library_publish.token.delete','keys.saved':'library_publish.token.saved','keys.deleted':'library_publish.token.deleted',
  'keys.status.none':'library_publish.token.status.none','keys.status.store':'library_publish.token.status.store','keys.status.env':'library_publish.token.status.env',
  'keys.status.env_and_store':'library_publish.token.status.env_and_store','keys.status.unavailable':'library_publish.token.status.unavailable'};

export function mountLibrary(host,{storyId,request,ask,i18n}){
  const {t,uiText,diagnostic,formatDate}=i18n;
  const base=`/api/stories/${encodeURIComponent(storyId)}/library`;
  const make=(tag,className='',props={})=>Object.assign(document.createElement(tag),className?{className}:{},props);
  const say=(element,render)=>uiText(element,'textContent',render);

  const stateLine=make('p','library-state'),link=make('a','library-link',{target:'_blank',rel:'noopener',hidden:true});
  say(link,()=>t('library_publish.open'));
  const issuesBox=make('div','library-issues-box',{hidden:true}),issuesTitle=make('p','muted'),issueList=make('ul','library-issues');
  say(issuesTitle,()=>t('library_publish.issues_title'));issuesBox.append(issuesTitle,issueList);
  const confirmation=(name,key)=>{
    const label=make('label','checkbox library-'+name+'-confirm',{hidden:true}),input=make('input','library-'+name+'-input',{type:'checkbox'}),caption=make('span');
    say(caption,()=>t(key));label.append(input,caption);return {label,input};
  };
  const cover=confirmation('cover','library_publish.confirm_cover'),erotica=confirmation('erotica','library_publish.confirm_erotica');
  const actions=make('div','actions'),publish=make('button','library-publish',{type:'button'}),unpublish=make('button','secondary library-unpublish',{type:'button'});
  say(unpublish,()=>t('library_publish.unpublish'));actions.append(publish,unpublish);
  const status=make('p','library-status');status.setAttribute('role','status');

  const details=make('details','library-connection'),summary=make('summary');say(summary,()=>t('library_publish.connection'));
  const urlLabel=make('label'),urlCaption=make('span'),url=make('input','library-url',{type:'url',spellcheck:false}),urlHint=make('small');
  say(urlCaption,()=>t('library_publish.url'));say(urlHint,()=>t('library_publish.url_hint'));urlLabel.append(urlCaption,url,urlHint);
  const urlActions=make('div','actions'),urlSave=make('button','secondary library-url-save',{type:'button'});
  say(urlSave,()=>t('library_publish.url_save'));urlActions.append(urlSave);
  const tokenName=make('input','',{type:'hidden',value:TOKEN_NAME,hidden:true}),tokenHost=make('div','library-token');
  details.append(summary,urlLabel,urlActions,tokenName,tokenHost);
  host.append(stateLine,link,issuesBox,cover.label,erotica.label,actions,status);
  const stats=mountLibraryStats(host,{storyId,request,i18n});
  host.append(details);

  let view=null,busy=false,savingUrl=false,reads=0,rating,coverKey;
  const report=render=>say(status,render);
  const failed=error=>{const text=error?.data?.error??error?.message;report(()=>diagnostic(text))};

  function draw(){
    const needsCover=COVER_RATINGS.has(view?.age_rating),adult=view?.age_rating==='18+';
    cover.label.hidden=!needsCover;erotica.label.hidden=!adult;
    cover.input.disabled=erotica.input.disabled=busy;
    publish.disabled=busy||!view||view.issues.length>0||(needsCover&&!cover.input.checked)||(adult&&!erotica.input.checked);
    unpublish.disabled=busy||!view;
    urlSave.disabled=savingUrl;
  }
  function showIssues(issues){
    issueList.replaceChildren(...issues.map(issue=>{const item=make('li');say(item,()=>diagnostic(issue));return item}));
    issuesBox.hidden=!issues.length;
  }
  function show(next){
    view=next;
    // Another rating, or for the cover another card, takes the confirmations the server remembers for it; the same one
    // keeps what the author ticked.
    const rated=next.age_rating!==rating;
    if(rated||next.cover_key!==coverKey)cover.input.checked=next.confirmed.age_neutral_cover;
    if(rated)erotica.input.checked=next.confirmed.not_erotica;
    rating=next.age_rating;coverKey=next.cover_key;
    const published=next.published;
    say(stateLine,()=>published?t('library_publish.state_published',{p0:formatDate(published.published_at),p1:formatDate(published.updated_at)}):t('library_publish.not_published'));
    link.hidden=!published;link.href=published?published.url:'';
    say(publish,()=>t(published?'library_publish.republish':'library_publish.publish'));
    stats.setPublished(published);
    showIssues(next.issues);
    if(document.activeElement!==url)url.value=next.connection.url;
    draw();
  }
  // A publication or removal on its way owns the state: a read never starts over it, and an older read never lands after it.
  async function refresh(){
    if(busy)return;
    const mine=++reads;
    try{const next=await request(base);if(mine===reads&&!busy)show(next)}
    catch(error){if(mine===reads&&!busy)failed(error)}
  }
  async function act(method,body,pendingKey,doneKey){
    if(busy)return;
    reads++;busy=true;draw();report(()=>t(pendingKey));
    let refused=false;
    try{
      show(await request(base,{method,...(body?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})}));
      report(()=>t(doneKey));
    }catch(error){
      const issues=error?.data?.issues;
      // A refused removal is not about the book being ready: its one reason (no token) goes to the status line.
      if(Array.isArray(issues)&&method==='DELETE'){refused=true;report(()=>diagnostic(issues[0]))}
      else if(Array.isArray(issues)){refused=true;view={...view,issues};showIssues(issues);report(()=>t('library_publish.refused'))}
      else failed(error);
    }finally{busy=false;draw()}
    // A refusal may come from a book changed elsewhere (a higher rating asks for checkboxes this view does not show yet).
    if(refused)await refresh();
  }
  publish.onclick=()=>act('POST',{age_neutral_cover:cover.input.checked,not_erotica:erotica.input.checked,cover_key:view.cover_key},'library_publish.publishing',
    view?.published?'library_publish.republished':'library_publish.published');
  unpublish.onclick=async()=>{
    if(busy||!view||!await ask(t('library_publish.unpublish_confirm')))return;
    await act('DELETE',null,'library_publish.unpublishing','library_publish.unpublished');
  };
  for(const box of [cover.input,erotica.input])box.addEventListener('change',draw);
  urlSave.onclick=async()=>{
    if(savingUrl)return;
    savingUrl=true;draw();
    try{
      const saved=await request('/api/library/connection',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:url.value})});
      url.value=saved.url;if(view)view={...view,connection:saved};report(()=>t('library_publish.url_saved'));
    }catch(error){failed(error)}
    finally{savingUrl=false;draw()}
  };
  // A saved or deleted token changes the «set the token» issue: read the state again after each write.
  const keyRequest=async(target,options)=>{const answer=await request(target,options);if(options?.method)void refresh();return answer};
  const token=mountProviderKey(tokenHost,{nameField:tokenName,i18n:{t,uiText,diagnostic},request:keyRequest,texts:TOKEN_TEXTS});
  draw();
  void refresh();void token.refresh();
  return {refresh};
}
