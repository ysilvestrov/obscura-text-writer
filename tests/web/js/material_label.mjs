// R20-WORKSPACE: the material label over the editor and its hover tooltip come from one render, so they never differ.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const root=process.argv[2];
const attributes={};
const label={textContent:'',firstChild:null,setAttribute:(key,value)=>{attributes[key]=value},getAttribute:key=>attributes[key]??null};
globalThis.document={querySelector:key=>key==='#current-kind'?label:null};
const {setMaterialLabel}=await import(pathToFileURL(root+'/src/storygen/web/static/material-label.js'));
const {t,setLocale}=await import(pathToFileURL(root+'/src/storygen/web/static/i18n.js'));
setMaterialLabel(()=>'ЧЕРНЕТКА');
assert.deepEqual([label.textContent,attributes.title],['ЧЕРНЕТКА','ЧЕРНЕТКА']);
setMaterialLabel(()=>t('m_9ecb77f7d846'));
assert.deepEqual([label.textContent,attributes.title],['ПЛАН СЦЕНИ','ПЛАН СЦЕНИ']);
await setLocale('en');
assert.deepEqual([label.textContent,attributes.title],['SCENE OUTLINE','SCENE OUTLINE']);
console.log('material label: text and title from one render passed');
