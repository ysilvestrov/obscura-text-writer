// LIBRARY-PUBLISH: the «Бібліотека» block of the publication page over a fake DOM and a scripted API.
// Run: node library.mjs <repo root> <scenario>
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {makeDocument,tick} from './fact-dom.mjs';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const doc=makeDocument([]);
const {mountLibrary}=await at('library.js');
const {t,uiText,diagnostic,setLocale}=await at('i18n.js');

const KEY_URL='/api/provider-keys/OBSCURA_LIBRARY_TOKEN';
const STATE_URL='/api/stories/s1/library';
const connection={url:'https://obscurabooks.com',token:{source:'store',stored:true,store_available:true}};
const keyState={name:'OBSCURA_LIBRARY_TOKEN',source:'store',stored:true,store_available:true};
const record={url:'https://obscurabooks.com/books/e1',published_at:'2026-12-16T10:00:00Z',updated_at:'2026-12-17T09:30:00Z',package_sha256:'ab'.repeat(32),age_rating:'18+'};
const NONE={age_neutral_cover:false,not_erotica:false},BOTH={age_neutral_cover:true,not_erotica:true};
// The server gives a cover key only to books that ask for the cover confirmation.
const state=(age_rating,published=null,issues=[],confirmed=NONE,cover_key=['16+','18+'].includes(age_rating)?'k1':null)=>
  ({connection,published,age_rating,issues,confirmed,cover_key});
const failure=(status,data)=>Object.assign(new Error('Помилка сервера'),{status,data});
// The block catches request errors and shows them, so a call nobody scripted is also kept here and checked after each scenario.
const unscripted=[];
const refuse=key=>()=>{unscripted.push(key);throw new Error('unscripted '+key)};

function setup(initial){
  const host=doc.createElement('section');doc.body.append(host);
  const calls=[],routes={['GET '+STATE_URL]:()=>initial,['GET '+KEY_URL]:()=>keyState};
  const request=async(url,options={})=>{
    const key=(options.method||'GET')+' '+url;
    calls.push([key,options.body===undefined?null:JSON.parse(options.body)]);
    return (routes[key]??refuse(key))(options);
  };
  const asked=[];let answer=true;
  const confirm=async message=>{asked.push(String(message));return answer};
  const mounted=mountLibrary(host,{storyId:'s1',request,ask:confirm,i18n:{t,uiText,diagnostic,formatDate:value=>'<'+value+'>'}});
  const one=name=>host.byClass(name)[0];
  return {host,calls,routes,asked,mounted,one,answer:value=>{answer=value}};
}
const settle=async()=>{for(let i=0;i<6;i++)await tick()};

