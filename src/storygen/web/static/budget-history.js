// BUDGET-HISTORY: spending by scene, the calls of a scene and the calls that wait for a manual check.
import {live,msg,t,uiText,uiAttr,uiHTML} from './i18n.js';
import {registerSettingsForm,settingsSaved,withSettingsSave,settingsDrafts,settingsChanged,confirmSettingsReplacement} from './settings-workspace.js';
import {api,json,notice} from './api.js';
import {usd} from './budget-format.js';
import {stageText,roleText,modelText,resultText,estimatedText,actualText,ratioText,sceneText,countText,callsText,columnTotal,estimatedSceneText,timeText,historyTsv} from './budget-history-format.js';

const make=(tag,className='',props={})=>Object.assign(document.createElement(tag),className?{className}:{},props);
const say=(element,render)=>{uiText(element,'textContent',render);return element};
const SCENE_COLUMNS=[['scene'],['calls',true],['repeated',true],['failed',true],['estimated',true],['actual',true],['unconfirmed',true]];
const CALL_COLUMNS=[['time'],['call'],['role'],['model'],['estimated',true],['actual',true],['ratio',true],['result']];
const draftKey=call=>'reconcile:'+call.call_id;

function heads(columns){
  const head=make('thead'),row=make('tr');
  row.append(...columns.map(([name,numeric])=>{const cell=say(make('th',numeric?'is-number':''),()=>t('budget_history.col.'+name));cell.setAttribute('scope','col');return cell}));
  head.append(row);return head;
}
const cell=(render,className='')=>say(make('td',className),render),number=render=>cell(render,'is-number');

