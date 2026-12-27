// Visible run progress: pure rules that turn the server's run.progress into the texts of the run line. runs.js only renders them.
import {t} from './i18n.js';
import {dollars,dollarsUpper} from './run-summary.js';
import {callCount,moneyValue} from './amounts.js';

// Every task stage of RunCoordinator.enqueue has a label; an unknown id keeps its raw name.
const STAGES=new Set(['brief','draft','edit','memory','evaluate','prepare','rewrite','classify','publication_suggest','timeline_summary','character_extract','memory_entities','memory_facts','place_setting','place_compare','fact_tags','fact_canon','fact_arbiter','fact_judge','literary']);
const LINKS=new Set(['brief','prose','memory']);
const stageLabel=stage=>STAGES.has(stage)?t(`run_progress.stage_${stage}`):String(stage??'');

function titleOf(run,progress,scenes){
  const scene=progress.scene,mode=run?.request?.mode,scope=run?.request?.audit_scope;
  const name=(scene?.id&&(scenes||[]).find(item=>item.id===scene.id)?.title)||'—';
  if(mode==='audit'&&scope==='story'){
    if(!scene?.id||scene.index===0)return t('run.mode_audit_book');
    if(Number.isInteger(scene.total)&&scene.index<=scene.total)return t('run_progress.book_scene',{p0:scene.index,p1:scene.total,p2:name});
    return t('run_progress.book_scene_open',{p0:scene.index,p1:name});
  }
  if(mode==='audit')return t('run_progress.scene_audit',{p0:name});
  // These runs have no tasks and one stage named as the mode: it stands for the step before the first call.
  const stage=progress.step?.stage??(['character_extract','memory_entities','literary'].includes(mode)?mode:undefined);
  if(!stage&&mode==='memory_facts')return t('fact_run.ui.extend');
  if(!stage&&mode==='fact_check')return t('fact_run.ui.check');
  if(scene?.id)return t('run_progress.generation',{p0:scene.index,p1:scene.total,p2:stageLabel(stage)});
  return t('run_progress.stage_only',{p0:stageLabel(stage)});
}

function countsOf(progress){
  const {calls,spent_usd,spent_known,bound_usd}=progress;
  // CALLS-AND-COSTS: 0 of N is a real count, «0 / 0» says nothing; a malformed plan reads as an open one.
  const made=callCount(calls?.done??0),done=made??'—',planned=callCount(calls?.planned),parts=[];
  if(planned)parts.push(t('run_progress.calls',{p0:done,p1:planned}));
  else if(planned===null||made!==0)parts.push(t('run_progress.calls_open',{p0:done}));
  // A missing or malformed sum reads as an unknown price («$—»), never «$NaN».
  const spentValue=moneyValue(spent_usd),boundValue=moneyValue(bound_usd);
  const spent=spent_known===false||spentValue===null?'$—':dollars(spentValue);
  if(boundValue!==null)parts.push(t('run_progress.spent_bound',{p0:spent,p1:dollarsUpper(boundValue)}));
  else if(spent_usd!=null&&spent_usd!=='0.0000')parts.push(t('run_progress.spent',{p0:spent}));
  return parts.join(' · ');
}

// A run stopped for the author (VALID-RUN-S16) names the link it waits for, or that the check can be finished.
function stepOf(run,progress){
  if(run?.request?.mode!=='audit')return '';
  // A discrepancy waits for the author's decision; an unavailable link waits for an action (e.g. building the memory).
  const waiting=progress.awaiting?.link;
  if(LINKS.has(waiting))return t(progress.awaiting.status==='discrepancy'?'run_progress.awaiting':'run_progress.awaiting_action',{p0:t(`run_progress.link_${waiting}`)});
  if(progress.finishable===true)return t('run_progress.finishable');
  const link=progress.step?.link;
  return LINKS.has(link)?t(`run_progress.link_${link}`):'';
}

// null when the server sent no progress (memory_carry, an old run). fraction is null while the call plan is open.
// N is an upper bound (it counts the automatic retries, RUN-AUTO-RETRY), so a completed run fills the bar even with n < N.
export function progressText(run,progress,scenes){
  if(progress==null)return null;
  const done=callCount(progress.calls?.done),planned=callCount(progress.calls?.planned);
  return {
    title:titleOf(run,progress,scenes),
    step:stepOf(run,progress),
    counts:countsOf(progress),
    fraction:done!==null&&planned?(run?.state==='completed'?1:Math.min(1,done/planned)):null};
}

// RUN-AUTO-RETRY: the line shown while a run waits for its automatic retry (`auto_retry_wait`, or `auto_retry_pending` of
// GET /api/runs/{id} after a reload). The scene is numbered by its place among the run's scenes, as the progress title
// numbers it (`run_progress.py::_generation_position`); `prepare` has none, so the line names the stage only.
export function autoRetryText(wait,run){
  const scenes=[...new Set((run?.tasks||[]).map(task=>task.scene_id).filter(Boolean))],index=wait.scene_id?scenes.indexOf(wait.scene_id):-1;
  return index<0?t('run.auto_retry_wait',{p0:stageLabel(wait.stage)}):t('run.auto_retry_wait_scene',{p0:stageLabel(wait.stage),p1:index+1});
}
