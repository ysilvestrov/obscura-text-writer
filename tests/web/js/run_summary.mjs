import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const root=process.argv[2];
const {runSummaryText,runModeKey,runNoticeMark,runExpanded,toggleRunExpansion,syncRunPrefs,revealTakesFocus,usageUsd,addRunCost,addAttemptCosts,runCostText,dollarsUpper}=await import(pathToFileURL(root+'/src/storygen/web/static/run-summary.js'));

// The one-line summary: state, the planned models when known, a warning mark when the run has a warning.
const plan={roles:{writer:{provider:'venice',model:'gemma'}},evaluator:{provider:'local',model:'judge'}};
assert.equal(runSummaryText({state:'completed',planned_telemetry:plan},'Завершено'),'Завершено · venice / gemma, local / judge');
assert.equal(runSummaryText({state:'completed',planned_telemetry:plan,warning:'Часову доступність не перевірено'},'Завершено'),'Завершено · venice / gemma, local / judge');
assert.equal(runNoticeMark({state:'completed',warning:'w'}),'⚠');
assert.equal(runNoticeMark({state:'completed'}),'');
assert.equal(runSummaryText({state:'running'},'Генерація'),'Генерація');
assert.equal(runSummaryText({state:'completed',planned_telemetry:{roles:{}}},'Завершено'),'Завершено');
// A failed run shows its error below, expanded; the mark is for warnings that would otherwise stay hidden.
assert.equal(runSummaryText({state:'failed',error:'boom',warning:'w'},'Помилка'),'Помилка');
assert.equal(runNoticeMark({state:'failed',error:'boom',warning:'w'}),'');
// MEMORY-CARRY: the model-free carry run names itself before its state; it has no models to list.
const carry={state:'running',request:{mode:'memory_carry'},planned_telemetry:{roles:{},calls:0}};
assert.equal(runModeKey(carry),'run.mode_memory_carry');
assert.equal(runModeKey({state:'running',request:{mode:'stage',stage:'memory'}}),null);
assert.equal(runModeKey({state:'running'}),null);
// VALID-LINKS: the auditor's scene check names itself too; its planned models stay in the summary.
assert.equal(runModeKey({state:'running',request:{mode:'audit',audit_scope:'scene'}}),'run.mode_audit');
assert.equal(runSummaryText(carry,'Генерація','Перенос пам’яті'),'Перенос пам’яті · Генерація');

// Expansion: collapsed by default, a failed run opens by itself even after it was collapsed while running.
let prefs={expandedRun:null,collapsedFailure:null};
const running={id:'r1',state:'running'},failed={id:'r1',state:'failed'},next={id:'r2',state:'running'};
assert.equal(runExpanded(running,prefs),false);
prefs=toggleRunExpansion(running,prefs);assert.equal(runExpanded(running,prefs),true);
prefs=toggleRunExpansion(running,prefs);assert.equal(runExpanded(running,prefs),false);
assert.equal(runExpanded(failed,prefs),true,'entering failed discloses the error despite the earlier collapse');
prefs=toggleRunExpansion(failed,prefs);assert.equal(runExpanded(failed,prefs),false,'a shown error can be collapsed');
assert.equal(runExpanded(failed,prefs),false,'and stays collapsed for that run');
assert.equal(runExpanded({id:'r2',state:'failed'},prefs),true,'a new failed run opens again');
assert.equal(runExpanded(next,prefs),false,'a new run starts collapsed');
prefs=toggleRunExpansion(failed,prefs);assert.equal(runExpanded(failed,prefs),true,'collapsing again is undone by a second click');

// Review fix: one model used by several roles is named once, so the line stays short.
assert.equal(runSummaryText({state:'running',planned_telemetry:{roles:{writer:{provider:'v',model:'m'},editor:{provider:'v',model:'m'}}}},'Генерація'),'Генерація · v / m');
// Review fix: an error on a run that did not fail (cancelled, interrupted) is marked as well.
assert.equal(runNoticeMark({state:'cancelled',error:'boom'}),'⚠');
// Review fix: a resumed run keeps its id; when it fails again, the new error opens despite the earlier collapse.
let resumed={expandedRun:null,collapsedFailure:null};
resumed=toggleRunExpansion({id:'r9',state:'failed'},resumed);assert.equal(runExpanded({id:'r9',state:'failed'},resumed),false);
resumed=syncRunPrefs({id:'r9',state:'running'},resumed);
assert.equal(runExpanded({id:'r9',state:'failed'},resumed),true,'failing again after resume discloses the error');
assert.deepEqual(syncRunPrefs({id:'r9',state:'failed'},{expandedRun:null,collapsedFailure:'r9'}),{expandedRun:null,collapsedFailure:'r9'},'a failed run keeps its collapse');

