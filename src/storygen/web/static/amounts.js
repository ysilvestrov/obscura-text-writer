import {t,diagnostic} from './i18n.js';
// CALLS-AND-COSTS: whether a number of model calls or a sum may be shown. No DOM here. The server's bound is shown as its
// own string; these rules only decide whether it is shown at all.

// A whole number from 0 up, else null.
export const callCount=value=>Number.isInteger(value)&&value>=0?value:null;
// A finite sum from 0 up (a number or the server's string), else null.
export function moneyValue(value){
  if(typeof value==='string'?!value.trim():typeof value!=='number')return null;
  const sum=Number(value);
  return Number.isFinite(sum)&&sum>=0?sum:null;
}
export const rateText=value=>moneyValue(value)===null?'—':value;

// What stands in place of a planned number of calls that is zero or malformed; '' for a number to show.
export function callsNote(value){
  const calls=callCount(value);
  return calls===null?t('amounts.calls_unknown'):calls?'':t('amounts.no_calls');
}
// The calls and their price in one line. `free`: no call goes to a provider that charges for it (`freeRun`).
export function callsAndCostText(value,cost,free){
  const note=callsNote(value),total=cost?.total_usd,priced=moneyValue(total)!==null;
  if(callCount(value)===0)return note;
  if(note)return note+' '+(priced?t('audit.cost_total',{p0:total}):t('amounts.cost_unknown'));
  if(free)return t('run.confirm_calls',{p0:value})+' '+t('run.cost_free');
  if(!priced)return total==null&&cost?.reason?t('fact_run.ui.cost_unknown_reason',{p0:value,p1:diagnostic(cost.reason)}):t('fact_run.ui.cost_unknown',{p0:value});
  return moneyValue(cost.typical_usd)===null?t('fact_run.ui.cost_bound',{p0:value,p1:total}):t('fact_run.ui.cost',{p0:value,p1:total,p2:cost.typical_usd});
}

// The summary line of a dialog that previews scenes: the number of calls, or a note in its place.
const summary=(key,scope,calls)=>{const note=callsNote(calls);return note?t(key+'_scenes',scope)+' '+note:null};
export const settingSummary=(scenes,calls)=>summary('locations.setting.summary',{p0:scenes},calls)??t('locations.setting.summary',{p0:scenes,p1:calls});
export const extractSummary=(scenes,groups,calls)=>summary('character_extract.ui.summary',{p0:scenes,p1:groups},calls)??t('character_extract.ui.summary',{p0:scenes,p1:groups,p2:calls});
// «План: …» of a run and the model card of the workspace: with no number to show, the model and the source stay.
export function runPlanText(mode,models,calls,source){
  const shown=callCount(calls);
  if(mode==='audit')return shown?t('workspace.run_plan_audit',{p0:models,p1:calls}):t('workspace.run_plan_audit_models',{p0:models});
  return shown?t('workspace.run_plan',{p0:models,p1:calls,p2:source}):t('workspace.run_plan_models',{p0:models,p1:source});
}
export function workspaceModelTexts(models,calls,source){
  const note=callsNote(calls);
  return note?[models,note+' '+t('workspace.source',{p0:source})]:[t('workspace.telemetry',{p0:models,p1:calls}),t('workspace.volume',{p0:calls,p1:source})];
}
