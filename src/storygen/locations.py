"""Story locations from the «Локація:» line of a scene plan (MEMORY-LOCATIONS); pure, no IO.

A line lists one or more locations; `/` nests them. Identity is the normalized full path, so «Маєток Джорджа» and
«Маєток Джорджа біля озера» are two locations until the author merges them."""
import functools
import hashlib
import re
import unicodedata
from typing import Mapping, NamedTuple

# Separators between locations: punctuation and whole sequence words. «і» lives inside names.
_SEPARATORS=re.compile(r'[,;→]|(?<![\w’ʼ\'])(?:потім|далі|згодом|then|later)(?![\w’ʼ\'])',re.IGNORECASE)
# «та» and «and» separate too, but not inside quotes or brackets: «Ніч та день», "Bed and Breakfast", (кухня та комора).
_CONJUNCTION=re.compile(r'(?<![\w’ʼ\'])(?:та|and)(?![\w’ʼ\'])',re.IGNORECASE)
_PAIRS={'«':'»','“':'”','„':'“','(':')','[':']'}
_QUOTES='"«»“”„\'‘’'
_FINAL='.!?…:'
DESCRIPTION_LIMIT=2000


class Place(NamedTuple):
    """What the location graph needs of a card: its parent (by id) and the card it was merged into."""
    id: str
    parent_id: str | None
    merged_into: str | None


def _clean(part: str) -> str:
    return ' '.join(unicodedata.normalize('NFC',part).split()).strip(_QUOTES+' ').rstrip(_FINAL).strip(_QUOTES+' ')


def normalize(parts) -> str:
    """The identity key of a path: lower case, single spaces, no edge quotes or final punctuation."""
    return ' / '.join(_clean(p).lower() for p in parts)


def _outside(text: str) -> list[bool]:
    """For every character: whether it stands outside quotes and brackets. An unclosed one runs to the end."""
    flags=[];closers=[];straight=False
    for char in text:
        if straight:straight=char!='"';flags.append(False);continue
        if closers and char==closers[-1]:closers.pop();flags.append(False);continue
        if char in _PAIRS:closers.append(_PAIRS[char]);flags.append(False);continue
        if char=='"' and not closers:straight=True;flags.append(False);continue
        flags.append(not closers)
    return flags


_APOS="’ʼ'"
_TOKEN=re.compile(r"[\w’ʼ']+|[^\w\s’ʼ']")
_AFTER_SPACE=',;:.!?…'


def _tokens(phrase: str) -> list[str]:
    return _TOKEN.findall(unicodedata.normalize('NFC',phrase))


def glue_key(phrase: str) -> str:
    """The identity of a glued phrase: NFC, lower case, one apostrophe, single spaces between words and after
    punctuation, none before punctuation or after an opening mark."""
    out=''
    tokens=[t.lower().translate({ord(c):"'" for c in _APOS}) for t in _tokens(phrase)]
    for prev,token in zip(['']+tokens,tokens):
        word=token[0].isalnum() or token[0]=="'" or token[0]=='_'
        if prev and word and (prev[-1].isalnum() or prev[-1] in "'_" or prev in _AFTER_SPACE):out+=' '
        out+=token
    return out


@functools.lru_cache(maxsize=8192)
def _glue_pattern(phrase: str):
    """The compiled pattern of a glued phrase: any case, any of ’ ʼ ', spaces between words (at least one) and around
    punctuation (any), whole words at both ends; None for a phrase without tokens."""
    parts=[];prev_word=False
    for token in _tokens(phrase):
        word=bool(re.match(r"[\w’ʼ']",token))
        if parts:parts.append(r'\s+' if word and prev_word else r'\s*')
        parts.append(''.join(f'[{_APOS}]' if c in _APOS else re.escape(c) for c in token));prev_word=word
    return re.compile(r"(?<![\w’ʼ'])"+''.join(parts)+r"(?![\w’ʼ'])",re.IGNORECASE) if parts else None


