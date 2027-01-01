import {t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML,diagnostic} from './i18n.js';
import {showDiagnostic} from './role-settings-link.js';
// A reusable panel. Content is always text; publication is performed by the API.
// REVIEW-BULK-SELECT-S02: an edit "without letters" keeps every word (letters, marks, digits; case-sensitive)
// of its sentence: dashes, quotes, punctuation, spaces and apostrophes inside words may change, joining or splitting words may not.
const WORDS=/[\p{L}\p{M}\p{N}]+/gu;
export function typographicEdit(edit){
  if(!edit||edit.original===edit.replacement)return false;
  const words=text=>((edit.context_before||'')+text+(edit.context_after||'')).match(WORDS)||[];
  const before=words(edit.original),after=words(edit.replacement);
  return before.length===after.length&&before.every((word,i)=>word===after[i]);
}
// EDIT-SENTENCE-GROUPS-S06: the author's sentence against the original, word by word (LCS over words, spaces and
// punctuation), so «Було» and «Ваш варіант» mark only what changed. A space between two changed tokens joins them.
// An apostrophe or hyphen belongs to a word only between letters: quotes around a word are tokens of their own.
const TOKENS=/[\p{L}\p{M}\p{N}]+(?:['’ʼ-][\p{L}\p{M}\p{N}]+)*|\s+|[^\s\p{L}\p{M}\p{N}]/gu;
export function wordDiff(before,after){
  const a=before.match(TOKENS)||[],b=after.match(TOKENS)||[];
  const lcs=Array.from({length:a.length+1},()=>new Array(b.length+1).fill(0));
  for(let i=a.length-1;i>=0;i--)for(let j=b.length-1;j>=0;j--)lcs[i][j]=a[i]===b[j]?lcs[i+1][j+1]+1:Math.max(lcs[i+1][j],lcs[i][j+1]);
  const left=[],right=[];let i=0,j=0;
  while(i<a.length||j<b.length){
    if(i<a.length&&j<b.length&&a[i]===b[j]){left.push([a[i++],false]);right.push([b[j++],false])}
    else if(j<b.length&&(i===a.length||lcs[i][j+1]>=lcs[i+1][j]))right.push([b[j++],true]);
    else left.push([a[i++],true]);
  }
  const parts=side=>{
    side.forEach(([text,changed],k)=>{if(!changed&&/^\s+$/.test(text)&&side[k-1]?.[1]&&side[k+1]?.[1])side[k][1]=true});
    const merged=[];for(const [text,changed] of side){const last=merged.at(-1);if(last&&last.changed===changed)last.text+=text;else merged.push({text,changed})}
    return merged;
  };
  return [parts(left),parts(right)];
}
export function mountChangeReview({host,state,api,json,notice,onApplied,onQueued=()=>{},onAvailability=()=>{},adapter={}}){
  const rewrite=adapter.kind==='rewrite';
  const url=(scene,attempt='',suffix='')=>`/api/scenes/${scene}/${rewrite?'rewrites':'copyedits'}${attempt?'/'+attempt:''}${suffix}`;
  const extra=()=>adapter.extraBody?.(current)||{};
  const panel=document.createElement('details'),summary=document.createElement('summary');
  panel.className='copyedit-review';uiText(summary,"textContent",()=>(t(rewrite?'rewrite.review':'m_bffeda2756af')));panel.append(summary);host.append(panel);
  const help=document.createElement('p');uiText(help,"textContent",()=>(t(rewrite?'rewrite.review_help':'m_57d964c1b1d5')));
  const label=document.createElement('label');uiText(label,"textContent",()=>(t(rewrite?'rewrite.proposal':'m_7d99bd9b5f5c')));const select=document.createElement('select');uiAttr(select,'aria-label',()=>(t(rewrite?'rewrite.proposal':'m_7d99bd9b5f5c')));label.append(select);
  const open=document.createElement('button');open.type='button';open.className='secondary';uiText(open,"textContent",()=>(t("m_36054168b4b9")));
  const info=document.createElement('p');info.setAttribute('role','status');
  const reselect=document.createElement('p');reselect.className='muted';reselect.setAttribute('data-review-reselect','');reselect.hidden=true;uiText(reselect,'textContent',()=>t('rewrite.reselect_hint'));
  const edits=document.createElement('div');edits.className='copyedit-items';
  const selectAll=document.createElement('button');selectAll.type='button';selectAll.className='secondary';selectAll.setAttribute('data-review-select-all','');
  const selectTypography=document.createElement('button');selectTypography.type='button';selectTypography.className='secondary';selectTypography.setAttribute('data-review-select-typography','');uiText(selectTypography,'textContent',()=>t('change_review.select_typography'));uiAttr(selectTypography,'title',()=>t('change_review.select_typography_hint'));
  const bulk=document.createElement('div');bulk.className='copyedit-bulk';bulk.append(selectAll,selectTypography);
  const apply=document.createElement('button');apply.type='button';uiText(apply,"textContent",()=>(t(rewrite?'rewrite.apply':'m_fe2b5dd6eb18')));
  apply.setAttribute('data-review-accept','');if(rewrite)apply.className='secondary';
  const showSelection=document.createElement('button');showSelection.type='button';showSelection.className='secondary';uiText(showSelection,"textContent",()=>(t("m_2a4b06799113")));
  const selectedText=document.createElement('pre');selectedText.className='copyedit-selected-text';uiAttr(selectedText,'aria-label',()=>(t("m_a55579f6a944")));
  const warnings=document.createElement('p');warnings.className='muted';
  const warningText=list=>(list||[]).map(diagnostic).join(' ');  // server warnings are Ukrainian catalog texts
  const proposalNote=document.createElement('p');proposalNote.className='muted';proposalNote.setAttribute('data-editor-import-note','');proposalNote.hidden=true;
  // DRAFT-CHAIN: the last decision was made by the chain, not by the author.
  const autoNote=document.createElement('p');autoNote.className='muted';autoNote.setAttribute('data-review-auto','');autoNote.hidden=true;uiText(autoNote,'textContent',()=>t('draft_chain.ui.auto_accepted'));
  const classify=document.createElement('button');classify.type='button';classify.className='secondary';uiText(classify,"textContent",()=>(t("m_ea091064bccc")));
  const classificationInfo=document.createElement('p');classificationInfo.className='muted';
  panel.append(help,label,open,info,reselect,proposalNote,autoNote,warnings,bulk,edits,showSelection,selectedText,apply,classify,classificationInfo);
  let current=null,choices=[],busy=false,previewLoading=false,sceneId=null,latestId=null,listEpoch=0,previewEpoch=0;
  let attemptStates=new Map(),readId=null;
  let assembled=null,selectionLoading=false,selectionEpoch=0;
  // EDIT-SENTENCE-GROUPS-S04: groups the author split (smallest index); restored only from the last decision.
  let split=new Set(),toggles=[];
  const splitGroups=()=>(current?.groups||[]).filter(g=>g.units?.length>1&&split.has(g.indices[0])).map(g=>g.indices[0]);
  const splitBody=()=>{const groups=splitGroups();return groups.length?{split_groups:groups}:{}};
  // EDIT-SENTENCE-GROUPS-S06: the author's own sentence for a group (smallest index → text); S07: a decided
  // rewrite restores them from its last decision, an accepted copyedit has them in the manual prose instead.
  let variants=new Map(),editing=null,typed=null,beforeEditing=null;  // the selection when the field opened: Cancel restores it
  const variantBody=()=>variants.size?{author_variants:Object.fromEntries(variants)}:{};
  const sentenceOf=parts=>(parts||[]).map(part=>part.text).join('');
  const decidedVariants=data=>new Map(Object.entries(data.decisions?.at(-1)?.author_variants||{}).map(([group,text])=>[Number(group),text]));
  const variantKey=map=>JSON.stringify([...map].sort((a,b)=>a[0]-b[0]));
  const canVary=edit=>!!edit.before_parts;
  function setVariant(group,text){
    if(reason().trim())return;
    const row=current.groups.find(g=>g.indices[0]===group),keep=chosen();editing=typed=null;variants.delete(group);
    if(text===sentenceOf(row.after_parts))row.indices.forEach(index=>keep.add(index));  // the proposal itself: the edit, selected
    else{row.indices.forEach(index=>keep.delete(index));if(text!==null&&text!==sentenceOf(row.before_parts))variants.set(group,text)}
    assembled=null;render(current,keep)
  }
  function startVariant(group){if(held())return;const keep=chosen();beforeEditing=new Set(keep);editing=group;render(current,keep)}
  function stopVariant(){const keep=beforeEditing||chosen();editing=typed=null;beforeEditing=null;render(current,keep)}
  const chosen=()=>new Set(choices.flatMap(c=>c.checked?c.editIndices:c.indeterminate?c.partial:[]));
  function toggleSplit(group,on){if(held())return;const keep=chosen();on?split.add(group):split.delete(group);render(current,keep)}
  function selectionChanged(){selectionEpoch++;if(!selectionReady())uiText(selectedText,"textContent",()=>(t("m_94bbf9a6cf09")));updateAvailability()}
  // A borderless icon button: its name is the tooltip and the accessible label.
  function iconButton(key,icon,onclick){const button=document.createElement('button');button.type='button';button.className='copyedit-icon-button';uiAttr(button,'aria-label',key);uiAttr(button,'title',key);const glyph=document.createElement('span');glyph.className='icon icon-'+icon;glyph.setAttribute('aria-hidden','true');button.append(glyph);button.onclick=event=>{event?.preventDefault();event?.stopPropagation();onclick()};toggles.push(button);return button}
  function splitButton(key,onclick,className='copyedit-split-toggle'){const button=document.createElement('button');button.type='button';button.className='secondary '+className;uiText(button,'textContent',key);button.onclick=event=>{event?.preventDefault();event?.stopPropagation();onclick()};toggles.push(button);return button}
  function clearSelection(){proposalNote.hidden=autoNote.hidden=true;assembled=null;selectionEpoch++;selectionLoading=false;uiText(selectedText,"textContent",()=>(''));uiText(warnings,"textContent",()=>(''));uiText(classificationInfo,"textContent",()=>(''))}
  const indices=()=>choices.flatMap(c=>c.checked?c.editIndices:[]).sort((a,b)=>a-b);
  const selectionKey=()=>JSON.stringify([indices(),variantKey(variants)]);
  const unresolved=()=>choices.some(c=>c.indeterminate);
  const selectionReady=()=>!unresolved()&&(current?.protocol_version!==2||(assembled?.fingerprint===current.proposal_fingerprint&&assembled?.key===selectionKey()));
  // R23-APPLY-S04: a decided rewrite can take another selection; the boxes of the last decision need no new preview.
  const decided=()=>rewrite&&!!current?.decisions?.length;
  const sameList=(left,right)=>JSON.stringify(left)===JSON.stringify([...(right||[])].sort((a,b)=>a-b));
  const appliedBoxes=()=>decided()&&!unresolved()&&sameList(indices(),current.decisions.at(-1).selected_indices)&&variantKey(variants)===variantKey(decidedVariants(current));
  const applied=()=>appliedBoxes()&&sameList(splitGroups(),current.decisions.at(-1).split_groups);
  const ready=()=>selectionReady()||appliedBoxes();
  const hasChanges=()=>!!current&&(current.has_changes??current.edits.some(e=>e.original!==e.replacement));
  function reason(){return busy?t("m_08ee1e43995d"):previewLoading?t("m_e1dafad3f121"):!state.scene?t("m_f0f1417db6de"):state.saving?t("m_1322882bbef7"):state.dirty?t("m_a4c2e86ecc1a"):state.characterDirty?t("m_c2fa0cfd122f"):!current?(unread&&waiting?t('change_review.read_failed'):t("m_7e42688654c2")):adapter.blocked?.()?adapter.blocked():!hasChanges()?t("m_c0b819b5b279"):!current.can_apply?(current.reason||t("m_1f54fb7a81a9")):''}
  // EDIT-SENTENCE-GROUPS-S06: an open field waits for «Готово» or «Скасувати»: no other action may drop the typed sentence.
  // R20-WORKSPACE-S13: a selection waits to be accepted: no decision yet, or another choice than the applied one. While the
  // proposal is read again, or could not be, the last answer holds: a failed read is not a decision.
  let waiting=false,unread=false;
  const isWaiting=()=>unread&&!current?waiting:(waiting=hasChanges()&&!!current?.can_apply&&(!current.decisions?.length||!applied()));
  // An empty selection is assembled without asking and may be applied by its own button; the paid «Редагувати» waits until
  // the author has asked to see it, or one press on a new proposal would reject it whole.
  const seen=()=>ready()&&(!rewrite||appliedBoxes()||!assembled?.unasked);
  const held=()=>reason().trim()||(editing!==null?t('author_variant.finish_first'):'');
  function updateAvailability(){onAvailability({open:isWaiting(),ready:!held()&&seen()&&!applied(),reason:held()||(!seen()?t("m_0cd4e9e1948c"):applied()?t('rewrite.already_applied'):''),hasChanges:hasChanges(),pending:hasChanges()&&!current?.decisions?.length&&!!current?.can_apply});help.hidden=!!current&&!hasChanges();classificationInfo.hidden=!hasChanges();apply.hidden=!!current&&!hasChanges();showSelection.hidden=!!current&&!hasChanges();selectedText.hidden=!hasChanges();const message=held();const allChecked=allSelected();bulk.hidden=!hasChanges();selectAll.disabled=!!message||!choices.length;uiText(selectAll,'textContent',()=>t(allChecked?'change_review.clear_all':'rewrite.select_all'));selectTypography.disabled=!!message||!typographyPending().length;apply.disabled=!!message||!ready()||applied();reselect.hidden=!decided()||!current.can_apply;if(current||!previewLoading&&!busy)open.hidden=decided()&&!current.can_apply;uiText(apply,"title",()=>(diagnostic(message)||(unresolved()?t("m_f5ad568e5569"):!ready()?t("m_7c6afe03778e"):applied()?t('rewrite.already_applied'):rewrite?t('rewrite.apply_hint'):'')));for(const input of choices)input.disabled=!!message;for(const toggle of toggles)toggle.disabled=!!(toggle.ownField?reason().trim():message);open.disabled=select.disabled=busy||editing!==null||!state.scene||!!adapter.blocked?.();showSelection.disabled=!!message||selectionLoading||unresolved();showSelection.className=hasChanges()&&!showSelection.disabled&&!ready()?'':'secondary';classify.hidden=rewrite||current?.protocol_version!==2||!hasChanges();classify.disabled=!!message||!current?.can_classify;uiText(classify,"title",()=>(diagnostic(current?.classification_reason)||diagnostic(message)));uiText(info,"textContent",()=>(diagnostic(message)||t("m_9ac04dc56df6",{p0:(choices.filter(c=>c.checked).length),p1:(choices.length),p2:(current.decisions.length)})+(unresolved()?t("m_521285129056"):!ready()?t("m_f821edf97ae7"):'')))}
  // REVIEW-BULK-SELECT: local selection only, like clicking the boxes by hand; the assembled preview must be requested again.
  const allSelected=()=>choices.length>0&&choices.every(c=>c.checked&&!c.indeterminate);
  const typographyPending=()=>choices.filter(c=>!(c.checked&&!c.indeterminate)&&c.editIndices.every(index=>typographicEdit(current?.edits?.[index])));
  function setChecked(inputs,on){
    for(const input of inputs){input.checked=on;input.indeterminate=false;}
    for(const refresh of new Set(inputs.map(c=>c.refreshSplit).filter(Boolean)))refresh();
    assembled=null;selectionChanged();
  }
  selectAll.onclick=()=>{if(held()||!choices.length)return;setChecked(choices,!allSelected())};
  selectTypography.onclick=()=>{if(held())return;const pending=typographyPending();if(pending.length)setChecked(pending,true)};
  function render(data,preserved=null){
    if(!preserved){clearSelection();split=new Set(data.decisions?.at(-1)?.split_groups||[]);variants=decidedVariants(data);editing=typed=null}
    adapter.onReview?.(data);
    current=data;choices=[];toggles=[];edits.replaceChildren();
    const selected=preserved||new Set(data.decisions.length?data.decisions.at(-1).selected_indices:(data.default_selected_indices??data.edits.map((_,i)=>i)));
    uiText(warnings,"textContent",()=>warningText(data.warnings));
    autoNote.hidden=data.decisions?.at(-1)?.mode!=='auto';
    proposalNote.hidden=data.source!=='editor_import';uiText(proposalNote,"textContent",()=>(data.source==='editor_import'?t('editor_import.proposal_note'):''));
    const history=data.classification_history||[],last=history.at(-1);
    const statuses={get completed(){return t("m_71fb1279f355")},get failed(){return t("m_5d7bd00d31cf")},get running(){return t("m_e36f5ec8b962")},get cancelled(){return t("m_7b52c9f5fa73")},get interrupted(){return t("m_df6c9d11fd91")}};
    // ROLE-SETTINGS-LINK: with no classifier profile the bare reason links to the Redactor's settings.
    if(!data.classification_provider&&!data.classification&&!last&&data.classification_reason)showDiagnostic(classificationInfo,data.classification_reason,state.storyId);
    else uiText(classificationInfo,"textContent",()=>((data.classification_provider?t("m_9012a3510d66",{p0:(data.classification_provider.model),p1:(data.classification_provider.provider)}):'')+(data.classification?t("m_791e2bfe3efc",{p0:(data.classification_advice_model||'')}):'')+(last?t("m_c3b35dc36426",{p0:(statuses[last.state]||last.state),p1:(diagnostic(last.error)?' · '+diagnostic(last.error):'')}):(diagnostic(data.classification_reason)||''))));
    const rows=data.groups??data.edits.map((edit,index)=>({...edit,indices:[index]}));
    const kindLabels={get grammar(){return t("m_47cc828f5912")},get spelling(){return t("m_d24ca9b3179c")},get punctuation(){return t("m_50d0f64a2654")},get wording(){return t("m_a668090555ad")},get unclassified(){return t("m_8537b35c8b70")},get mixed(){return t("m_263fd5722361")}};
    const kindText=edit=>kindLabels[edit.category]||edit.category;
    const hints=(content,list)=>{for(const index of list){
      const advice=data.classification?.changes.find(c=>c.index===index);
      if(advice){const hint=document.createElement('small');const categories={get grammar(){return t("m_47cc828f5912")},get spelling(){return t("m_d24ca9b3179c")},get punctuation(){return t("m_50d0f64a2654")},get wording(){return t("m_a668090555ad")},get style(){return t("m_f6a2879f703d")},get meaning(){return t("m_b27ca992c5f6")},get formatting(){return t("m_ec4994865a1d")},get mixed(){return t("m_1c3a73c9781a")},get uncertain(){return t("m_f6894ee2b8e7")}},assessments={get improvement(){return t("m_1fbe594daa88")},get regression(){return t("m_08e7332a4fd3")},get neutral(){return t("m_7213794ddfa8")},get uncertain(){return t("m_d35f25d1cbc6")}};uiText(hint,"textContent",()=>(t("m_9bc97c4b9891",{p0:(categories[advice.category]||advice.category),p1:(assessments[advice.assessment]||advice.assessment),p2:(advice.explanation)})));content.append(hint)}
    }};
    for(const edit of (hasChanges()?rows:[])){
      const group=edit.indices[0],splittable=edit.units?.length>1;
      if(splittable&&split.has(group)){
        // One copy of the sentence per part: only that part is shown as del → ins.
        const block=document.createElement('div');block.className='copyedit-split';block.dataset.splitGroup=group;
        const head=document.createElement('div');head.className='copyedit-item-head';
        const kind=document.createElement('strong');uiText(kind,'textContent',()=>kindText(edit)+t('edit_split.split_suffix'));
        head.append(kind,splitButton(()=>t('edit_split.split_together'),()=>toggleSplit(group,false)));block.append(head);
        const result=document.createElement('p');result.className='copyedit-sentence copyedit-split-result';result.setAttribute('data-split-result','');
        const parts=[];
        const refresh=()=>{const picked=new Set(parts.flatMap(c=>c.checked?c.editIndices:[]));const text=edit.before_parts.map((part,i)=>part.changed&&picked.has(part.index)?edit.after_parts[i].text:part.text).join('');uiText(result,'textContent',()=>t('edit_split.split_result',{p0:text}))};
        for(const unit of edit.units){
          const item=document.createElement('label');item.className='copyedit-item';
          const input=document.createElement('input');input.type='checkbox';input.editIndices=unit;input.partial=[];input.checked=unit.every(index=>selected.has(index));input.refreshSplit=refresh;input.onchange=()=>{refresh();selectionChanged()};choices.push(input);parts.push(input);
          const content=document.createElement('span'),sentence=document.createElement('p');sentence.className='copyedit-sentence';
          edit.before_parts.forEach((part,i)=>{
            if(part.changed&&unit.includes(part.index)){const del=document.createElement('del'),ins=document.createElement('ins');uiText(del,'textContent',()=>part.text);uiText(ins,'textContent',()=>edit.after_parts[i].text);sentence.append(del,ins)}
            else{const span=document.createElement('span');uiText(span,'textContent',()=>part.text);sentence.append(span)}
          });
          content.append(sentence);hints(content,unit);item.append(input,content);block.append(item);
        }
        refresh();block.append(result);
        if(rewrite){const location=document.createElement('small');location.className='copyedit-split-location';uiText(location,'textContent',()=>t('rewrite.location.'+edit.location));block.append(location)}
        edits.append(block);continue;
      }
      if(canVary(edit)&&(variants.has(group)||editing===group)){
        // The author's sentence replaces the proposal: no checkbox, the original stays visible.
        const block=document.createElement('div');block.className='copyedit-item copyedit-variant';block.dataset.variantGroup=group;
        const head=document.createElement('div');head.className='copyedit-item-head';
        const kind=document.createElement('strong');uiText(kind,'textContent',()=>kindText(edit));head.append(kind);
        const was=document.createElement('p');was.className='copyedit-sentence';
        const caption=document.createElement('span');caption.className='copyedit-line-label';uiText(caption,'textContent',()=>msg("m_d3481e5cb0ae"));was.append(caption);
        // While editing: the editor's own marks; with a saved variant: what the author's sentence changes.
        const [wasParts,mineParts]=variants.has(group)&&editing!==group?wordDiff(sentenceOf(edit.before_parts),variants.get(group)):[edit.before_parts,null];
        for(const part of wasParts){const span=document.createElement(part.changed?'del':'span');uiText(span,'textContent',()=>part.text);was.append(span)}
        block.append(head,was);
        if(editing===group){
          const field=document.createElement('textarea');field.className='copyedit-variant-field';field.rows=3;field.value=typed??variants.get(group)??sentenceOf(edit.after_parts);field.oninput=()=>{typed=field.value};uiAttr(field,'aria-label',()=>t('author_variant.field'));
          const actions=document.createElement('div');actions.className='copyedit-variant-actions';
          actions.append(splitButton(()=>t('author_variant.done'),()=>setVariant(group,field.value),'copyedit-variant-toggle'),splitButton(()=>t('author_variant.cancel'),stopVariant,'copyedit-variant-toggle'));
          for(const own of actions.children)own.ownField=true;  // the way out of the open field
          block.append(field,actions);
        }else{
          const buttons=document.createElement('span');buttons.className='copyedit-item-actions';
          buttons.append(iconButton(()=>t('author_variant.edit'),'pencil',()=>startVariant(group)),iconButton(()=>t('author_variant.revert'),'undo',()=>setVariant(group,null)));
          head.append(buttons);
          const mine=document.createElement('p');mine.className='copyedit-sentence';
          const label=document.createElement('span');label.className='copyedit-line-label';uiText(label,'textContent',()=>t('author_variant.label'));mine.append(label);
          for(const part of mineParts){const span=document.createElement(part.changed?'ins':'span');uiText(span,'textContent',()=>part.text);mine.append(span)}
          block.append(mine);
        }
        if(rewrite){const location=document.createElement('small');location.className='copyedit-variant-location';uiText(location,'textContent',()=>t('rewrite.location.'+edit.location));block.append(location)}
        edits.append(block);continue;
      }
      const item=document.createElement('label');item.className='copyedit-item';
      const input=document.createElement('input');input.type='checkbox';input.editIndices=edit.indices;input.partial=edit.indices.filter(index=>selected.has(index));input.checked=edit.indices.every(index=>selected.has(index));input.indeterminate=!input.checked&&input.partial.length>0;input.onchange=()=>{input.indeterminate=false;selectionChanged()};choices.push(input);
      const content=document.createElement('span'),kind=document.createElement('strong');uiText(kind,"textContent",()=>kindText(edit));
      const original=document.createElement('del');uiText(original,"textContent",()=>(edit.original));
      const replacement=document.createElement('ins');uiText(replacement,"textContent",()=>(edit.replacement));
      if(splittable||canVary(edit)){
        const head=document.createElement('div');head.className='copyedit-item-head';head.append(kind);
        const buttons=document.createElement('span');buttons.className='copyedit-item-actions';
        if(canVary(edit))buttons.append(iconButton(()=>t('author_variant.edit'),'pencil',()=>startVariant(group)));
        if(splittable)buttons.append(splitButton(()=>t('edit_split.split',{p0:edit.units.length}),()=>toggleSplit(group,true)));
        head.append(buttons);content.append(head)
      }
      else content.append(kind);
      for(const [caption,change,parts,tag]of [[msg("m_d3481e5cb0ae"),original,edit.before_parts,'del'],[msg("m_729db2d9951b"),replacement,edit.after_parts,'ins']]){
        const sentence=document.createElement('p');sentence.className='copyedit-sentence';
        const label=document.createElement('span');label.className='copyedit-line-label';uiText(label,"textContent",()=>(caption));
        const before=document.createElement('span');uiText(before,"textContent",()=>(edit.context_before||''));
        const after=document.createElement('span');uiText(after,"textContent",()=>(edit.context_after||''));
        if(parts){sentence.append(label);for(const part of parts){const span=document.createElement(part.changed?tag:'span');uiText(span,"textContent",()=>(part.text));sentence.append(span)}}
        else sentence.append(label,before,change,after);
        content.append(sentence);
      }
      if(rewrite){const location=document.createElement('small');uiText(location,'textContent',()=>t('rewrite.location.'+edit.location));content.append(location);}
      hints(content,edit.indices);
      item.append(input,content);edits.append(item);
    }
    if(!hasChanges())for(const option of select.children){if(option.value===data.attempt_id)uiText(option,"textContent",()=>option.dataset.createdAt+(option.dataset.source==='editor_import'?t('editor_import.proposal_label'):'')+t("m_d0e75138d549"))}
    if(!hasChanges()){const empty=document.createElement('p');uiText(empty,"textContent",()=>(t("m_9dff3d6086f5")));edits.append(empty)}
    if(!indices().length&&!variants.size){assembled={fingerprint:data.proposal_fingerprint,key:selectionKey(),text:data.original,warnings:[],unasked:true};uiText(selectedText,"textContent",()=>(data.original))}
    else uiText(selectedText,"textContent",()=>(selectionReady()?assembled?.text||data.preview:t("m_3470cfbe73cc")));
    if(selectionReady()&&assembled)uiText(warnings,"textContent",()=>warningText(assembled.warnings));
    updateAvailability();
  }
  async function loadPreview(){
    if(!state.scene||!select.value){adapter.onReview?.(null);current=null;waiting=unread=false;choices=[];clearSelection();edits.replaceChildren();updateAvailability();return}
    const selectedId=select.value,scene=state.scene.id,epoch=++previewEpoch;
    const previousFingerprint=current?.proposal_fingerprint,previousDecisions=current?.decisions?.length;
    // A proposal not read before: the list says whether it still needs a decision.
    if(readId!==selectedId){readId=selectedId;waiting=attemptStates.get(selectedId)==='needs_review'}
    unread=true;
    const preserved=current?.attempt_id===selectedId&&(editing!==null||!unresolved())?chosen():null;
    if(editing===null)current=null;  // an open field keeps its proposal, so a failed or repeated read loses nothing typed
    previewLoading=true;updateAvailability();
    try{
      const data=await api(url(scene,selectedId));
      if(epoch!==previewEpoch||state.scene?.id!==scene||select.value!==selectedId)return;
      unread=false;
      // DRAFT-CHAIN: a decision made elsewhere (the chain) since the last read replaces the boxes; only an open field holds them.
      const same=previousFingerprint===data.proposal_fingerprint&&(editing!==null||previousDecisions===data.decisions?.length);
      render(data,same?preserved:null);
    }catch(error){if(epoch===previewEpoch){if(editing===null){current=null;choices=[];edits.replaceChildren()}notice(error.message,'error')}}
    finally{if(epoch===previewEpoch){previewLoading=false;updateAvailability()}}
  }
  async function reload(){
    const epoch=++listEpoch,scene=state.scene?.id;
    if(scene!==sceneId){adapter.onReview?.(null);sceneId=scene;latestId=null;current=null;editing=typed=null;waiting=unread=false;choices=[];clearSelection();previewLoading=false;edits.replaceChildren();select.replaceChildren();previewEpoch++;updateAvailability()}
    if(!scene){updateAvailability();return}
    try{
      const data=await api(url(scene));
      if(epoch!==listEpoch||scene!==state.scene?.id)return;
      attemptStates=new Map(data.attempts.map(a=>[a.id,a.state]));
      const previous=select.value;select.replaceChildren();
      for(const attempt of [...data.attempts].reverse()){const option=document.createElement('option');option.value=attempt.id;option.dataset.createdAt=attempt.created_at.slice(0,19);if(attempt.source==='editor_import')option.dataset.source='editor_import';uiText(option,"textContent",()=>(attempt.created_at.slice(0,19)+(attempt.source==='editor_import'?t('editor_import.proposal_label'):'')+(attempt.state==='needs_review'?t("m_3e50d5900f81"):'')));select.append(option)}
      // A pass that appeared since the last list becomes the shown one; otherwise the author's choice stays.
      const latest=data.attempts.at(-1)?.id||'',fresh=latest!==latestId;latestId=latest;
      select.value=(!fresh||editing!==null)&&data.attempts.some(a=>a.id===previous)?previous:latest;
      await loadPreview();
    }catch(error){if(epoch===listEpoch){if(editing===null)current=null;unread=true;updateAvailability();uiText(info,"textContent",()=>(diagnostic(error.message)))}}
  }
  select.onchange=()=>loadPreview();open.onclick=()=>loadPreview();
  showSelection.onclick=async()=>{
    if(held()||unresolved())return;
    const captured={sceneId:state.scene.id,attemptId:current.attempt_id,fingerprint:current.proposal_fingerprint,key:selectionKey(),epoch:++selectionEpoch};
    selectionLoading=true;updateAvailability();
    try{
      const result=await api(url(captured.sceneId,captured.attemptId,'/selection-preview'),json('POST',{expected_revision:current.expected_revision,proposal_fingerprint:captured.fingerprint,selected_indices:indices(),...splitBody(),...variantBody(),...extra()}));
      if(captured.epoch!==selectionEpoch||state.scene?.id!==captured.sceneId||current?.attempt_id!==captured.attemptId||selectionKey()!==captured.key)return;
      assembled={fingerprint:captured.fingerprint,key:captured.key,text:result.text,warnings:result.warnings||[]};uiText(selectedText,"textContent",()=>(result.text));uiText(warnings,"textContent",()=>warningText(assembled.warnings));
    }catch(error){notice(error.message,'error')}
    finally{selectionLoading=false;updateAvailability()}
  };
  classify.onclick=async()=>{
    if(reason().trim()||!current?.can_classify)return;
    busy=true;updateAvailability();
    try{
      const run=await api(`/api/scenes/${state.scene.id}/copyedits/${current.attempt_id}/classify`,json('POST',{request_id:crypto.randomUUID(),proposal_fingerprint:current.proposal_fingerprint}));
      onQueued(run);
      notice(msg("m_88f76dd58257"));
      await reload();
    }catch(error){notice(error.message,'error')}
    finally{busy=false;updateAvailability()}
  };
  // Resolves to the version this decision left as the head, or null when it was not accepted.
  apply.onclick=async()=>{
    if(held()||!ready()||applied())return null;
    let accepted=null;
    const captured={sceneId:state.scene.id,epoch:state.bufferEpoch};
    const body={expected_revision:current.expected_revision,proposal_fingerprint:current.proposal_fingerprint,selected_indices:indices(),...splitBody(),...variantBody(),...extra()};
    const attemptId=current.attempt_id;busy=true;updateAvailability();
    try{
      const result=await api(url(captured.sceneId,attemptId,rewrite?'/apply':''),json('POST',body));
      current=null;waiting=false;await onApplied(result,captured);if(result.run)onQueued(result.run);await reload();
      // EDIT-SENTENCE-GROUPS-S06: the edits are accepted, the author's sentences were not saved: hand them back.
      if(result.author_variant_error)notice(t('author_variant.failed',{p0:diagnostic(result.author_variant_error),p1:Object.values(result.author_variants||{}).join(' ')}),'error');
      else notice(result.run?.request.mode==='edit_loop'?t("m_24c5f6514ee7"):rewrite&&!result.version?t('rewrite.decision_saved'):t("m_99a2b5aeacca"));
      accepted=result.version?.id||result.scene?.heads?.draft||null;
    }catch(error){notice(error.message,'error');uiText(info,"textContent",()=>(diagnostic(error.message)))}
    finally{busy=false;updateAvailability()}
    return accepted;
  };
  adapter.panel?.(panel);
  updateAvailability();
  return {reload,updateAvailability,accept:async()=>{
    if(apply.hidden||apply.disabled)throw new Error(apply.title||reason()||t("m_7c6afe03778e"));
    return apply.onclick();
  }};
}

