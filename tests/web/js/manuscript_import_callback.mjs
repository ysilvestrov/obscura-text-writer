// ONBOARDING-WIZARD step 5 / MANUSCRIPT-IMPORT: the import dialog on a fake DOM. Without `onImported` the summary shows the
// memory-build link, as in the library; with it the dialog closes and hands the result over. In the wizard
// (`data-wizard` on the dialog) the rating is required and the book is imported without parts.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {installManuscriptImport}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/manuscript-import.js'));

class El{
  constructor(tag,id=''){Object.assign(this,{tagName:tag.toUpperCase(),id,children:[],hidden:false,disabled:false,value:'',checked:false,
    dataset:{},className:'',textContent:'',listeners:{},attributes:{},open:false,files:null,style:{}});
    if(tag==='select')this.options=[];}
  append(...nodes){for(const node of nodes)if(typeof node==='object')this.children.push(node)}
  replaceChildren(...nodes){this.children=[];this.append(...nodes)}
  addEventListener(type,fn){(this.listeners[type]??=[]).push(fn)}
  emit(type){const event={type,preventDefault(){}};for(const fn of this.listeners[type]||[])fn(event);this['on'+type]?.(event)}
  setAttribute(name,value){this.attributes[name]=String(value)}
  getAttribute(name){return this.attributes[name]??null}
  focus(){}
  showModal(){this.open=true}
  close(){if(!this.open)return;this.open=false;this.emit('close')}
  get childElementCount(){return this.children.length}
  get isConnected(){return true}
  get firstChild(){return null}
  all(){return this.children.flatMap(child=>[child,...(child.all?.()||[])])}
  querySelector(selector){
    const match=selector.startsWith('#')?node=>node.id===selector.slice(1):node=>node.tagName===selector.toUpperCase();
    return this.all().find(match)??null;
  }
}
const IDS=['manuscript-import-open','manuscript-import-dialog','manuscript-import-file','manuscript-import-pick','manuscript-import-preview',
  'manuscript-import-result','manuscript-import-status','manuscript-import-submit','manuscript-import-cancel','manuscript-import-cancel-label',
  'manuscript-import-file-name','manuscript-import-book-title','manuscript-import-language','manuscript-import-chapter-markers',
  'manuscript-import-part-markers','manuscript-import-chapter-source','manuscript-import-detected','manuscript-import-front-matter-row',
  'manuscript-import-front-matter','manuscript-import-front-matter-text','manuscript-import-scenes','manuscript-import-warnings',
  'manuscript-import-limit','manuscript-import-rating-sexual','manuscript-import-rating-violence','manuscript-import-rating-themes',
  'manuscript-import-rating-required','manuscript-import-parts-flat'];

function page({wizard}){
  const elements=Object.fromEntries(IDS.map(id=>[id,new El(/rating-(sexual|violence|themes)$|language|chapter-source/.test(id)?'select':'div',id)]));
  for(const axis of ['sexual','violence','themes'])elements['manuscript-import-rating-'+axis].options=['','0','1','2'].map(value=>Object.assign(new El('option'),{value}));
  if(wizard)elements['manuscript-import-dialog'].dataset.wizard='1';
  const document={querySelector:selector=>elements[selector.slice(1)]??null,createElement:tag=>new El(tag)};
  return {elements,document};
}
const PREVIEW={import_id:'i1',fingerprint:'f1',file_name:'book.md',title_suggestion:'Маяк',chapter_source:'markers',warnings:[],dropped:[],front_matter:[],
  scenes:[{start:0,end:0,title:'Берег',words:10,part_index:0,warnings:[]},{start:1,end:1,title:'Море',words:12,part_index:1,warnings:[]}],
  parts:[{index:0,title:'Частина 1'},{index:1,title:'Частина 2'}],edition:{parts_allowed:true,series_allowed:true,trial:{state:'none'}}};
function install({wizard=false,onImported}={}){
  const {elements,document}=page({wizard}),sent=[];
  const api=async(url,options={})=>{
    sent.push({url,method:options.method||'GET',body:typeof options.body==='string'?JSON.parse(options.body):null});
    if(url==='/api/manuscript-import/preview')return structuredClone(PREVIEW);
    if(url==='/api/manuscript-import/i1'&&options.method==='POST')return {story_id:'s1',scene_ids:['a','b'],warnings:[]};
    return {};
  };
  const json=(method,body)=>({method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  installManuscriptImport({api,json,notice(){},document,appInfo:async()=>({long_prose:true,max_rating:{sexual:2,violence:2,themes:2}}),onImported});
  return {elements,sent};
}
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
async function previewIn(elements){
  elements['manuscript-import-open'].onclick();
  const file=elements['manuscript-import-file'];
  file.files=[new File(['# Маяк'],'book.md')];
  await file.onchange();await tick();
  assert.equal(elements['manuscript-import-preview'].hidden,false,elements['manuscript-import-status'].textContent);
}
const rate=(elements,values)=>{for(const [axis,value] of Object.entries(values)){const select=elements['manuscript-import-rating-'+axis];select.value=value;select.emit('change')}};

// Library: no callback — the summary keeps the memory-build link and the dialog stays open.
{
  const {elements}=install();
  await previewIn(elements);
  assert.equal(elements['manuscript-import-submit'].disabled,false,'the library imports without a rating');
  elements['manuscript-import-submit'].onclick();await tick();await tick();
  assert.ok(elements['manuscript-import-result'].querySelector('#manuscript-import-build-memory'));
  assert.equal(elements['manuscript-import-dialog'].open,true);
}
// Wizard: the rating is required, the parts become plain chapters, and the callback gets the result after the dialog closes.
{
  let got=null,openWhenCalled=null;
  const {elements,sent}=install({wizard:true,onImported:result=>{got=result;openWhenCalled=elements['manuscript-import-dialog'].open}});
  await previewIn(elements);
  assert.equal(elements['manuscript-import-submit'].disabled,true,'no rating, no import');
  assert.equal(elements['manuscript-import-rating-required'].hidden,false);
  assert.equal(elements['manuscript-import-parts-flat'].hidden,false,'parts found: they become plain chapters');
  rate(elements,{sexual:'0',violence:'1'});
  assert.equal(elements['manuscript-import-submit'].disabled,true,'one axis still unset');
  rate(elements,{themes:'0'});
  assert.equal(elements['manuscript-import-submit'].disabled,false);
  assert.equal(elements['manuscript-import-rating-required'].hidden,true);
  elements['manuscript-import-submit'].onclick();await tick();await tick();
  const body=sent.find(item=>item.url==='/api/manuscript-import/i1'&&item.method==='POST').body;
  assert.deepEqual(body.parts,[]);
  assert.ok(body.scenes.every(scene=>!('part_index' in scene)));
  assert.deepEqual(body.content_rating,{sexual:0,violence:1,themes:0});
  assert.equal(got?.story_id,'s1');
  assert.equal(openWhenCalled,false,'the dialog is closed before the callback');
  assert.equal(elements['manuscript-import-result'].querySelector('#manuscript-import-build-memory'),null);
}
console.log('Manuscript import callback passed');
