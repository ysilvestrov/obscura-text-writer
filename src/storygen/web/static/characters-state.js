import {t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML} from './i18n.js';
export class CharacterBuffer{
  cards=[];revision=null;dirty=false;saving=false;epoch=0;loadToken=0;previewToken=0;
  beginLoad(){return ++this.loadToken}
  loaded(data,token){
    if(token!==this.loadToken||this.dirty||this.saving)return false;
    this.cards=structuredClone(data.cards);this.revision=data.revision;this.epoch++;return true;
  }
  changed(){this.dirty=true;this.epoch++;this.loadToken++}
  beginSave(){
    if(this.saving)throw new Error(t("m_01f186c728c3"));
    this.saving=true;this.loadToken++;return {epoch:this.epoch,cards:structuredClone(this.cards),expected_revision:this.revision};
  }
  saved(data,snapshot){
    this.saving=false;
    if(this.epoch!==snapshot.epoch)return false;
    this.cards=structuredClone(data.cards);this.revision=data.revision;this.dirty=false;this.epoch++;return true;
  }
  failed(){this.saving=false}
  previewRequest(scene_id){return {token:++this.previewToken,epoch:this.epoch,scene_id}}
  previewCurrent(request,scene_id){return request.token===this.previewToken&&request.epoch===this.epoch&&request.scene_id===scene_id}
}

// CHARACTER-TIME-S04 (#75): card search. The name rule mirrors characters/names.py (CHARACTER-NAMES); a test keeps them equal.
const OTHER_NAMES=/^(?:інше\s+ім['’ʼ]я|інші\s+імена|також\s+відом(?:ий|а|і)\s+як|other\s+names?|also\s+known\s+as|aka)\s*:\s*(.*)$/iu;
// Upper then lower case, and one sigma: as Python casefold() does («Straße» = «STRASSE»).
export function normalizeName(value){
  return String(value||'').normalize('NFKC').toUpperCase().toLowerCase().replace(/ς/g,'σ').replace(/[’ʼ]/g,"'").split(/\s+/).filter(Boolean).join(' ').replace(/\.+$/,'');
}
// The value of an inherited field: the label ends on its first line. A bare «Протагоніст» has no colon, so all of it is the value.
export function fieldValue(text){
  const colon=text.split('\n',1)[0].indexOf(':');
  return text.slice(colon+1).replace(/^[\s*_]+/,'').trimEnd();
}
function plainLine(line){return line.replace(/\*\*|__|\*/g,'').trim().replace(/^[\s\-—–]+/,'').trim()}
// Same line boundaries as Python str.splitlines() in characters/names.py.
const LINE_BREAK=/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;
function splitNames(value){
  const chars=[...value],spans=[],stack=[];
  chars.forEach((char,index)=>{if(char==='(')stack.push(index);else if(char===')'&&stack.length){const start=stack.pop();if(!stack.length)spans.push([start,index+1])}});
  const names=[];let start=0;
  chars.forEach((char,index)=>{if((char===','||char===';')&&!spans.some(([left,right])=>left<=index&&index<right)){names.push(chars.slice(start,index).join(''));start=index+1}});
  names.push(chars.slice(start).join(''));
  return names.map(name=>name.trim().replace(/\.+$/,'').trim()).filter(name=>name&&/[\p{L}\p{N}]/u.test(name));
}
export function cardNames(card){
  const names=[card.name||'',...(card.entries||[]).flatMap(entry=>String(entry.text||'').split(LINE_BREAK).flatMap(line=>{const match=OTHER_NAMES.exec(plainLine(line));return match?splitNames(match[1]):[]}))];
  const seen=new Set();return names.filter(name=>{const key=normalizeName(name);if(!name||seen.has(key))return false;seen.add(key);return true});
}
export function cardMatches(card,query){
  const wanted=normalizeName(query);
  if(!wanted||!String(card.name||'').trim())return true;
  return cardNames(card).some(name=>normalizeName(name).includes(wanted));
}
// At most five names, then «+K».
export const shortNames=names=>[...names.slice(0,5),...(names.length>5?[`+${names.length-5}`]:[])].join(', ');
export function findTarget(cards,query){
  const wanted=normalizeName(query);
  const exact=cards.findIndex(card=>wanted&&cardNames(card).some(name=>normalizeName(name)===wanted));
  return exact>=0?exact:cards.findIndex(card=>cardMatches(card,query));
}

// CHARACTER-TIME-S05: the cards the page may hide — copied from an earlier book, outside the plan (the server's list),
// without a detail of the author's own and without an unsaved edit.
export function outsideCards(cards,loaded,outsideIds){
  const outside=new Set(outsideIds),before=new Map(loaded.filter(card=>outside.has(card.id)).map(card=>[card.id,JSON.stringify(card)]));
  return new Set(cards.filter(card=>outside.has(card.id)&&card.entries.every(entry=>entry.inherited)&&JSON.stringify(card)===before.get(card.id)));
}
// Cards that share their main name: only the ID tells them apart in a plan.
export function namesakes(cards){
  const byName=Map.groupBy(cards.filter(card=>card.name?.trim()),card=>normalizeName(card.name));
  return new Set([...byName.values()].filter(group=>group.length>1).flat());
}
