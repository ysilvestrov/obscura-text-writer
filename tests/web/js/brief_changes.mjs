import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const {briefChanges}=await at('brief-changes.js');
const {loadBriefMaterial}=await at('brief-material.js');
const brief=(beats,extra={})=>JSON.stringify({objective:'Мета',beats,constraints:[],proposed_changes:[],...extra});
const rows=(before,after)=>briefChanges(before,after).map(row=>[row.field,row.kind,row.before,row.after]);

assert.deepEqual(rows(brief(['а','б']),brief(['а','б'])),[]);
assert.deepEqual(rows(brief(['а','б','в']),brief(['а','Б','в'])),[['beats','changed','б','Б']]);
assert.deepEqual(rows(brief(['а','в']),brief(['а','б','в'])),[['beats','added',null,'б']]);
assert.deepEqual(rows(brief(['а','б','в']),brief(['а','в'])),[['beats','removed','б',null]]);
assert.deepEqual(rows(brief(['а','б','в']),brief(['б','в','а'])),[['beats','moved','а','а']]);
// One beat split in two: the first replaces it, the second is new.
assert.deepEqual(rows(brief(['а','б']),brief(['а1','а2','б'])),[['beats','changed','а','а1'],['beats','added',null,'а2']]);
// Repeated words count one by one.
assert.deepEqual(rows(brief(['а','а']),brief(['а'])),[['beats','removed','а',null]]);
assert.deepEqual(rows(brief(['а'],{constraints:['Ніч']}),brief(['а'],{objective:'Інша',constraints:[]})),
  [['objective','changed','Мета','Інша'],['constraints','removed','Ніч',null]]);
// Who becomes known in the scene: later scenes rest on it. The order means nothing, a missing list is an empty one.
assert.deepEqual(rows(brief(['а'],{introduced:['c1','c2']}),brief(['а'],{introduced:['c3','c1']})),[['introduced','removed','c2',null],['introduced','added',null,'c3']]);
assert.deepEqual(rows(brief(['а'],{introduced:['c1','c2']}),brief(['а'],{introduced:['c2','c1']})),[]);
assert.deepEqual(rows(brief(['а'],{introduced:[]}),brief(['а'])),[]);
assert.deepEqual(rows(brief(['а'],{introduced:['c1']}),brief(['а'])),[['introduced','removed','c1',null]]);
assert.deepEqual(briefChanges('{',brief(['а'])),[]);
assert.deepEqual(briefChanges(brief(['а']),'не JSON'),[]);

// The brief tab shows the fixed brief that waits, even without proposed changes and after its plan changed; a decided one never.
const old={id:'old',kind:'brief',complete:true,stale:false},plain={...old,id:'plain'},fix={...old,id:'fix',brief_fix:'v1',stale:true};
const texts={old:brief(['а']),plain:brief(['а'],{proposed_changes:['Зміна']}),fix:brief(['б'],{proposed_changes:['Зміна']})};
const shown=async(versions,pending)=>(await loadBriefMaterial(async path=>path.endsWith('/versions')
  ?{scene:{id:'s',heads:{brief:'old'}},versions,pending_brief_fix:pending}
  :{version:{id:path.split('/').at(-1)},text:texts[path.split('/').at(-1)]},{id:'s',heads:{brief:'old'}})).material.version.id;
assert.equal(await shown([old,fix],'fix'),'fix');
assert.equal(await shown([old,fix],null),'old');
assert.equal(await shown([old,plain,{...fix,stale:false}],null),'plain');
assert.equal(await shown([old,{...plain,stale:true}],null),'old');