const scenarios={
  async adult_needs_both_confirmations(){
    const {calls,routes,one}=setup(state('18+'));await settle();
    assert.equal(one('library-state').textContent,'Не опубліковано');
    assert.equal(one('library-cover-confirm').hidden,false);
    assert.equal(one('library-erotica-confirm').hidden,false);
    assert.equal(one('library-cover-confirm').textContent,'Назва, обкладинка й анотація без вікових обмежень');
    assert.equal(one('library-erotica-confirm').textContent,'Твір не присвячено еротиці');
    const publish=one('library-publish'),cover=one('library-cover-input'),erotica=one('library-erotica-input');
    assert.equal(publish.textContent,'Опублікувати в бібліотеці');
    assert.equal(publish.disabled,true);
    cover.checked=true;cover.fire('change');
    assert.equal(publish.disabled,true);
    erotica.checked=true;erotica.fire('change');
    assert.equal(publish.disabled,false);
    routes['POST '+STATE_URL]=()=>state('18+',record);
    publish.click();await settle();
    assert.deepEqual(calls.filter(call=>call[0].startsWith('POST')),[['POST '+STATE_URL,{age_neutral_cover:true,not_erotica:true,cover_key:'k1'}]]);
    assert.equal(one('library-state').textContent,'Опубліковано <2026-12-16T10:00:00Z>, оновлено <2026-12-17T09:30:00Z>');
    const link=one('library-link');
    assert.deepEqual([link.hidden,link.href,link.target,link.rel,link.textContent],[false,'https://obscurabooks.com/books/e1','_blank','noopener','Відкрити сторінку книжки']);
    assert.equal(one('library-status').getAttribute('role'),'status');
    assert.equal(one('library-status').textContent,'Твір опубліковано в бібліотеці.');
    assert.equal(publish.textContent,'Оновити в бібліотеці');
    // The answer has the same rating: the author's confirmations stay ticked.
    assert.deepEqual([cover.checked,erotica.checked,publish.disabled],[true,true,false]);
  },
  async everyone_rating_has_no_confirmations(){
    const {calls,routes,one}=setup(state('0+'));await settle();
    assert.equal(one('library-cover-confirm').hidden,true);
    assert.equal(one('library-erotica-confirm').hidden,true);
    assert.equal(one('library-publish').disabled,false);
    routes['POST '+STATE_URL]=()=>state('0+',{...record,age_rating:'0+'});
    one('library-publish').click();await settle();
    assert.deepEqual(calls.filter(call=>call[0].startsWith('POST')),[['POST '+STATE_URL,{age_neutral_cover:false,not_erotica:false,cover_key:null}]]);
  },
  async sixteen_needs_only_the_cover_confirmation(){
    const {one}=setup(state('16+'));await settle();
    assert.equal(one('library-cover-confirm').hidden,false);
    assert.equal(one('library-erotica-confirm').hidden,true);
    assert.equal(one('library-publish').disabled,true);
    const cover=one('library-cover-input');cover.checked=true;cover.fire('change');
    assert.equal(one('library-publish').disabled,false);
  },
  async library_error_is_shown_and_state_kept(){
    const {routes,one}=setup(state('0+',{...record,age_rating:'0+'}));await settle();
    routes['POST '+STATE_URL]=()=>{throw failure(502,{error:'Бібліотека відповіла помилкою (503). Спробуйте пізніше.',retry_after:null})};
    one('library-publish').click();await settle();
    assert.equal(one('library-status').textContent,'Бібліотека відповіла помилкою (503). Спробуйте пізніше.');
    assert.equal(one('library-state').textContent,'Опубліковано <2026-12-16T10:00:00Z>, оновлено <2026-12-17T09:30:00Z>');
    assert.equal(one('library-publish').disabled,false);
    setLocale('en');
    assert.equal(one('library-status').textContent,'The library answered with an error (503). Try again later.');
    assert.equal(one('library-state').textContent,'Published <2026-12-16T10:00:00Z>, updated <2026-12-17T09:30:00Z>');
    assert.equal(one('library-publish').textContent,'Update in the library');
    setLocale('uk');
  },
  async buttons_are_disabled_while_a_request_runs(){
    const {routes,one}=setup(state('0+'));await settle();
    let release;routes['POST '+STATE_URL]=()=>new Promise(resolve=>{release=()=>resolve(state('0+',{...record,age_rating:'0+'}))});
    one('library-publish').click();await settle();
    assert.deepEqual([one('library-publish').disabled,one('library-unpublish').disabled],[true,true]);
    assert.equal(one('library-status').textContent,'Публікуємо в бібліотеці…');
    release();await settle();
    assert.deepEqual([one('library-publish').disabled,one('library-unpublish').disabled],[false,false]);
  },
  async issues_are_listed_and_block_publishing(){
    const {routes,one}=setup(state('0+',null,['Додайте анотацію','Сцена «Пролог» ще без прози']));await settle();
    assert.deepEqual(one('library-issues').children.map(item=>item.textContent),['Додайте анотацію','Сцена «Пролог» ще без прози']);
    assert.equal(one('library-issues-box').hidden,false);
    assert.equal(one('library-publish').disabled,true);
    setLocale('en');
    assert.deepEqual(one('library-issues').children.map(item=>item.textContent),['Add a synopsis','The scene «Пролог» has no prose yet']);
    setLocale('uk');
  },
  async refusal_lists_the_server_issues(){
    const {routes,one}=setup(state('0+'));await settle();
    assert.equal(one('library-issues-box').hidden,true);
    // The token was removed elsewhere: the refusal lists it, and the state read after it says the same.
    routes['POST '+STATE_URL]=()=>{throw failure(422,{issues:['Задайте токен публікації']})};
    routes['GET '+STATE_URL]=()=>state('0+',null,['Задайте токен публікації']);
    one('library-publish').click();await settle();
    assert.deepEqual(one('library-issues').children.map(item=>item.textContent),['Задайте токен публікації']);
    assert.equal(one('library-issues-box').hidden,false);
    assert.equal(one('library-status').textContent,'Твір ще не готовий до бібліотеки: виправте пункти вище.');
  },
  async rating_raised_elsewhere_shows_the_checkboxes(){
    const {routes,one}=setup(state('0+'));await settle();
    routes['POST '+STATE_URL]=()=>{throw failure(422,{issues:['Підтвердьте, що назва, обкладинка й анотація без вікових обмежень','Підтвердьте, що твір не присвячено еротиці']})};
    routes['GET '+STATE_URL]=()=>state('18+');
    one('library-publish').click();await settle();
    assert.deepEqual([one('library-cover-confirm').hidden,one('library-erotica-confirm').hidden],[false,false]);
    assert.equal(one('library-issues-box').hidden,true);
    assert.equal(one('library-publish').disabled,true);
    assert.equal(one('library-status').textContent,'Твір ще не готовий до бібліотеки: виправте пункти вище.');
  },
  async reopened_block_shows_the_remembered_confirmations(){
    const {one}=setup(state('18+',record,[],BOTH));await settle();
    assert.deepEqual([one('library-cover-input').checked,one('library-erotica-input').checked,one('library-publish').disabled],[true,true,false]);
  },
  async changed_card_clears_only_the_cover_confirmation(){
    const {routes,mounted,calls,one}=setup(state('18+',record,[],BOTH));await settle();
    const cover=one('library-cover-input'),erotica=one('library-erotica-input');
    routes['GET '+STATE_URL]=()=>state('18+',record,[],{age_neutral_cover:false,not_erotica:true},'k2');
    await mounted.refresh();
    assert.deepEqual([cover.checked,erotica.checked,one('library-publish').disabled],[false,true,true]);
    cover.checked=true;cover.fire('change');
    routes['POST '+STATE_URL]=()=>state('18+',record,[],BOTH,'k2');
    one('library-publish').click();await settle();
    assert.deepEqual(calls.filter(call=>call[0].startsWith('POST')),[['POST '+STATE_URL,{age_neutral_cover:true,not_erotica:true,cover_key:'k2'}]]);
    // The published card is back: its confirmation is too.
    routes['GET '+STATE_URL]=()=>state('18+',record,[],BOTH,'k1');
    cover.checked=false;await mounted.refresh();
    assert.equal(cover.checked,true);
  },
  async same_state_keeps_the_ticks_of_the_author(){
    const {mounted,one}=setup(state('18+',record,[],{age_neutral_cover:true,not_erotica:false}));await settle();
    const cover=one('library-cover-input'),erotica=one('library-erotica-input');
    cover.checked=false;cover.fire('change');erotica.checked=true;erotica.fire('change');
    await mounted.refresh();
    assert.deepEqual([cover.checked,erotica.checked],[false,true]);
  },
  async unpublishing_keeps_the_ticks_of_the_open_page(){
    const {routes,one}=setup(state('18+',record,[],BOTH));await settle();
    routes['DELETE '+STATE_URL]=()=>state('18+');
    one('library-unpublish').click();await settle();
    assert.equal(one('library-state').textContent,'Не опубліковано');
    assert.deepEqual([one('library-cover-input').checked,one('library-erotica-input').checked,one('library-publish').disabled],[true,true,false]);
  },
  async provider_key_block_without_new_options(){
    // SECURITY-002: the settings call shape (a provider field, the keys.* texts) is unchanged by the library options.
    const {mountProviderKey}=await at('provider-key.js');
    const host=doc.createElement('div');doc.body.append(host);
    const nameField=doc.createElement('input');nameField.value='VENICE_API_KEY';
    const providerField=doc.createElement('select');providerField.value='local';
    const urls=[];
    const key=mountProviderKey(host,{nameField,providerField,i18n:{t,uiText,diagnostic},request:async url=>{urls.push(url);return {name:'VENICE_API_KEY',source:null,stored:false,store_available:true}}});
    await key.refresh();
    assert.deepEqual([key.block.hidden,urls],[true,[]]);
    providerField.value='venice';await key.refresh();
    assert.deepEqual([key.block.hidden,urls],[false,['/api/provider-keys/VENICE_API_KEY']]);
    assert.equal(key.block.all(node=>node.tag==='span')[0].textContent,'Ключ провайдера');
    assert.equal(key.block.byClass('provider-key-status')[0].textContent,'Ключ не задано.');
  },
  async unpublish_asks_first(){
    const {calls,routes,asked,one,answer}=setup(state('0+',{...record,age_rating:'0+'}));await settle();
    routes['DELETE '+STATE_URL]=()=>state('0+');
    answer(false);one('library-unpublish').click();await settle();
    assert.deepEqual(asked,['Твір зникне з сайту. Файли, які хтось уже завантажив, лишаться в людей.']);
    assert.equal(calls.filter(call=>call[0].startsWith('DELETE')).length,0);
    answer(true);one('library-unpublish').click();await settle();
    assert.equal(calls.filter(call=>call[0].startsWith('DELETE')).length,1);
    assert.equal(one('library-state').textContent,'Не опубліковано');
    assert.equal(one('library-link').hidden,true);
    assert.equal(one('library-status').textContent,'Твір знято з бібліотеки.');
    assert.equal(one('library-publish').textContent,'Опублікувати в бібліотеці');
  },
  async unpublish_without_a_token_names_the_reason(){
    const {calls,routes,one}=setup(state('0+',{...record,age_rating:'0+'},['Задайте токен публікації']));await settle();
    assert.equal(one('library-unpublish').disabled,false);
    routes['DELETE '+STATE_URL]=()=>{throw failure(422,{issues:['Задайте токен публікації']})};
    one('library-unpublish').click();await settle();
    assert.deepEqual(calls.map(call=>call[0]),['GET '+STATE_URL,'GET '+KEY_URL,'DELETE '+STATE_URL,'GET '+STATE_URL]);
    assert.equal(one('library-status').textContent,'Задайте токен публікації');
    assert.deepEqual(one('library-issues').children.map(item=>item.textContent),['Задайте токен публікації']);
    assert.equal(one('library-state').textContent,'Опубліковано <2026-12-16T10:00:00Z>, оновлено <2026-12-17T09:30:00Z>');
    setLocale('en');
    assert.equal(one('library-status').textContent,'Set the publishing token');
    setLocale('uk');
  },
  async book_the_export_cannot_capture_can_still_be_unpublished(){
    const {calls,routes,one}=setup(state(null,{...record,age_rating:'0+'},['Сцену «Пролог» не вдалося прочитати']));await settle();
    assert.deepEqual(one('library-issues').children.map(item=>item.textContent),['Сцену «Пролог» не вдалося прочитати']);
    assert.deepEqual([one('library-cover-confirm').hidden,one('library-erotica-confirm').hidden],[true,true]);
    assert.deepEqual([one('library-publish').disabled,one('library-unpublish').disabled],[true,false]);
    routes['DELETE '+STATE_URL]=()=>state(null,null,['Сцену «Пролог» не вдалося прочитати']);
    one('library-unpublish').click();await settle();
    assert.deepEqual(calls.map(call=>call[0]),['GET '+STATE_URL,'GET '+KEY_URL,'DELETE '+STATE_URL]);
    assert.equal(one('library-state').textContent,'Не опубліковано');
    assert.equal(one('library-status').textContent,'Твір знято з бібліотеки.');
  },
  async connection_address_and_token(){
    const {host,calls,routes,one}=setup(state('0+'));await settle();
    const url=one('library-url');
    assert.equal(url.value,'https://obscurabooks.com');
    routes['PUT /api/library/connection']=()=>({...connection,url:'http://127.0.0.1:8797'});
    url.value=' http://127.0.0.1:8797/ ';one('library-url-save').click();await settle();
    assert.deepEqual(calls.filter(call=>call[0].startsWith('PUT /api/library')),[['PUT /api/library/connection',{url:' http://127.0.0.1:8797/ '}]]);
    assert.equal(url.value,'http://127.0.0.1:8797');
    assert.equal(one('library-status').textContent,'Адресу бібліотеки збережено.');
    const refused=Object.assign(new Error('Некоректні дані: Адреса бібліотеки має бути https://… без шляху'),{status:400});
    routes['PUT /api/library/connection']=()=>{throw refused};
    url.value='ftp://x';one('library-url-save').click();await settle();
    assert.equal(one('library-status').textContent,'Некоректні дані: Адреса бібліотеки має бути https://… без шляху');
    // The token block of SECURITY-002 under the fixed name; its name field is hidden and the value never comes back.
    const name=host.all(node=>node.tag==='input'&&node.type==='hidden')[0];
    assert.deepEqual([name.value,name.hidden],['OBSCURA_LIBRARY_TOKEN',true]);
    const key=host.byClass('provider-key')[0];
    assert.equal(key.hidden,false);
    assert.equal(key.all(node=>node.tag==='span')[0].textContent,'Токен публікації');
    assert.equal(key.byClass('provider-key-status')[0].textContent,'Токен збережено у сховищі Windows.');
    // Saving the token reads the library state again, so a «set the token» issue goes away.
    const before=calls.filter(call=>call[0]==='GET '+STATE_URL).length;
    routes['PUT '+KEY_URL]=()=>keyState;
    const input=key.byClass('provider-key-input')[0];input.value='secret-value';input.fire('input');
    key.all(node=>node.tag==='button')[0].click();await settle();
    assert.equal(calls.filter(call=>call[0]==='GET '+STATE_URL).length,before+1);
    assert.equal(input.value,'');
  },
};
await scenarios[process.argv[3]]();
assert.deepEqual(unscripted,[]);