export function installHistory(details,{base,perform,reloadBudget}){
  const refresh=say(make('button','secondary load-calls',{type:'button'}),()=>t('budget_history.refresh'));
  const copy=say(make('button','secondary copy-calls',{type:'button',disabled:true}),()=>t('budget_history.copy'));
  const actions=make('div','actions'),intro=say(make('p','muted'),()=>t('budget_history.intro')),checks=make('div','budget-checks'),body=make('div','budget-history-body');
  actions.append(refresh,copy);details.append(intro,actions,checks,body);
  const opened=new Set(),checkForms=new Map();
  let data=null;

  function callRow(call){
    const row=make('tr'),actual=number(()=>actualText(call));
    if(call.reported_diem!=null)actual.append(say(make('small','muted'),()=>t('m_54556a3c67e1',{p0:call.reported_diem})));
    row.append(cell(()=>timeText(call.sent_at)),cell(()=>stageText(call.stage)),cell(()=>roleText(call.role)),cell(()=>modelText(call)),
      number(()=>estimatedText(call)),actual,number(()=>ratioText(call)),cell(()=>resultText(call)));
    return row;
  }
  function callTable(row){
    const table=make('table','budget-scene-calls'),content=make('tbody');
    content.append(...data.calls.filter(call=>call.scene_id===row.scene_id).map(callRow));
    table.append(say(make('caption','sr-only'),()=>t('budget_history.calls_of',{p0:sceneText(row)})),heads(CALL_COLUMNS),content);
    return table;
  }
  function sceneRows(row,index){
    const line=make('tr','budget-scene'),inner=make('tr','budget-scene-detail'),holder=make('td','',{colSpan:SCENE_COLUMNS.length,id:`budget-scene-${index}`});
    const toggle=make('button','budget-scene-toggle',{type:'button'}),head=make('th');
    head.setAttribute('scope','row');toggle.setAttribute('aria-controls',holder.id);say(toggle,()=>sceneText(row));head.append(toggle);
    const show=open=>{
      toggle.setAttribute('aria-expanded',String(open));inner.hidden=!open;
      if(open&&!holder.childElementCount)holder.append(callTable(row));
    };
    toggle.onclick=()=>{const open=inner.hidden;if(open)opened.add(row.scene_id);else opened.delete(row.scene_id);show(open)};
    line.append(head,number(()=>callsText(row.calls)),number(()=>countText(row.repeated,row.repeated_nanos)),number(()=>countText(row.failed,row.failed_nanos)),
      number(()=>estimatedSceneText(row)),number(()=>usd(row.actual_nanos)),number(()=>usd(row.unconfirmed_nanos)));
    inner.append(holder);show(opened.has(row.scene_id));
    return [line,inner];
  }
  function drawTable(){
    copy.disabled=!data.calls.length;
    if(!data.calls.length){body.replaceChildren(say(make('p'),()=>t('m_1c7467cc1e7d')));return}
    const total=name=>columnTotal(data.scenes,name);
    const wrap=make('div','budget-history-wrap',{tabIndex:0}),table=make('table','budget-scenes'),content=make('tbody'),foot=make('tfoot'),sum=make('tr'),label=say(make('th'),()=>t('budget_history.total'));
    // A wide table scrolls inside its own box: the keyboard must reach it.
    wrap.setAttribute('role','region');uiAttr(wrap,'aria-label',()=>t('budget_history.caption'));label.setAttribute('scope','row');
    content.append(...data.scenes.flatMap(sceneRows));
    sum.append(label,number(()=>callsText(total('calls'))),number(()=>countText(total('repeated'),total('repeated_nanos'))),number(()=>countText(total('failed'),total('failed_nanos'))),
      number(()=>estimatedSceneText({estimated_nanos:total('estimated_nanos'),estimated_missing:total('estimated_missing')})),number(()=>usd(total('actual_nanos'))),number(()=>usd(total('unconfirmed_nanos'))));
    foot.append(sum);table.append(say(make('caption','sr-only'),()=>t('budget_history.caption')),heads(SCENE_COLUMNS),content,foot);
    wrap.append(table);body.replaceChildren(wrap);
  }

  function checkItem(call,rows){
    const item=make('li'),name=()=>t('budget_history.check',{p0:timeText(call.sent_at),p1:sceneText(rows.get(call.scene_id)),p2:stageText(call.stage),p3:modelText(call),p4:usd(call.unconfirmed_nanos)});
    if(!call.reconcilable){item.append(say(make('p'),name),say(make('p','muted'),()=>t('budget_history.check_later')));return item}
    const form=make('form'),box=make('details');
    uiHTML(form,"<label><span data-i18n=\"m_269c13d7970d\">Перевірена сума, USD</span><input name=\"amount_usd\" type=\"number\" min=\"0\" step=\"any\" required></label><label><span data-i18n=\"m_15f67f2e62e1\">Джерело звірки</span><input name=\"source\" required></label><button><span data-i18n=\"m_94ebd570daa7\">Підтвердити звірку</span></button>",{});
    form.onsubmit=event=>{event.preventDefault();perform(form.querySelector('button'),async()=>{
      const values=Object.fromEntries(new FormData(form));
      await withSettingsSave(draftKey(call),async()=>{await api(`${base}/calls/${encodeURIComponent(call.call_id)}/reconcile`,json('POST',values));settingsSaved(draftKey(call))});
      // Only this form goes: a draft in another one stays.
      checkForms.delete(draftKey(call));item.remove();checks.hidden=!checks.querySelector('li');
      notice(msg('m_3db2c315c966'));
      await reloadBudget();data=await api(base+'/history');drawTable();
    })};
    box.append(say(make('summary'),name),form);item.append(box);checkForms.set(draftKey(call),form);
    registerSettingsForm(draftKey(call),{form,label:live(()=>t('m_66f77a99f662')),section:'budget'});
    return item;
  }
  function drawChecks(){
    for(const [key,form] of checkForms){form.reset();settingsChanged(key)}  // the author agreed to drop these drafts
    checkForms.clear();
    const waiting=data.calls.filter(call=>call.needs_check),rows=new Map(data.scenes.map(row=>[row.scene_id,row])),list=make('ul','budget-calls');
    checks.hidden=!waiting.length;
    list.append(...waiting.map(call=>checkItem(call,rows)));
    checks.replaceChildren(say(make('h3'),()=>t('budget_history.checks')),list);
  }

  const load=()=>perform(refresh,async()=>{
    const next=await api(base+'/history');
    if(!await confirmSettingsReplacement([...settingsDrafts.records.keys()].filter(key=>checkForms.has(key))))return;
    data=next;drawChecks();drawTable();
  });
  refresh.onclick=load;
  copy.onclick=()=>perform(copy,async()=>{await navigator.clipboard.writeText(historyTsv(data));notice(msg('budget_history.copied'))});
  details.addEventListener('toggle',()=>{if(details.open&&!data&&!refresh.disabled)load()});
  checks.hidden=true;
}
