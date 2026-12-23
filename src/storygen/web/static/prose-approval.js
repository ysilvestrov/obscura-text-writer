// VALID-LINKS-S16/S17: building the scene memory or keeping the previous one also confirms an unchecked prose. The
// agreement covers only what the page has shown: the story view and the loaded scene must hold the same prose (the view
// may move on while the editor keeps an older text), and `asked` — the server's fresh preview of the run — must name
// that prose and fingerprint. The marker is the view's, so a card change the author has not seen is refused (409).
export const proseUnchecked=state=>state.view?.material_status?.[state.scene?.id]?.links?.prose?.status==='unchecked';
export function seenProse(state,asked=null){
  if(!proseUnchecked(state))return null;
  const link=state.view.material_status[state.scene.id].links.prose;
  const head=state.view.scenes?.find(scene=>scene.id===state.scene.id)?.heads.prose;
  if(!head||head!==state.scene.heads.prose)return null;
  if(asked&&(asked.prose_version_id!==head||asked.fingerprint!==link.fingerprint))return null;
  return {fingerprint:link.fingerprint,invalidation_marker:link.invalidation_marker};
}
