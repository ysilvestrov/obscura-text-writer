// WORKSPACE-TRANSITION-S06 (#803): may the draft take the caret once its comments are read? The claim lives from the
// opening, or from a reload under the caret, to the end of that one load. The author's move elsewhere drops it for good.
// The factory takes its dependencies so Node tests can drive it; the page instance reads the document lazily.
export function createDraftCaret({active,body,material,inText}){
  let claim=null;
  const allowed=(node,opener)=>node===material()||(!!opener&&node===opener)||inText(node);
  const nowhere=node=>!node||node===body();
  return {
    // The author opened a draft; `opener` is the control they used, null for the page itself. Focus that already
    // stands elsewhere means the author is busy there (a slow page), so there is no claim.
    open(opener=null){claim=nowhere(active())||allowed(active(),opener)?{opener,taken:false}:null},
    forbid(){claim=null},
    // The caret stands in the text that is about to be replaced or locked.
    hold(){claim??={opener:null,taken:false}},
    // The reading of comments took the claim over; settle() drops one that no reading took.
    take(){if(claim)claim.taken=true},
    settle(){if(!claim?.taken)claim=null},
    // The draft left the editor while its comments were read: a claim of the next opening is not taken yet and stays.
    release(){if(claim?.taken)claim=null},
    moved(target){if(claim&&!allowed(target,claim.opener))claim=null},
    place(focus){
      const held=claim,node=active();claim=null;
      if(held&&(nowhere(node)||allowed(node,held.opener)))focus();
    },
  };
}

const doc=globalThis.document;
export const draftCaret=createDraftCaret({active:()=>doc?.activeElement,body:()=>doc?.body,material:()=>doc?.querySelector?.('#workspace-material'),
  inText:node=>!!node?.closest?.('.rich-text-host')||node?.id==='editor'});
doc?.addEventListener?.('focusin',event=>draftCaret.moved(event.target));
