import {ROLES} from './roles.js';
export function settingsSignature(value){
  if(Array.isArray(value))return '['+value.map(settingsSignature).join(',')+']';
  if(value&&typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+settingsSignature(value[k])).join(',')+'}';
  return JSON.stringify(value);
}
// sections: the settings sections the page has (BUILD-EDITION-001-S11: the Store build renders no evaluator section).
export function settingsRoute(search,sections=['writing','models','evaluator','budget','profiles']){
  const query=new URLSearchParams(search),role=ROLES.includes(query.get('role'))?query.get('role'):'planner';
  const section=sections.includes(query.get('section'))?query.get('section'):'models';
  return {section,role};
}
export class SettingsDrafts{
  records=new Map();
  register(key,value){this.records.set(key,{baseline:structuredClone(value),current:structuredClone(value),busy:false,error:null})}
  get(key){return this.records.get(key)}
  change(key,value){const r=this.get(key);if(r)r.current=structuredClone(value)}
  dirty(key){const r=this.get(key);return !!r&&settingsSignature(r.current)!==settingsSignature(r.baseline)}
  saved(key){const r=this.get(key);if(r){r.baseline=structuredClone(r.current);r.error=null}}
  rebase(key,fields){const r=this.get(key);if(r)for(const[k,v]of Object.entries(fields)){r.current[k]=structuredClone(v);r.baseline[k]=structuredClone(v)}}
  changedFields(key,names){const r=this.get(key);return !!r&&names.some(n=>settingsSignature(r.current[n])!==settingsSignature(r.baseline[n]))}
  reset(key){const r=this.get(key);r.current=structuredClone(r.baseline);r.error=null;return structuredClone(r.current)}
  setBusy(key,value){const r=this.get(key);if(r)r.busy=value}
  setError(key,error){const r=this.get(key);if(r)r.error=error}
  anyDirty(){return [...this.records.keys()].some(k=>this.dirty(k))}
  anyBusy(){return [...this.records.values()].some(r=>r.busy)}
}
// Python's str.isspace() set, as configure_prompts uses `prompt_text.strip()`; JS trim() differs (U+FEFF, U+001C-U+001F, U+0085).
const PY_BLANK=/^[\t\n\v\f\r \x1c-\x1f\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]*$/;
export function promptState(storedCustom,original,text){
  // PROMPT-CONTRACT-S06: blank text or the loaded built-in text stays standard (configure_prompts); a stored custom prompt is custom.
  const value=String(text??''),blank=PY_BLANK.test(value);
  if(storedCustom)return blank?'custom_cleared':'custom';
  return blank||value===String(original??'')?'standard':'standard_edited';
}
export function promptResetVisible(state){return state==='standard_edited'||state==='custom'}
export function expectedPromptContract(stage,mode,stored,custom,text,upgrade=false){
  // Mirrors the server: a custom memory/evidence_delta/2, /3 or /4 prompt keeps its stored contract on edit and confirm until
  // explicitly upgraded; blank text is the standard (v5) prompt.
  const old=mode==='evidence_delta'&&!!custom&&stored?.stage==='memory'&&stored?.mode==='evidence_delta'&&[2,3,4].includes(stored?.schema_version)&&String(text||'').trim()!==''&&!upgrade;
  return `${stage}/${mode}/${mode==='evidence_delta'?(old?stored.schema_version:5):1}`;
}
