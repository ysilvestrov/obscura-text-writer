// CONSISTENCY-FIX: what a fixed brief changed against the current one. Pure: the brief tab (brief-proposal.js) draws it.
// `kind` — changed, added, removed or moved; an unreadable brief gives no rows.
import {parseBrief} from './brief-form.js';

// The common items in order (longest common subsequence): pairs of indexes.
function common(before,after){
  const size=Array.from({length:before.length+1},()=>new Array(after.length+1).fill(0));
  for(let i=before.length-1;i>=0;i--)for(let j=after.length-1;j>=0;j--)
    size[i][j]=before[i]===after[j]?size[i+1][j+1]+1:Math.max(size[i+1][j],size[i][j+1]);
  const pairs=[];
  for(let i=0,j=0;i<before.length&&j<after.length;){
    if(before[i]===after[j])pairs.push([i++,j++]);
    else if(size[i+1][j]>=size[i][j+1])i++;
    else j++;
  }
  return pairs;
}

function listChanges(field,before,after){
  const gaps=[];
  let i=0,j=0;
  for(const [nextI,nextJ] of [...common(before,after),[before.length,after.length]]){
    gaps.push([before.slice(i,nextI),after.slice(j,nextJ)]);
    i=nextI+1;j=nextJ+1;
  }
  // The same words taken out of one place and put into another are one move.
  const rows=[],arrived=gaps.flatMap(([,added])=>added),moved=[];
  for(const [removed] of gaps)for(const text of removed){
    const at=arrived.indexOf(text);
    if(at>=0){arrived.splice(at,1);moved.push(text)}
  }
  const without=(list,taken)=>list.filter(text=>{const at=taken.indexOf(text);if(at<0)return true;taken.splice(at,1);return false});
  const left=[...moved],came=[...moved];
  for(const [removed,added] of gaps){
    const out=without(removed,left),into=without(added,came);
    for(let n=0;n<Math.max(out.length,into.length);n++)
      rows.push({field,kind:n>=out.length?'added':n>=into.length?'removed':'changed',before:out[n]??null,after:into[n]??null});
  }
  return [...rows,...moved.map(text=>({field,kind:'moved',before:text,after:text}))];
}

const known=brief=>brief.model.introduced||[];

export function briefChanges(before,after){
  const [old,now]=[parseBrief(before),parseBrief(after)];
  if(!old.ok||!now.ok)return [];
  return [
    ...(old.model.objective===now.model.objective?[]:[{field:'objective',kind:'changed',before:old.model.objective,after:now.model.objective}]),
    ...listChanges('beats',old.model.beats,now.model.beats),
    ...listChanges('constraints',old.model.constraints,now.model.constraints),
    // Who becomes known in the scene, by card id; the order means nothing.
    ...known(old).filter(id=>!known(now).includes(id)).map(id=>({field:'introduced',kind:'removed',before:id,after:null})),
    ...known(now).filter(id=>!known(old).includes(id)).map(id=>({field:'introduced',kind:'added',before:null,after:id})),
  ];
}
