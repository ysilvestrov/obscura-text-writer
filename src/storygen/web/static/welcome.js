// ONBOARDING-WIZARD (spec 2026-12-05 §6): the /welcome page. The server decides the step and the next action
// (GET /api/onboarding/state); the page renders one step and lets the author go back to the steps already passed.
import {api,json,notice} from "/static/api.js";

export function installWelcome({document}){
  const main=document.querySelector('#welcome');
  if(!main)return;
  const sections=[...main.querySelectorAll('.welcome-step')];
  const show=step=>{main.dataset.step=step;for(const section of sections)section.hidden=section.dataset.step!==step};
  main.querySelectorAll('[data-goto]').forEach(button=>button.addEventListener('click',()=>show(button.dataset.goto)));
  return {main,show,api,json,notice};
}
