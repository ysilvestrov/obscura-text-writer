// A small DOM for the fact dialog, panel and threshold: text only (innerHTML throws), focus and events.
export class Node {
  constructor(tag=''){this.tag=tag;this.tagName=tag.toUpperCase();this.children=[];this.parent=null;this.dataset={};this.listeners={};this.attributes={};this.style={};this.hidden=false;this.disabled=false;this.checked=false;this.open=false;this.value='';this.className='';this.id='';this.own='';this.isConnected=true;this.classList={toggle(){}}}
  get textContent(){return this.own+this.children.map(c=>c.textContent).join('')}
  set textContent(v){this.own=String(v);this.children=[]}
  set innerHTML(_){throw Error('Author text may not become HTML')}
  append(...items){for(const item of items){if(typeof item==='string'){const n=new Node('#text');n.own=item;this.children.push(n)}else{item.parent=this;this.children.push(item)}}}
  replaceChildren(...items){for(const c of this.children)c.drop?.();this.children=[];this.own='';this.append(...items)}
  drop(){this.isConnected=false;for(const c of this.children)c.drop()}
  setAttribute(k,v){this.attributes[k]=String(v)} getAttribute(k){return this.attributes[k]??null} removeAttribute(k){delete this.attributes[k]}
  addEventListener(name,fn){(this.listeners[name]??=[]).push(fn)}
  fire(name,detail={}){for(const fn of this.listeners[name]||[])fn({target:this,preventDefault(){},...detail})}
  click(){if(!this.disabled){this.onclick?.({target:this});this.fire('click')}}
  showModal(){this.open=true} close(){if(this.open){this.open=false;this.fire('close')}}
  focus(){if(!this.disabled&&this.isConnected)this.doc.activeElement=this}
  closest(sel){for(let n=this;n;n=n.parent)if('#'+n.id===sel)return n;return null}
  all(test){return [this,...this.children].flatMap((c,i)=>i===0?(test(c)?[c]:[]):c.all(test))}
  byClass(name){return this.all(n=>n.className.split(' ').includes(name))}
  buttons(text){return this.all(n=>n.tag==='button'&&!n.hidden&&n.textContent===text)}
  querySelector(sel){return this.all(n=>sel[0]==='#'?n.id===sel.slice(1):n.tag===sel)[0]||null}
}
export function makeDocument(tree){
  const events={},body=new Node('body');
  const doc={body,activeElement:body,addEventListener:(name,fn)=>(events[name]??=[]).push(fn),sent:[],
    dispatchEvent:e=>{doc.sent.push(e);for(const fn of events[e.type]||[])fn(e);return true},
    createElement:tag=>{const n=new Node(tag);n.doc=doc;return n},createTextNode:text=>{const n=new Node('#text');n.own=text;n.doc=doc;return n},
    querySelector:sel=>body.querySelector(sel)};
  Object.defineProperty(doc,'querySelectorAll',{value:()=>[]});
  globalThis.CustomEvent=class{constructor(type,init){this.type=type;this.detail=init?.detail}};
  globalThis.document=doc;
  const build=(parent,spec)=>{for(const [tag,id,kids] of spec){const n=doc.createElement(tag);n.id=id;parent.append(n);build(n,kids||[])}};
  build(body,tree);
  return doc;
}
export const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
