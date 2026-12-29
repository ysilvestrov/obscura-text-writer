// REWRITE-SITE: the same count as storygen/authoring/ghost.py::overlap_4gram; both are checked against
// tests/fixtures/ghost_overlap.json. The share of the author's four-word runs that the source has too.
const tokens=text=>text.toLowerCase().replace(/[’ʼ]/g,"'").match(/[\p{L}\p{N}_'-]+/gu)||[];
const runs=words=>words.slice(3).map((_,i)=>words.slice(i,i+4).join(' '));

export function overlap4gram(author,draft){
  const mine=runs(tokens(author)),known=new Set(runs(tokens(draft)));
  if(!mine.length)return null;
  return Math.round(mine.filter(run=>known.has(run)).length/mine.length*10000)/10000;
}
