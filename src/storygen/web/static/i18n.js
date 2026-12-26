import catalogs from './i18n.json' with {type:'json'};
const supported=new Set(['uk','en']);
export function chooseLocale(preference,languages=''){
  if(supported.has(preference))return preference;
  const candidates=String(languages).split(',').map((part,index)=>{const [tag,...rest]=part.trim().toLowerCase().split(';'),q=rest.find(p=>p.trim().startsWith('q='));return {lang:tag.split('-')[0],quality:q===undefined?1:Number(q.trim().slice(2)),index}}).filter(p=>supported.has(p.lang)&&p.quality>0&&p.quality<=1).sort((a,b)=>b.quality-a.quality||a.index-b.index);
  return candidates[0]?.lang||'uk';
}
function preference(){try{return globalThis.document?.cookie?.split(';').map(p=>p.trim()).find(p=>p.startsWith('obscura_locale='))?.slice(15)}catch{return null}}
let locale=globalThis.document?.documentElement?chooseLocale(preference(),globalThis.document.documentElement.lang||globalThis.navigator?.languages?.join(',')||''):'uk';
const bindings=new Set(),byElement=new WeakMap();
let tracking=null;
const depend=()=>{if(tracking)tracking.localized=true};
export const getLocale=()=>{depend();return locale};
class LiveLabel{constructor(render){this.render=render}toString(){return String(this.render())}[Symbol.toPrimitive](){return this.toString()}}
export const msg=(key,params={})=>new LiveLabel(()=>t(key,params));
export const live=render=>new LiveLabel(render);
export const labelEntries=object=>Object.keys(object).map(key=>[key,new LiveLabel(()=>object[key])]);
export function t(key,params={}){depend();const value=catalogs[locale]?.[key]??catalogs.uk[key]??key;return value.replace(/{(p\d+)}/g,(whole,name)=>Object.hasOwn(params,name)?String(params[name]):whole)}
const exactDiagnostics=new Map(),diagnosticPatterns=[];
const escapePattern=text=>text.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
for(const key of Object.keys(catalogs.uk))for(const value of [catalogs.uk[key],catalogs.en[key]]){
  const names=[...value.matchAll(/{(p\d+)}/g)].map(match=>match[1]);
  if(!names.length){exactDiagnostics.set(value,key);continue}
  if(key.startsWith('composed.'))continue; // only `composed` reads them: as patterns they fit foreign texts
  const parts=value.split(/{p\d+}/g),weight=parts.join('').length;
  if(weight>=8)diagnosticPatterns.push({pattern:new RegExp('^'+parts.map(escapePattern).join('([\\s\\S]*?)')+'$'),key,names,weight});
}
diagnosticPatterns.sort((a,b)=>b.weight-a.weight);
// Catalog parameters that hold another application diagnostic (a place in the editor DOCX, a scene's failure reason); as in localization.py.
const nestedParams=key=>key.startsWith('editor_import.server.reader.at.')?['p0']:key==='editor_import.server.scene.not_imported'?['p1']:key==='memory_facts.server.skipped_reason'?['p0']:key==='place_setting.server.scene_warning'?['p1']:['generation.no_retry_tail','generation.retry_failed_tail','generation.original_kept','literary.server.too_large','link_fix.server.saved'].includes(key)?['p0']:key==='editor.stopped_failed'?['p3']:[];
// Catalog parameters that hold a "; "-joined list of other diagnostics, in either locale; as in localization.py. A list
// breaks only between the end of one reason and the start of the next: a character name may hold "; " and quotes.
const listParams={'rating.guard.participants':['p1',/(?<=молодший за 18|не має вказаного віку|на час сцени|«Першу сцену доступності»\)|is under 18|has no age specified|at the time of the scene|“First available scene”\)); (?=персонаж «|вік персонажа «|і ще \d+$|character “|the age of character “|and \d+ more$)/]};
// «і ще N» is too short for the patterns.
const listItem=item=>{const more=item.match(/^(?:і ще (\d+)|and (\d+) more)$/);return more?t('rating.guard.more',{p0:more[1]??more[2]}):diagnostic(item)};
// `{p0}: {p1}` keys, too short for the patterns: p0 is author text, p1 one of the listed exact diagnostics; as in localization.py.
const suffixParams={'manuscript_import.server.scene_warning':['manuscript_import.server.long_paragraph','manuscript_import.server.does_not_fit']};
function suffixed(text){
  for(const[key,inner]of Object.entries(suffixParams))for(const name of inner)for(const value of [catalogs.uk[name],catalogs.en[name]]){
    const tail=': '+value;
    if(text.endsWith(tail)&&text.length>tail.length)return t(key,{p0:text.slice(0,-tail.length),p1:t(name)});
  }
  return null;
}
// The catalog key of a whole, parameterless diagnostic in either locale; null for any other text.
export function diagnosticKey(text){return typeof text==='string'&&exactDiagnostics.get(text)||null}
// The text before «Повтор після паузи теж не вдався.»: `retry_failed_text` ends a diagnostic without a stop with one; as in localization.py.
function retriedBody(text){
  const translated=diagnostic(text);
  return translated===text&&text.endsWith('.')&&text.length>1?diagnostic(text.slice(0,-1))+'.':translated;
}
// R24-MESSAGES-S03: messages built from several reasons joined with «; » or from a nested one, arriving in Ukrainian; as in
// localization.py. The shared samples are in tests/web/js/composed_texts.json.
const NUMBER='(\\d+)',WORD='([^\\s;]+)'; // WORD: an open-ended last parameter
const elementLimit=1500; // the longest real element is four titles of 200 characters and its own words
const castStart=/; (?=Невідомий персонаж: |Неоднозначне ім’я: )/;
const castItems=[['composed.cast.unknown',{}],['composed.cast.ambiguous',{}]];
const orderItems=[['composed.order.no_arc',{p0:NUMBER}],['composed.order.meeting',{p0:NUMBER}],['composed.order.backwards',{p0:NUMBER,p3:NUMBER}]];
const reasonLabels=[['memory.violation.path.response',{}],...['memory.violation.path.operation','composed.edit','memory.violation.path.add','memory.violation.path.change',
  'memory.violation.path.core','memory.violation.path.threads'].map(key=>[key,{p0:NUMBER}]),['memory.violation.path.element',{p0:'([!-~]+)',p1:NUMBER}]];