// Owner request: the summary shows dollars spent (total / last call); raw provider usage goes to a tooltip.
assert.equal(usageUsd({cost:{usd:0.0021,diem:0}}),0.0021,'Venice reports cost.usd');
assert.equal(usageUsd({cost:0.5}),0.5,'OpenRouter reports a number');
assert.equal(usageUsd({prompt_tokens:3}),null);
let costs=null;
costs=addRunCost(costs,'r1','a1',{cost:{usd:0.0021}});
costs=addRunCost(costs,'r1','a2',{cost:{usd:0.0030}});
costs=addRunCost(costs,'r1','a2',{cost:{usd:0.0030}});
assert.equal(runCostText(costs,'r1'),'$0.0051 / $0.0030','a replayed event of the same attempt is counted once');
assert.deepEqual(costs.lastUsage,{cost:{usd:0.0030}});
assert.equal(runCostText(costs,'r2'),'','costs belong to their run');
assert.equal(runCostText(addRunCost(costs,'r2','b1',{cost:{usd:1.5}}),'r2'),'$1.50 / $1.50','a new run starts from zero');
assert.equal(runCostText(addRunCost(null,'r3','c1',{prompt_tokens:3}),'r3'),'$—','usage without a price stays reachable through the tooltip');
assert.equal(addRunCost(null,'r4','d1',{}),null,'no usage, nothing to show');
// R20-WORKSPACE-S12: the attempts of the run's GET add the calls whose events were lost, each once, without the evaluator.
{
  const attempts=[{id:'a1',stage:'draft',usage:{cost:{usd:0.0021}}},{id:'a2',stage:'edit',usage:{cost:{usd:0.0030}}},{id:'s',stage:'edit',usage:{}},{id:'e',stage:'evaluate',usage:{cost:{usd:5}}},{id:'a3',stage:'memory',usage:{cost:{usd:0.0040}}}];
  assert.equal(runCostText(addAttemptCosts(costs,'r1',attempts),'r1'),'$0.0091 / $0.0040');
  assert.equal(addAttemptCosts(costs,'r1',undefined),costs);
}
console.log('ok');

// needs_review is disclosed like failed: it opens by itself once, the author's collapse is remembered, the next stop opens it again.
{
  const review={id:'r5',state:'needs_review'};let p={expandedRun:null,collapsedFailure:null};
  assert.equal(runExpanded(review,p),true,'needs_review opens once by itself');
  p=toggleRunExpansion(review,p);assert.equal(runExpanded(review,p),false,'the author collapses it');
  p=syncRunPrefs({id:'r5',state:'queued'},p);assert.equal(runExpanded({id:'r5',state:'running'},p),false);
  assert.equal(runExpanded({id:'r5',state:'needs_review'},p),true,'the next stop opens it again');
}

// Г8: a reveal never takes the focus from a field the author is typing in.
assert.equal(revealTakesFocus({matches:s=>s.includes('textarea')}),false);
assert.equal(revealTakesFocus({matches:()=>false}),true);
assert.equal(revealTakesFocus(null),true);

// An upper bound rounds up at the displayed precision, never down; spent amounts keep rounding via dollars().
assert.equal(dollarsUpper(0.0149),'$0.02');
assert.equal(dollarsUpper(0.0099),'$0.0099');
assert.equal(dollarsUpper(0.00991),'$0.01');
assert.equal(dollarsUpper(0.0123),'$0.02');
assert.equal(dollarsUpper(2.1),'$2.10');
assert.equal(dollarsUpper(2.101),'$2.11');
assert.equal(dollarsUpper(0),'$0.0000');

// EDIT-LOOP-STOP-S06: only a loop that waits for the author's choice of edits speaks without the state name.
{
  const {editorStopped}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/run-summary.js'));
  const {diagnosticLines,setLocale}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/i18n.js'));
  const waiting={proposal_attempt_id:'a'},none={proposal_attempt_id:null};
  assert.equal(editorStopped({state:'needs_review',cursor:0,editor_loops:{},editor_loop:waiting}),true);
  assert.equal(editorStopped({state:'needs_review',cursor:3,editor_loops:{3:waiting},editor_loop:null}),true);
  assert.equal(editorStopped({state:'needs_review',cursor:4,editor_loops:{3:waiting},editor_loop:null}),false,'another stage stopped after the edits');
  assert.equal(editorStopped({state:'completed',cursor:0,editor_loops:{},editor_loop:none}),false);
  assert.equal(editorStopped({state:'completed',cursor:0,editor_loops:{},editor_loop:waiting}),false,'the edits are accepted');
  assert.equal(editorStopped({state:'needs_review',request:{mode:'audit'}}),false);
  assert.equal(editorStopped(null),false);
  setLocale('en');
  assert.equal(diagnosticLines('Запропоновано правок: 2. Зроблено проходів: 1 із 5. Наступний прохід не вдався: Стиліст повернув порожню відповідь.'),
    'Edits proposed: 2. Passes done: 1 of 5. The next pass failed: The Copyeditor returned an empty response.');
}
