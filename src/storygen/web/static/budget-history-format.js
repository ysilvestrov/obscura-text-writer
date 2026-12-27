// BUDGET-HISTORY: the texts of the call history and its copy for a spreadsheet. No DOM here.
import {t,getLocale} from './i18n.js';
import {usd} from './budget-format.js';
import {ROLE_LABEL_KEYS} from './roles.js';
import {callCount,moneyValue} from './amounts.js';

const ROLE_KEYS={...ROLE_LABEL_KEYS,evaluator:'budget_history.role.evaluator'};
const RESULT_KEYS={completed:'budget_history.result.completed',failed:'budget_history.result.failed',cancelled:'budget_history.result.cancelled',interrupted:'budget_history.result.interrupted',
  needs_review:'budget_history.result.needs_review',alternative:'budget_history.result.alternative',running:'budget_history.result.running'};
const NONE='—';
const language=()=>getLocale()==='en'?'en-US':'uk-UA';
const named=key=>{const text=t(key);return text===key?null:text};
const capital=text=>text.charAt(0).toLocaleUpperCase(language())+text.slice(1);

export function stageText(stage){
  if(!stage)return NONE;
  const text=named(`budget_history.stage.${stage}`)??named(`run_progress.stage_${stage}`);
  return text===null?stage:capital(text);
}
export const roleText=role=>Object.hasOwn(ROLE_KEYS,role)?t(ROLE_KEYS[role]):NONE;
export const modelText=call=>`${call.provider} · ${call.model}`;
export function resultText(call){
  const text=Object.hasOwn(RESULT_KEYS,call.attempt_state)?t(RESULT_KEYS[call.attempt_state]):NONE;
  return call.repeated?t('budget_history.result.repeated',{p0:text}):text;
}
export const estimatedText=call=>call.estimated_nanos===null?NONE:usd(call.estimated_nanos);
export function actualText(call){
  if(call.active)return t('budget_history.actual.active');
  if(call.needs_check)return t('budget_history.actual.check',{p0:usd(call.unconfirmed_nanos)});
  if(call.cost_source==='unpriced')return t('budget_history.actual.unpriced');
  if(call.state==='released')return t('budget_history.actual.released');
  if(call.actual_nanos===null)return t('budget_history.actual.no_invoice',{p0:usd(call.unconfirmed_nanos)});
  return call.manual?t('budget_history.actual.manual',{p0:usd(call.actual_nanos)}):usd(call.actual_nanos);
}
// The real cost over the estimate; null when either is missing or the estimate is zero.
const ratio=call=>moneyValue(call.actual_nanos)===null||!moneyValue(call.estimated_nanos)?null:call.actual_nanos/call.estimated_nanos;
const decimal=(value,digits,least=0)=>value.toLocaleString(language(),{maximumFractionDigits:digits,minimumFractionDigits:least,useGrouping:false});
export function ratioText(call){const value=ratio(call);return value===null?NONE:'×'+decimal(value,1,1)}
export function sceneText(row){
  if(!row.scene_id)return t('budget_history.whole_book');
  return row.trashed?t('budget_history.trashed',{p0:row.title}):`${row.number}. ${row.title}`;
}
export const callsText=count=>String(callCount(count)??NONE);
export const countText=(count,nanos)=>callCount(count)?`${count} · ${usd(nanos)}`:callsText(count);
// The total of a column; one malformed value makes it malformed too (NaN), never a smaller sum.
export function columnTotal(rows,name){
  const valid=name.endsWith('_nanos')?moneyValue:callCount;
  return rows.reduce((sum,row)=>sum+(valid(row[name]??0)??NaN),0);
}
export function estimatedSceneText(row){
  return callCount(row.estimated_missing)?t('budget_history.estimated_missing',{p0:usd(row.estimated_nanos),p1:row.estimated_missing}):usd(row.estimated_nanos);
}
export const timeText=value=>new Date(value).toLocaleString(language(),{dateStyle:'short',timeStyle:'short'});

const two=value=>String(value).padStart(2,'0');
function copiedTime(value){
  const at=new Date(value);
  return `${at.getFullYear()}-${two(at.getMonth()+1)}-${two(at.getDate())} ${two(at.getHours())}:${two(at.getMinutes())}`;
}
const COLUMNS=['time','scene','call','role','model','estimated_usd','actual_usd','unconfirmed_usd','ratio','result','repeated','input_tokens','output_tokens'];
// Every call of the story as tab-separated text. A missing value is an empty cell, never a zero. No cell can start a
// formula: a scene starts with its number or a fixed word, a model with its provider.
export function historyTsv({scenes,calls}){
  const rows=new Map(scenes.map(row=>[row.scene_id,row]));
  const amount=nanos=>moneyValue(nanos)===null?'':decimal(nanos/1e9,6),plain=value=>value===null?'':String(value);
  const lines=calls.map(call=>[copiedTime(call.sent_at),sceneText(rows.get(call.scene_id)),stageText(call.stage),roleText(call.role),modelText(call),
    amount(call.estimated_nanos),amount(call.actual_nanos),amount(call.unconfirmed_nanos),ratio(call)===null?'':decimal(ratio(call),1,1),
    resultText({...call,repeated:false}),t(call.repeated?'budget_history.yes':'budget_history.no'),plain(call.input_tokens),plain(call.output_tokens)]);
  return [COLUMNS.map(name=>t('budget_history.copy.'+name)),...lines]
    .map(cells=>cells.map(cell=>cell.replace(/[\t\r\n]+/g,' ')).join('\t')).join('\r\n');
}
