// ROLE-SETTINGS-LINK-S01: a role-setup diagnostic renders as a link to that role's settings, in both locales.
import assert from 'node:assert/strict';
const {setLocale}=await import('../../../src/storygen/web/static/i18n.js');
const {ROLE_DIAGNOSTICS,diagnosticRole,roleSettingsHref,showDiagnostic}=await import('../../../src/storygen/web/static/role-settings-link.js');
const catalog=(await import('../../../src/storygen/web/static/i18n.json',{with:{type:'json'}})).default;

for(const [key,role] of Object.entries(ROLE_DIAGNOSTICS)){
  assert.ok(catalog.uk[key]&&catalog.en[key],`catalog misses ${key}`);
  assert.equal(diagnosticRole(catalog.uk[key]),role);assert.equal(diagnosticRole(catalog.en[key]),role);
}
assert.equal(diagnosticRole('Налаштуйте модель Белетриста'),'writer');
assert.equal(diagnosticRole('Налаштуйте модель Архіваріуса'),'memory');
assert.equal(diagnosticRole('Налаштуйте окремий профіль класифікатора в ролі Стиліста'),'editor');
assert.equal(diagnosticRole('Матеріал не знайдено'),null);assert.equal(diagnosticRole(null),null);
assert.equal(roleSettingsHref('s 1','writer'),'/stories/s%201/settings?role=writer');
assert.equal(roleSettingsHref('s1','nobody'),null);assert.equal(roleSettingsHref('','writer'),null);

// A minimal DOM: textContent replaces children, as in a browser.
function element(tag){
  return {tagName:tag,isConnected:true,children:[],href:'',className:'',
    get firstChild(){return this.children[0]||null},
    get textContent(){return this.children.map(n=>n.nodeType===3?n.nodeValue:n.textContent).join('')},
    set textContent(value){this.children=value===''?[]:[{nodeType:3,nodeValue:String(value)}]},
    append(...nodes){this.children.push(...nodes)}};
}
const document={createElement:element};

await setLocale('uk');
const status=element('p');
const link=showDiagnostic(status,'Налаштуйте модель Белетриста','story-1',document);
assert.equal(status.children.length,1);assert.equal(status.children[0],link);
assert.equal(link.href,'/stories/story-1/settings?role=writer');assert.equal(link.textContent,'Налаштуйте модель Белетриста');
await setLocale('en');
assert.equal(status.children[0],link,'a locale change keeps the link');assert.equal(link.textContent,'Configure the Scribe model');

// Another diagnostic in the same element replaces the link with plain text, and the link's old text binding is gone.
assert.equal(showDiagnostic(status,'Матеріал не знайдено','story-1',document),null);
assert.equal(status.textContent,'Material not found');assert.ok(status.children.every(n=>n.nodeType===3));
await setLocale('uk');assert.equal(status.textContent,'Матеріал не знайдено');

// The English server text links too (the API may already have translated it).
const hint=element('p');assert.ok(showDiagnostic(hint,'Set up the Archivist model','story-1',document));
assert.equal(hint.children[0].href,'/stories/story-1/settings?role=memory');

// LITERARY-EDITOR-S08: the error of a review stopped by reasoning leads to the literary editor's form, in both locales.
const stopped=element('p'),answerLimit=showDiagnostic(stopped,catalog.uk['literary.server.reasoning_limit'],'story-1',document);
assert.equal(answerLimit.href,'/stories/story-1/settings?role=literary');
assert.equal(answerLimit.textContent,catalog.uk['literary.server.reasoning_limit']);
await setLocale('en');assert.equal(answerLimit.textContent,catalog.en['literary.server.reasoning_limit']);
console.log('Role settings links passed');