@functools.lru_cache(maxsize=None)
def _glue_char(char: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD',char.upper().casefold()) if not unicodedata.combining(c))


def _glue_fold(text: str) -> str:
    """The text folded character by character so that two characters re.IGNORECASE takes as equal fold alike («ı» and
    «I», «İ» and «i»): a word of a phrase the pattern matches is a substring of the folded line."""
    return ''.join(map(_glue_char,text))


@functools.lru_cache(maxsize=8192)
def _glue_words(phrase: str) -> frozenset[str]:
    """The apostrophe-free words of a glued phrase, folded by _glue_fold."""
    return frozenset(_glue_fold(w) for t in _tokens(phrase) if re.match(r"[\w’ʼ']",t) for w in re.split(r"[’ʼ']",t) if w)


@functools.lru_cache(maxsize=64)
def _glue_index(glued: tuple[str,...]):
    """The word index of a rule set (MEMORY-LOCATIONS): one regex of every word of every rule, longest first, finds in
    a folded line the longest word starting at each position; the words that are its prefixes start there too, so the
    words of the line are found exactly, with no loop over the rules. A rule is filed under its rarest word; a rule
    without words (punctuation only) is always tried."""
    rules=[phrase for phrase in dict.fromkeys(glued) if _tokens(phrase)]
    count={}
    for phrase in rules:
        for word in _glue_words(phrase):count[word]=count.get(word,0)+1
    every=sorted(count,key=lambda w:(-len(w),w))
    finder=re.compile('(?=('+'|'.join(map(re.escape,every))+'))') if every else None
    prefixes={w:frozenset(w[:n] for n in range(1,len(w)+1) if w[:n] in count) for w in every}
    by_word={};always=[]
    for phrase in rules:
        words=_glue_words(phrase)
        if words:by_word.setdefault(min(words,key=lambda w:(count[w],-len(w),w)),[]).append(phrase)
        else:always.append(phrase)
    return rules,finder,prefixes,by_word,always


def glue_rules_in(line: str, glued) -> list[str]:
    """The glued phrases whose every word is in the line, in rule order: the only ones whose pattern is tried."""
    rules,finder,prefixes,by_word,always=_glue_index(tuple(glued))
    present=set()
    if finder is not None:
        for found in finder.finditer(_glue_fold(line)):present|=prefixes[found.group(1)]
    tried={*always,*(phrase for word in present for phrase in by_word.get(word,()) if _glue_words(phrase)<=present)}
    return [phrase for phrase in rules if phrase in tried]


def _glued_spans(line: str, glued) -> list[tuple[int,int]]:
    """Every occurrence of every glued phrase, overlapping ones too (a search restarts one character after a match).
    Only the rules of glue_rules_in compile and run their pattern."""
    spans=[]
    for phrase in glue_rules_in(line,glued):
        pattern=_glue_pattern(phrase);found=pattern.search(line)
        while found:
            spans.append(found.span());found=pattern.search(line,found.start()+1)
    return spans


def _cuts(line: str, glued=()) -> list[tuple[int,int]]:
    """Separator spans of a value outside glued phrases; «та»/«and» also outside quotes and brackets."""
    outside=_outside(line)
    spans=_glued_spans(line,glued)
    inside=lambda pos:any(a<pos<b for a,b in spans)
    cuts=sorted([m.span() for m in _SEPARATORS.finditer(line) if not inside(m.start())]+
                [m.span() for m in _CONJUNCTION.finditer(line) if outside[m.start()] and not inside(m.start())])
    kept=[];start=0
    for begin,end in cuts:
        if begin<start:continue  # overlapping matches cannot happen today; skip defensively
        kept.append((begin,end));start=end
    return kept


def _pieces(line: str, cuts) -> list[tuple[int,int]]:
    bounds=[];start=0
    for begin,end in cuts:
        bounds.append((start,begin));start=end
    return [*bounds,(start,len(line))]


def _chunks(line: str, glued=()) -> list[str]:
    """The value cut at every separator and at «та»/«and» outside quotes and brackets, judged on the whole value; a
    glued phrase is never cut."""
    return [line[a:b] for a,b in _pieces(line,_cuts(line,glued))]


def _path(chunk: str) -> tuple[str,...]:
    return tuple(p for p in (_clean(x) for x in chunk.split('/')) if p)


def glue_cuts(line: str, glued=()) -> list[tuple[str,tuple[str,...],tuple[str,...]]]:
    """(phrase, left path, right path) for every cut between two pieces whose facing parts are not empty: the phrase is
    the raw text from the start of the left piece's last part to the end of the right piece's first part."""
    line=unicodedata.normalize('NFC',line or '')
    pieces=_pieces(line,_cuts(line,glued));found=[]
    for (la,lb),(ra,rb) in zip(pieces,pieces[1:]):
        left=line[la:lb];right=line[ra:rb]
        tail=left.rsplit('/',1)[-1];head=right.split('/',1)[0]
        if not tail.strip() or not head.strip() or not _path(left) or not _path(right):continue
        start=lb-len(tail)+(len(tail)-len(tail.lstrip()));end=ra+len(head.rstrip())
        found.append((' '.join(line[start:end].split()),_path(left),_path(right)))
    return found


def parse_locations(line: str, glued=()) -> list[tuple[str,...]]:
    """Paths of a «Локація:» value in order; glued phrases of the story stay whole, empty parts are dropped and repeats
    (by key) kept once."""
    found=[];keys=set()
    for chunk in _chunks(unicodedata.normalize('NFC',line or ''),glued):
        parts=_path(chunk)
        if not parts:continue
        key=normalize(parts)
        if key in keys:continue
        keys.add(key);found.append(parts)
    return found


def prefixes(parts) -> list[tuple[str,...]]:
    return [tuple(parts[:n]) for n in range(1,len(parts)+1)]


def location_id(story_id: str, key: str) -> str:
    return 'loc_'+hashlib.sha256(f'{story_id}\n{key}'.encode()).hexdigest()[:16]


def _distance(a: str, b: str) -> int:
    row=list(range(len(b)+1))
    for i,ca in enumerate(a,1):
        prev,row[0]=row[0],i
        for j,cb in enumerate(b,1):
            prev,row[j]=row[j],min(row[j]+1,row[j-1]+1,prev+(ca!=cb))
    return row[-1]


def similar(a_path: str, b_path: str) -> bool:
    """A merge hint: the same last part, all words of one name in the other, or an edit distance within 20 %."""
    a=normalize(a_path.split('/'));b=normalize(b_path.split('/'))
    if a==b:return False
    if a.rsplit(' / ',1)[-1]==b.rsplit(' / ',1)[-1]:return True
    wa=set(re.findall(r'\w+',a));wb=set(re.findall(r'\w+',b))
    if wa and wb and (wa<=wb or wb<=wa):return True
    return _distance(a,b)<=0.2*max(len(a),len(b))


def canonical(merged: Mapping[str,str|None], id: str) -> str:
    """The card an id stands for after merges; a cycle (never written, but read defensively) stops where it repeats."""
    seen=set()
    while merged.get(id) and id not in seen:
        seen.add(id);id=merged[id]
    return id


def alike(a: str, b: str) -> bool:
    """Two last parts of paths (normalized) that may name one place: equal, or `similar` with the same numbers («Room 1»
    and «Room 2» are two rooms)."""
    return a==b or (re.findall(r'\d+',a)==re.findall(r'\d+',b) and similar(a,b))


def duplicate_pairs(cards) -> list[tuple[str,str]]:
    """Pairs of unmerged cards (id -> card with `id`, `key`, `parent_id`, `merged_into`) that may be one place, each as
    (first created, second). Only the last parts are compared, so the places of one house are not alike because of the
    house: under one parent (after merges) the parts are `alike`; under two, the parents are a pair too; a root card
    and a nested one have equal parts and no other nested card has them. A place and one inside it are never a pair."""
    merged={c.id:c.merged_into for c in cards.values()}
    live=[c for c in cards.values() if not c.merged_into]
    last={c.id:c.key.rsplit(' / ',1)[-1] for c in cards.values()}
    parent={c.id:canonical(merged,c.parent_id) if c.parent_id else None for c in cards.values()}
    nested={}
    for card in live:
        if parent[card.id]:nested[last[card.id]]=nested.get(last[card.id],0)+1

    def above(id):
        seen=[];id=parent[id]
        while id in cards and id not in seen:
            seen.append(id);id=parent[id]
        return seen
    lineage={id:above(id) for id in cards}

    @functools.cache
    def same(a,b):
        if a in lineage[b] or b in lineage[a] or not alike(last[a],last[b]):return False
        pa,pb=parent[a],parent[b]
        if pa==pb:return True
        if pa and pb:return pa in cards and pb in cards and same(pa,pb)
        return last[a]==last[b] and nested.get(last[a])==1
    return [(a.id,b.id) for i,a in enumerate(live) for b in live[i+1:] if same(a.id,b.id)]


def nested_pairs(cards, a: str, b: str, dismissed=frozenset()) -> list[tuple[str,str]]:
    """The places inside `a` and `b` (unmerged cards, parents after merges) that are one place when the two are: equal last
    parts, exactly one such child on each side, the pair not `dismissed` (sorted id pairs), and so on inside them. Each
    pair keeps the direction (inside a, inside b); a card is in one pair at most."""
    merged={c.id:c.merged_into for c in cards.values()}
    inside={}
    for card in cards.values():
        if not card.merged_into and card.parent_id:
            inside.setdefault(canonical(merged,card.parent_id),{}).setdefault(card.key.rsplit(' / ',1)[-1],[]).append(card.id)
    found=[];used={a,b};queue=[(a,b)]
    while queue:
        left,right=queue.pop(0)
        for name,ours in inside.get(left,{}).items():
            theirs=inside.get(right,{}).get(name,[])
            if len(ours)!=1 or len(theirs)!=1:continue
            pair=(ours[0],theirs[0])
            if used & set(pair) or pair[0]==pair[1] or tuple(sorted(pair)) in dismissed:continue
            used|=set(pair);found.append(pair);queue.append(pair)
    return found


def neighbourhood(places: Mapping[str,Place], scene_ids) -> list[str]:
    """Every id whose card is a scene location, one of their ancestors or descendants (after merges), sorted."""
    merged={p.id:p.merged_into for p in places.values()}
    canon=lambda id:canonical(merged,id)
    def parent(id):
        place=places.get(id)
        return canon(place.parent_id) if place and place.parent_id else None
    def chain(id):
        out=[];id=canon(id)
        while id and id not in out:
            out.append(id);id=parent(id)
        return out
    core={canon(id) for id in scene_ids}
    if not core:return []
    near=set()
    for id in core:near.update(chain(id))
    for id in places:
        if core & set(chain(id)):near.add(canon(id))
    return sorted(id for id in set(places)|set(scene_ids) if canon(id) in near)
