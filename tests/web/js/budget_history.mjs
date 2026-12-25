// BUDGET-HISTORY: texts of the call history and its copy for a spreadsheet.
// Run: node budget_history.mjs <repo root> <scenario> [stages as JSON]
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
process.env.TZ='UTC';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const {setLocale}=await at('i18n.js');
const f=await at('budget-history-format.js');
const call={call_id:'a',sent_at:'2026-12-25T14:05:59+00:00',scene_id:'s1',stage:'draft',role:'writer',provider:'openrouter',model:'z-ai/glm-5.3',state:'settled',cost_source:'provider',
  manual:false,attempt_state:'completed',active:false,needs_check:false,reconcilable:false,estimated_nanos:1200000,actual_nanos:2160000,unconfirmed_nanos:0,input_tokens:1000,output_tokens:100,reported_diem:null,repeated:false};
const lost={...call,call_id:'b',scene_id:null,stage:null,role:null,state:'unresolved',cost_source:null,attempt_state:'failed',needs_check:true,estimated_nanos:null,actual_nanos:null,unconfirmed_nanos:30000000,input_tokens:null,output_tokens:null,repeated:true};
const row={scene_id:'s1',number:1,title:'=Перша\tсцена\nдалі',trashed:false};
const scenarios={
  stages(){
    for(const locale of ['uk','en']){
      setLocale(locale);
      const raw=JSON.parse(process.argv[4]).filter(stage=>f.stageText(stage)===stage);
      assert.deepEqual(raw,[],locale);
    }
    setLocale('uk');
    assert.equal(f.stageText('draft'),'Чернетка');
    assert.equal(f.stageText('future_stage'),'future_stage');
    assert.equal(f.stageText(null),'—');
    assert.equal(f.roleText('evaluator'),'Оцінювач');
    assert.equal(f.roleText(null),'—');
  },
  costs(){
    setLocale('uk');
    const text=change=>f.actualText({...call,...change});
    assert.equal(text({}),'$0,00216');
    assert.equal(text({manual:true}),'$0,00216, звірено вручну');
    assert.equal(text({active:true,actual_nanos:null}),'виконується');
    assert.equal(f.actualText(lost),'потребує звірки, утримано $0,03');
    assert.equal(text({cost_source:'unpriced',actual_nanos:null}),'без ціни');
    assert.equal(text({state:'released',cost_source:null,actual_nanos:null}),'не списано');
    assert.equal(text({cost_source:'priced_usage_estimate',actual_nanos:null,unconfirmed_nanos:2400000}),'немає рахунку, враховано $0,0024');
    assert.equal(f.ratioText(call),'×1,8');
    assert.equal(f.ratioText(lost),'—');
    assert.equal(f.ratioText({...call,estimated_nanos:0}),'—');
    assert.equal(f.estimatedText(lost),'—');
    assert.equal(f.resultText(lost),'невдало, повторно');
    assert.equal(f.resultText({...call,attempt_state:null}),'—');
    assert.equal(f.countText(0,0),'0');
    assert.equal(f.countText(2,2160000),'2 · $0,00216');
    assert.equal(f.estimatedSceneText({estimated_nanos:1200000,estimated_missing:0}),'$0,0012');
    assert.equal(f.estimatedSceneText({estimated_nanos:1200000,estimated_missing:3}),'$0,0012 (без 3 викл.)');
    assert.equal(f.sceneText({scene_id:null}),'Уся книга');
    assert.equal(f.sceneText({scene_id:'x',number:null,title:'Стара',trashed:true}),'Кошик: Стара');
  },
  copy(){
    const data={scenes:[row,{scene_id:null}],calls:[lost,call]};
    setLocale('uk');
    assert.deepEqual(f.historyTsv(data).split('\r\n').map(line=>line.split('\t')),[
      ['Надіслано','Сцена','Виклик','Роль','Модель','Оціночна, USD','Реальна, USD','Не підтверджено, USD','Різниця','Результат','Повторно','Токени входу','Токени виходу'],
      ['2026-12-25 14:05','Уся книга','—','—','openrouter · z-ai/glm-5.3','','','0,03','','невдало','так','',''],
      ['2026-12-25 14:05','1. =Перша сцена далі','Чернетка','Белетрист','openrouter · z-ai/glm-5.3','0,0012','0,00216','0','1,8','готово','ні','1000','100']]);
    setLocale('en');
    assert.deepEqual(f.historyTsv({scenes:[row],calls:[{...call,actual_nanos:1234567890000}]}).split('\r\n')[1].split('\t').slice(5,8),['0.0012','1234.56789','0']);
  },
};
await scenarios[process.argv[3]]();
