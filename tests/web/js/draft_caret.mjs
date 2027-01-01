// WORKSPACE-TRANSITION-S06: who may put the caret into a draft whose comments have just been read.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {createDraftCaret}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/draft-caret.js'));
const body={},material={},tab={},row={},field={},text={};
function setup(at=body){
  const t={at,placed:0};
  t.caret=createDraftCaret({active:()=>t.at,body:()=>body,material:()=>material,inText:node=>node===text});
  t.move=to=>{t.at=to;t.caret.moved(to)};
  t.place=()=>{t.caret.place(()=>{t.placed++});return t.placed};
  return t;
}
// An opening places the caret once; nothing is left for a later reload.
{const t=setup(tab);t.caret.open(tab);t.caret.take();assert.equal(t.place(),1);assert.equal(t.place(),1)}
// The control was redrawn during the load, so the focus fell to the body.
{const t=setup(tab);t.caret.open(tab);t.at=body;assert.equal(t.place(),1)}
// A click on the locked text focuses the panel around it.
{const t=setup();t.caret.open();t.move(material);assert.equal(t.place(),1)}
// The author types elsewhere when a slow page opens the draft.
{const t=setup(field);t.caret.open();t.at=body;assert.equal(t.place(),0)}
// A visit to another control cancels the claim, even when the focus is nowhere at the end.
{const t=setup(tab);t.caret.open(tab);t.move(field);t.at=body;assert.equal(t.place(),0)}
{const t=setup(text);t.caret.hold();t.move(row);t.at=body;assert.equal(t.place(),0)}
// No claim, no caret.
{const t=setup();assert.equal(t.place(),0);t.caret.open();t.caret.forbid();assert.equal(t.place(),0)}
// A reload that read no comments leaves nothing; one that took the claim keeps it through the next version.
{const t=setup(text);t.caret.hold();t.caret.settle();t.at=body;assert.equal(t.place(),0)}
{const t=setup();t.caret.open();t.caret.take();t.caret.settle();t.caret.take();assert.equal(t.place(),1)}
// Leaving the draft drops its taken claim, not the claim of the opening that replaces it.
{const t=setup();t.caret.open();t.caret.take();t.caret.release();assert.equal(t.place(),0)}
{const t=setup(row);t.caret.open(row);t.caret.release();assert.equal(t.place(),1)}