const evaluatorItems=[...['d_2f8697e21c8a','d_8fc19c62f5b9','d_9a23916bd681','d_cd521c298351'].map(key=>[key,{p0:WORD}]),
  ['d_f9bc86445267',{}],['models.missing_in_catalog',{}],['models.not_uncensored',{}]];
const roleErrors=[['Помилка Стиліста: ','Copyeditor error: '],['Помилка Драматурга: ','Plotter error: '],['Помилка пам’яті: ','Memory error: ']];
const templates=new Map();
// The Ukrainian catalog text as a pattern; `shapes` narrows single parameters.
function matchTemplate(key,shapes,text,label=false){
  const id=key+(label?':':'');let template=templates.get(id);
  if(!template){
    const parts=catalogs.uk[key].split(/{(p\d+)}/);
    template={names:parts.filter((_,index)=>index%2),
      pattern:new RegExp('^'+parts.map((part,index)=>index%2?shapes[part]??'([\\s\\S]*?)':escapePattern(part)).join('')+(label?': ':'$'))};
    templates.set(id,template);
  }
  const match=template.pattern.exec(text);
  return match&&{params:Object.fromEntries(template.names.map((name,index)=>[name,match[index+1]])),length:match[0].length};
}
function anyOf(items,text){
  for(const[key,shapes]of items){const match=matchTemplate(key,shapes,text);if(match)return t(key,match.params)}
  return null;
}
const exactReason=text=>exactDiagnostics.has(text)?t(exactDiagnostics.get(text)):null;
// [label: ][path: ]reason, where the reason is a whole catalog text and the path a word of the answer's schema.
function labelledReason(text){
  let head='';
  for(const[key,shapes]of reasonLabels){
    const match=matchTemplate(key,shapes,text,true);
    if(match){head=t(key,match.params)+': ';text=text.slice(match.length);break}
  }
  const path=/^[!-~]+: /.exec(text);
  if(path){head+=path[0];text=text.slice(path[0].length)}
  const reason=exactReason(text);
  return reason===null?null:head+reason;
}
// Translate a «; » list element by element: the shortest run of fragments that is a known element, so a separator inside
// a title does not break it. An unknown fragment refuses the whole text (strict) or stays as it is.
function elements(text,element,{strict,span=Infinity}){
  const fragments=text.split('; '),result=[];let known=false,start=0;
  while(start<fragments.length){
    let candidate=fragments[start],end=start+1,translated=element(candidate);
    while(translated===null&&end<fragments.length&&end-start<span){
      candidate+='; '+fragments[end++];
      if([...candidate].length>elementLimit)break; // characters, as in Python, not UTF-16 units
      translated=element(candidate);
    }
    if(translated!==null){result.push(translated);known=true;start=end}
    else if(strict)return null;
    else result.push(fragments[start++]);
  }
  return known?result.join('; '):null;
}
function composed(text){
  const cast=matchTemplate('composed.cast',{},text);
  if(cast){
    const items=cast.params.p0.split(castStart).map(item=>anyOf(castItems,item));
    return items.includes(null)?null:t('composed.cast',{p0:items.join('; ')});
  }
  for(const[key,shapes,list]of [['composed.violations.one',{},'p0'],['composed.violations.few',{p0:NUMBER},'p1'],['composed.violations.many',{p0:NUMBER},'p1']]){
    const match=matchTemplate(key,shapes,text);
    if(match){const listed=elements(match.params[list],labelledReason,{strict:true});return listed===null?null:t(key,{...match.params,[list]:listed})}
  }
  for(const[prefix,translated]of roleErrors)if(text.startsWith(prefix)){
    const rest=text.slice(prefix.length),body=composed(rest)??elements(rest,labelledReason,{strict:true});
    return body===null?null:translated+body;
  }
  const unconfirmed=matchTemplate('d_c0b6c0b698bc',{},text);
  if(unconfirmed){
    const{p0}=unconfirmed.params;
    return t('d_c0b6c0b698bc',{p0:elements(p0,item=>exactReason(item)??anyOf(evaluatorItems,item),{strict:false,span:5})??diagnostic(p0)});
  }
  const failed=matchTemplate('composed.evaluator',{p0:'(\\w+)'},text);
  if(failed)return t('composed.evaluator',{p0:failed.params.p0,p1:retriedBody(failed.params.p1)});
  if(/^Сцена \d+ «/.test(text)){
    const more=matchTemplate('composed.order.more',{p1:NUMBER},text);
    const listed=elements(more?more.params.p0:text,item=>anyOf(orderItems,item),{strict:true});
    if(listed!==null)return more?t('composed.order.more',{p0:listed,p1:more.params.p1}):listed;
  }
  return null;
}
export function diagnostic(text){
  if(typeof text!=='string')return text;
  const http=text.length<=6000&&text.match(/^HTTP (\d{3}): ([\s\S]+) (?:Автоматичного повтору немає|No automatic retry)\.$/);
  if(http)return t('generation.http_failure',{p0:http[1],p1:diagnostic(http[2])});
  const retry=text.length<=6000&&text.match(/^([\s\S]+) (?:Автоматичного повтору немає|No automatic retry)\.$/);
  if(retry)return t('generation.no_retry',{p0:diagnostic(retry[1])});
  // RUN-AUTO-RETRY: a failed automatic retry ends the run error with its own sentence (`worker.py::retry_failed_text`).
  const httpFailed=text.length<=6000&&text.match(/^HTTP (\d{3}): ([\s\S]+) (?:Повтор після паузи теж не вдався|The retry after a pause failed too)\.$/);
  if(httpFailed)return t('generation.http_retry_failed',{p0:httpFailed[1],p1:retriedBody(httpFailed[2])});
  const failed=text.length<=6000&&text.match(/^([\s\S]+) (?:Повтор після паузи теж не вдався|The retry after a pause failed too)\.$/);
  if(failed)return t('generation.retry_failed_after',{p0:retriedBody(failed[1])});
  if(exactDiagnostics.has(text))return t(exactDiagnostics.get(text));
  const whole=text.length<=6000&&getLocale()==='en'?composed(text):null;
  if(whole!==null)return whole;
  if(text.length<=6000)for(const entry of diagnosticPatterns){const match=entry.pattern.exec(text);if(match){const params=Object.fromEntries(entry.names.map((name,index)=>[name,match[index+1]]));const list=listParams[entry.key];if(list)params[list[0]]=params[list[0]].split(list[1]).map(listItem).join('; ');for(const name of nestedParams(entry.key))params[name]=diagnostic(params[name]);return t(entry.key,params)}}
  const suffix=text.length<=6000?suffixed(text):null;
  if(suffix!==null)return suffix;
  for(const[uk,en]of [['Некоректні дані: ','Invalid data: '],...roleErrors])for(const prefix of [uk,en])if(text.startsWith(prefix))return (getLocale()==='en'?en:uk)+diagnostic(text.slice(prefix.length));
  return text;
}
// A run warning holds one warning per line (merge_warnings): translate each line alone, so two warnings never match one pattern.
export function diagnosticLines(text){return typeof text==='string'&&text.includes('\n')?text.split('\n').map(diagnostic).join('\n'):diagnostic(text)}
function remember(element,property,render,attribute=false){
  let entries=byElement.get(element);if(!entries){entries=new Map();byElement.set(element,entries)}
  const key=(attribute?'attr:':'')+property;let entry=entries.get(key);
  const previous=tracking,reads={localized:false};tracking=reads;let value;
  try{value=String(render())}finally{tracking=previous}
  // Raw manuscript, partial streams and clearing writes never participate in localization.
  if(reads.localized){if(!entry){entry={element:new WeakRef(element),property,attribute,render};entries.set(key,entry);bindings.add(entry)}else entry.render=render}
  else if(entry){bindings.delete(entry);entries.delete(key);entry=null}
  if(attribute){if(element.getAttribute?.(property)!==value)element.setAttribute(property,value)}else if(element[property]!==value)element[property]=value;
  if(entry&&!attribute&&property==='textContent')entry.textNode=element.firstChild?.nodeType===3?element.firstChild:null;
  return value;
}
export const uiText=(element,property,render)=>remember(element,property,render);
export const uiAttr=(element,property,render)=>remember(element,property,render,true);
export function bindMarked(root,params={}){
  if(!root?.querySelectorAll)return;
  const elements=[...(root.matches?.('[data-i18n],[data-i18n-attrs],[data-i18n-title-prefix]')?[root]:[]),...root.querySelectorAll('[data-i18n],[data-i18n-attrs],[data-i18n-title-prefix]')];
  for(const el of elements){if(el.dataset.i18nTitlePrefix)uiText(el,'textContent',()=>t(el.dataset.i18nTitlePrefix)+' '+el.dataset.uiTitleAuthor+' — Obscura');if(el.dataset.i18n)uiText(el,'textContent',()=>t(el.dataset.i18n,params));if(el.dataset.i18nAttrs)for(const[property,key]of Object.entries(JSON.parse(el.dataset.i18nAttrs)))uiAttr(el,property,()=>t(key))}
}
export function uiHTML(element,markup,params={}){element.innerHTML=markup;bindMarked(element,params);return markup}
export function uiInsertHTML(element,position,markup,params={}){element.insertAdjacentHTML(position,markup);bindMarked(element,params)}
export function setLocale(next){
  if(!supported.has(next))throw new Error('Unsupported UI locale');locale=next;
  const doc=globalThis.document;
  if(doc?.documentElement){doc.documentElement.lang=next;doc.cookie='obscura_locale='+next+'; Path=/; Max-Age=31536000; SameSite=Strict'}
  for(const entry of bindings){const el=entry.element.deref();if(!el){bindings.delete(entry);continue}if(el.isConnected===false)continue;const value=entry.render();if(entry.attribute){if(el.getAttribute?.(entry.property)!==String(value))el.setAttribute(entry.property,value)}else if(entry.property==='textContent'&&entry.textNode?.parentNode===el){if(entry.textNode.nodeValue!==String(value))entry.textNode.nodeValue=String(value)}else if(entry.property==='textContent'&&el.childNodes?.length){continue}else if(el[entry.property]!==String(value))el[entry.property]=String(value)}
  if(typeof doc?.dispatchEvent==='function'&&typeof CustomEvent!=='undefined')doc.dispatchEvent(new CustomEvent('ui-locale-changed',{detail:{locale:next}}));
  for(const button of doc?.querySelectorAll?.('[data-ui-locale]')||[])button.setAttribute('aria-pressed',String(button.dataset.uiLocale===next));
}
export const formatNumber=value=>new Intl.NumberFormat(getLocale()==='en'?'en-US':'uk-UA').format(value);
export const formatDate=value=>new Intl.DateTimeFormat(locale==='en'?'en-GB':'uk-UA',{dateStyle:'medium',timeStyle:'short'}).format(new Date(value));
// A calendar day `YYYY-MM-DD`, the same day in every time zone.
export const formatDay=value=>new Intl.DateTimeFormat(getLocale()==='en'?'en-GB':'uk-UA',{dateStyle:'medium',timeZone:'UTC'}).format(new Date(value));
if(globalThis.document?.documentElement){
  bindMarked(document);
  for(const button of document.querySelectorAll('[data-ui-locale]')){button.setAttribute('aria-pressed',String(button.dataset.uiLocale===locale));button.addEventListener('click',()=>setLocale(button.dataset.uiLocale))}
}
