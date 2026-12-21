import {t,formatNumber,uiText,uiAttr} from './i18n.js';
// LIBRARY-CARDS: the words and the «complete» and «valid» marks arrive after the page is shown, in one request.
const DASH='—',WAIT='…';

function setMark(card,name,key,on=false){
  const mark=card.querySelector(`[data-mark="${name}"]`);
  mark.classList.toggle('is-on',on);
  for(const attribute of ['title','aria-label'])uiAttr(mark,attribute,()=>t(key));
}
function setWords(card,value){
  const target=Number(card.dataset.targetWords),number=typeof value==='number';
  uiText(card.querySelector('.card-words'),'textContent',()=>t('library.words',{p0:number?formatNumber(value):value,p1:formatNumber(target)}));
  card.querySelector('.card-bar > span').style.width=(number?Math.min(100,value/target*100):0)+'%';
}
function show(card,item){
  if(!item||item.error){setWords(card,DASH);for(const name of ['complete','valid'])setMark(card,name,'library.mark.failed');return}
  setWords(card,item.words);
  for(const name of ['complete','valid'])setMark(card,name,'library.mark.'+(item[name]?'':'not_')+name,item[name]);
}
// A cover that did not load leaves no broken picture and no empty column.
function dropBrokenCover(image){
  const drop=()=>{image.closest('.card-link').classList.remove('has-cover');image.remove()};
  if(image.complete&&!image.naturalWidth)drop();else image.addEventListener('error',drop);
}

export async function installLibraryCards({api,document,window}){
  // A page restored by «Back» shows the state before the visit to the book (cover, publication, title), so it is loaded again.
  window.addEventListener('pageshow',event=>{if(event.persisted)window.location.reload()});
  const cards=[...document.querySelectorAll('[data-story-card]')];
  if(!cards.length)return;
  for(const card of cards)setWords(card,WAIT);
  document.querySelectorAll('.card-cover').forEach(dropBrokenCover);
  let items=[];
  try{items=(await api('/api/library/cards')).cards}catch{/* every card says it could not be counted */}
  const byId=new Map(items.map(item=>[item.story_id,item]));
  for(const card of cards)show(card,byId.get(card.dataset.storyCard));
}
