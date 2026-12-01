import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {sceneStatus,liveScene}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/workspace-status.js'));
const scene=(heads,needs_review=false)=>({id:'s1',heads,needs_review});
const cases=[
  [scene({}),{},'not_started','Не почато'],
  [scene({},true),{},'not_started','Не почато'],
  [scene({brief:'b'}),{},'no_text','Немає тексту'],
  [scene({brief:'b',draft:'d'}),{},'draft','Є чернетка'],
  [scene({brief:'b',draft:'d'}),{s1:{validity:'incomplete'}},'draft','Є чернетка'],
  [scene({draft:'d',prose:'p'}),{s1:{validity:'incomplete',prose:'current'}},'prose','Текст створено'],
  // VALID-LINKS: a scene with a brief and prose shows the validity of its links.
  [scene({brief:'b',draft:'d',prose:'p'}),{s1:{validity:'valid'}},'valid','Валідна'],
  [scene({brief:'b',draft:'d',prose:'p'}),{s1:{validity:'unchecked'}},'unchecked','Не перевірено'],
  [scene({brief:'b',draft:'d',prose:'p'}),{s1:{validity:'discrepancy'}},'discrepancy','Розбіжність'],
  // Without a validity (an older view), stale prose or the scene flag is still unchecked.
  [scene({draft:'d',prose:'p'},true),{},'unchecked','Не перевірено'],
  [scene({draft:'d',prose:'p'}),{s1:{prose:'pending'}},'unchecked','Не перевірено'],
  [scene({draft:'d',prose:'p'}),{s1:{prose:'current'}},'prose','Текст створено'],
  // SCENE-OUTLINE-S11: an outline draft head without prose is «конспект»; with prose the prose status wins.
  [scene({brief:'b',draft:'d'}),{s1:{draft_form:'outline'}},'outline','конспект'],
  [scene({draft:'d',prose:'p'}),{s1:{draft_form:'outline',prose:'current'}},'prose','Текст створено'],
];
for(const [input,impact,key,label] of cases)assert.deepEqual(sceneStatus(input,impact),{key,label},JSON.stringify(input));
assert.deepEqual(sceneStatus(scene({brief:'b'}),undefined),{key:'no_text',label:'Немає тексту'});
// Cross-review #3: the status row reads the refreshed scene metadata, not the scene object kept for the buffer.
const kept={id:'s1',heads:{}},fresh={id:'s1',heads:{draft:'d'}};
assert.equal(liveScene(kept,[fresh]),fresh);assert.equal(liveScene(kept,[]),kept);assert.equal(liveScene(null,[fresh]),null);
