import {diagnostic,diagnosticKey,uiText} from './i18n.js';
import {ROLES,STAGE_ROLE} from './roles.js';
// ROLE-SETTINGS-LINK: a server diagnostic that asks the author to set up a role's model names that role; the page shows it
// as a link to the role's form in the story settings. The catalog key decides the role, so both locales match.
export const ROLE_DIAGNOSTICS=Object.freeze({
  'd_4f4ef127b79d':'planner',
  'publication.configure_writer':'writer',
  'classification.server.configure_profile':'editor',
  'summaries.error.no_role':'memory',
  'character_extract.server.no_memory_role':'memory',
  'memory_entities.server.no_memory_role':'memory',
  'fact_check.server.no_memory_role':'memory',
  'place_setting.server.no_memory_role':'memory',
  'place_compare.server.no_memory_role':'memory',
  'literary.server.no_role':'literary',
  'literary.server.reasoning_limit':'literary',
  'memory_facts.server.no_auditor':STAGE_ROLE.audit_prose,
});
export function diagnosticRole(text){
  const key=diagnosticKey(text);
  return key&&Object.hasOwn(ROLE_DIAGNOSTICS,key)?ROLE_DIAGNOSTICS[key]:null;
}
export function roleSettingsHref(story,role){
  if(!ROLES.includes(role)||typeof story!=='string'||!story)return null;
  return `/stories/${encodeURIComponent(story)}/settings?${new URLSearchParams({role})}`;
}
// Writes the diagnostic into `element`: a link for a role-setup diagnostic, plain text otherwise. The element's own text
// binding is cleared first, so a locale change re-renders the link's text and never wipes the link.
export function showDiagnostic(element,text,story,document=globalThis.document){
  const href=roleSettingsHref(story,diagnosticRole(text));
  if(!href){uiText(element,'textContent',()=>diagnostic(text));return null}
  uiText(element,'textContent',()=>'');
  const link=document.createElement('a');link.href=href;link.className='role-settings-link';
  uiText(link,'textContent',()=>diagnostic(text));element.append(link);
  return link;
}
