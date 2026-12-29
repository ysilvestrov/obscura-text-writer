// REWRITE-SITE: any pasted text as a Ghost Mode session. ghost-session.js splits a text by blank lines only; a post or
// a chat answer often has none, so a long paragraph is cut here first, by lines and then by sentences. Each cut remembers
// what stood there (a blank line, a line break or a space), and the result is put together with the same joins.
import {GHOST_MIN_BLOCK_CHARS,normalizeText} from './ghost-blocks.js';
import {createSession,saveSession,loadSession,dropSession,canSave} from './ghost-session.js';

const LONG_PARAGRAPH_CHARS=400;
const PAGE='page',TEXT='text';
// From the weakest to the strongest.
const JOINS=[' ','\n','\n\n'];
const SEPARATORS=new Set(['***','* * *','---','___']);
const isHeading=text=>/^#{1,6}(\s|$)/.test(text);
const size=text=>Array.from(text).length;

function sentences(line){
  if(size(line)<=LONG_PARAGRAPH_CHARS||typeof Intl.Segmenter!=='function')return [line];
  return Array.from(new Intl.Segmenter(undefined,{granularity:'sentence'}).segment(line),part=>part.segment.trim()).filter(Boolean);
}

// The parts of one long paragraph: [text, the join before it], each at least GHOST_MIN_BLOCK_CHARS where possible.
function cut(paragraph){
  const parts=[];let open=null;
  // At a border (a separator, a heading, the end) a short remainder joins the part before it, as ghostBlocks would do,
  // but with the join of its own.
  const close=()=>{
    const last=parts.at(-1),previous=parts.at(-2);
    if(open&&previous&&!previous.separator&&!isHeading(last.text)&&size(last.text)<GHOST_MIN_BLOCK_CHARS){previous.text+=last.join+last.text;parts.pop();}
    open=null;
  };
  for(const line of paragraph.split('\n').map(item=>item.trim()).filter(Boolean)){
    sentences(line).forEach((text,i)=>{
      const join=i?' ':'\n';
      if(SEPARATORS.has(text)){close();parts.push({text,join,separator:true});return;}
      if(isHeading(text))close();
      if(open&&size(open.text)<GHOST_MIN_BLOCK_CHARS)open.text+=join+text;
      else parts.push(open={text,join,separator:false});
    });
  }
  close();
  return parts;
}

export function prepare(source){
  const pieces=[],joins=[];
  for(const paragraph of normalizeText(source).split(/\n\s*\n/).map(item=>item.trim()).filter(Boolean)){
    const parts=size(paragraph)>LONG_PARAGRAPH_CHARS?cut(paragraph):[{text:paragraph}];
    parts.forEach((part,i)=>{pieces.push(part.text);joins.push(i?part.join:'\n\n');});
  }
  return {text:pieces.join('\n\n'),pieces,joins};
}

export function createRewrite(source){
  const {text,joins}=prepare(source),session=createSession({sceneId:PAGE,draftId:TEXT,format:'plain',text});
  // A block holds one piece or several short ones; no piece has a blank line inside.
  let piece=0;
  const blockJoins=session.blocks.map(block=>{const join=joins[piece];piece+=block.source.split('\n\n').length;return join;});
  return {...session,input:normalizeText(source),joins:blockJoins,done:false};
}

export function resultText(session){
  let out='',join=0;
  session.blocks.forEach((block,i)=>{
    join=Math.max(join,JOINS.indexOf(session.joins[i]));
    const text=block.state==='separator'?block.source:block.state==='writing'?block.text.trim():'';
    if(!text)return;
    out+=(out?JOINS[join]:'')+text;join=0;
  });
  return out;
}

export const saveRewrite=(storage,session)=>saveSession(storage,session);
export const dropRewrite=storage=>dropSession(storage,PAGE,TEXT);

export function loadRewrite(storage){
  const session=loadSession(storage,PAGE,TEXT);
  if(!session||typeof session.input!=='string'||typeof session.done!=='boolean')return null;
  if(!Array.isArray(session.joins)||session.joins.length!==session.blocks.length||!session.joins.every(join=>JOINS.includes(join)))return null;
  return session.done&&!canSave(session)?null:session;
}

// saveSession takes an absent storage for a success, so the page asks the storage itself.
export function storageWorks(storage){
  try{
    storage.setItem('rewrite:probe','1');
    const works=storage.getItem('rewrite:probe')==='1';
    storage.removeItem('rewrite:probe');return works;
  }catch{return false;}
}
