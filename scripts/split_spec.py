"""Split the monolithic SPEC.MD into an index plus docs/spec-sections/ (SPEC-SECTIONS).

    python scripts/split_spec.py --check     # print the plan, write nothing; exit 1 if any self-check fails
    python scripts/split_spec.py             # write the index, the section files and the rewritten links

One requirement per file `docs/spec-sections/<ID>.md`; prose without requirements (A1–A9, group intros,
limitations) goes to the lowercase files named in PROSE_NAMES. The cut is byte-exact: the pieces joined in
text order are the input. Only link targets `](…)` are rewritten afterwards, and the script checks that too.
It never deletes a file.

Moving a branch that still edits the monolith (spec 2026-12-08-spec-sections-design.md, §5). <S> is the
main commit that first added docs/spec-sections/, <M> its parent (the last monolithic main):

1. git merge <M>                      — resolve SPEC.MD conflicts as usual.
2. git merge --no-commit <S>          — only SPEC.MD conflicts; the section files come from <S>.
   git show :2:SPEC.MD > <tmp>       (Git Bash; `>` of Windows PowerShell 5.1 writes UTF-16, which the script refuses)
   python scripts/split_spec.py --from <tmp> --into-existing
   git rm the files the script reports as having no requirement in the source, git add -A, commit.
3. git merge main                     — conflicts only where both sides edited the same section.
"""
import argparse
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.check_docs import ID, SECTIONS_DIR, fence_states, line_anchors  # noqa: E402

SPEC='SPEC.MD'
KEEP_GROUPS=('## Purpose',)
TOC_GROUP='## Зміст'
RULES_PLACEHOLDER='<!-- split_spec: правила розкладки -->'
HISTORICAL=('docs/superpowers/','docs/specs/','docs/research/','docs/diagnostics/','tests/',SECTIONS_DIR+'/')
ANCHOR_LINE=re.compile(r'''\s*<a\s+(?:id|name)=["'][^"']+["']>\s*</a>\s*''')
LINK=re.compile(r'\]\((<[^>]+>|[^\s)]*)\)')
# Heading of a prose block (### A<n>.) or of a group whose text is not only requirements → file name.
PROSE_NAMES={
    '### A1. Межі компонентів і виконання':'architecture-a1.md',
    '### A2. Домен, версії та сховище':'architecture-a2.md',
    '### A3. Авторські операції та кошик':'architecture-a3.md',
    '### A4. Конфігурація моделей і шлюз генерації':'architecture-a4.md',
    '### A5. Черга, контекст та публікація результатів':'architecture-a5.md',
    '### A6. Пам’ять та редактура':'architecture-a6.md',
    '### A7. Автоматичний оцінювач':'architecture-a7.md',
    '### A8. HTTP, UI, експорт та експлуатаційні межі':'architecture-a8.md',
    '### A9. Цілісність і холодне резервування':'architecture-a9.md',
    '## Матриця перевірок R-05':'r05-matrix.md',
    '## Known limitations and deviations':'known-limitations.md',
    '## Source map':'source-map.md',
    '## References':'references.md',
    '## Технічне доповнення: редактура diff та допоміжна класифікація':'edit-diff-intro.md',
    '## Супровід критичних модулів (R-13, 22.10.2026)':'critical-modules-intro.md',
    '## Вилучено R-28 (R-44, PR 1)':'r28-removed-intro.md',
    '## Валідація книги (R-44)':'book-validation-intro.md',
}


class SplitError(Exception):
    pass


class Block(NamedTuple):
    kind:str     # head | group | req | prose
    heading:str  # the boundary line without its newline ('' for head)
    text:str
    start:int    # index of the block's first line in the source


def cut(text):
    """Cut at `## `, `### Requirement:` and `### A<n>. ` outside fences; an anchor line right above goes along."""
    lines=text.splitlines(keepends=True);plain=fence_states([line.rstrip('\r\n') for line in lines])
    starts=[(0,'head','')]
    for i,line in enumerate(lines):
        bare=line.rstrip('\r\n')
        if not plain[i]:continue
        if bare.startswith('## '):kind='group'
        elif bare.startswith('### Requirement:'):kind='req'
        elif re.match(r'### A\d+\. ',bare):kind='prose'
        else:continue
        first=i-1 if i>0 and plain[i-1] and ANCHOR_LINE.fullmatch(lines[i-1].rstrip('\r\n')) else i
        starts.append((first,kind,bare))
    blocks=[]
    for n,(first,kind,heading) in enumerate(starts):
        end=starts[n+1][0] if n+1<len(starts) else len(lines)
        blocks.append(Block(kind,heading,''.join(lines[first:end]),first))
    if ''.join(block.text for block in blocks)!=text:raise SplitError('розрізання втратило текст')
    return blocks


def requirement_id(heading):
    id=heading.removeprefix('### Requirement: ').split(' — ',1)[0]
    if not re.fullmatch(ID,id):raise SplitError(f'вимога без сталого ID: {heading}')
    return id


def entry(heading):
    return re.sub(r'^#+ (Requirement: )?','',heading)


def plan(blocks,names):
    """[(path, [(text, source_line or None)], toc title or None, group heading)] in text order; the index first."""
    index=[];files=[];group=None;toc_seen=False
    def own(block,skip=0):
        lines=block.text.splitlines(keepends=True)
        return [(line,block.start+i) for i,line in enumerate(lines) if i>=skip]
    for block in blocks:
        if block.kind=='head':index.extend(own(block));continue
        if block.kind=='group':
            group=block.heading
            if group in KEEP_GROUPS:index.extend(own(block));continue
            if group==TOC_GROUP:toc_seen=True;continue
            index.append(('GROUP',block))
            body=own(block,1)
            if ''.join(text for text,_ in body).strip():
                if group not in names:raise SplitError(f'немає імені для: {group}')
                files.append((f'{SECTIONS_DIR}/{names[group]}',body,entry(group),group))
            continue
        if group in (None,TOC_GROUP)+KEEP_GROUPS:raise SplitError(f'розділ поза групою: {block.heading}')
        if block.kind=='req':name=requirement_id(block.heading)+'.md'
        elif block.heading in names:name=names[block.heading]
        else:raise SplitError(f'немає імені для: {block.heading}')
        files.append((f'{SECTIONS_DIR}/{name}',own(block),entry(block.heading),group))
    if not toc_seen:raise SplitError(f'немає розділу {TOC_GROUP}')
    paths=[path for path,*_ in files]
    if len(set(paths))!=len(paths):raise SplitError('два розділи з одним іменем файла')
    lines=[]
    for item in index:
        if item[0]!='GROUP':lines.append(item);continue
        block=item[1]
        if not lines or not any(text.startswith(TOC_GROUP) for text,_ in lines):
            lines+=[(TOC_GROUP+'\n',None),('\n',None),(RULES_PLACEHOLDER+'\n',None),('\n',None)]
        lines+=[(block.heading+'\n',block.start),('\n',None)]
        lines+=[(f'- [{title}]({path})\n',None) for path,_,title,group in files if group==block.heading]
        lines.append(('\n',None))
    return [(SPEC,lines,None,None)]+files


def layout(blocks,names=PROSE_NAMES):
    """Index text and {path: text} of the section files, before links are rewritten."""
    planned=plan(blocks,names)
    return ''.join(text for text,_ in planned[0][1]),{path:''.join(text for text,_ in lines) for path,lines,*_ in planned[1:]}


def anchor_map(source_lines,planned):
    """Old SPEC.MD anchor → (new file, new anchor); slugs numbered per file, as GitHub and check_docs do."""
    old={};seen={}
    for i,(line,plain) in enumerate(zip(source_lines,fence_states(source_lines))):
        if plain:old[i]=line_anchors(line,seen)
    amap={}
    for path,lines,*_ in planned:
        texts=[text.rstrip('\r\n') for text,_ in lines];seen={}
        for (text,source),plain in zip(zip(texts,[s for _,s in lines]),fence_states(texts)):
            if not plain:continue
            new=line_anchors(text,seen)
            if source is None:continue
            for before,after in zip(old.get(source,[]),new):amap.setdefault(before,(path,after))
    return amap


def relative(target_path,from_path):
    return posixpath.relpath(target_path,posixpath.dirname(from_path) or '.')


def rewrite_target(target,old_doc,new_doc,amap,rebase):
    """New text of one link target written in old_doc, now living at new_doc."""
    wrapped=target.startswith('<') and target.endswith('>');raw=target[1:-1] if wrapped else target
    parsed=urlsplit(raw)
    if parsed.scheme or parsed.netloc or not raw:return target
    path=posixpath.normpath(posixpath.join(posixpath.dirname(old_doc),unquote(parsed.path))) if parsed.path else old_doc
    if path==SPEC and parsed.fragment:
        fragment=unquote(parsed.fragment)
        if fragment not in amap:raise SplitError(f'неперенесене посилання: {target}')
        file,anchor=amap[fragment]
        new=('' if file==new_doc else relative(file,new_doc))+'#'+anchor
    elif rebase:
        new=relative(path,new_doc)+(f'#{parsed.fragment}' if parsed.fragment else '')
    else:return target
    return f'<{new}>' if wrapped else new


def rewrite_lines(lines,old_doc,new_doc,amap,rebase=True):
    texts=[text.rstrip('\r\n') for text in lines];result=[]
    for text,plain in zip(lines,fence_states(texts)):
        if plain and '](' in text:
            text=LINK.sub(lambda m:'](' + rewrite_target(m[1],old_doc,new_doc,amap,rebase) + ')',text)
        result.append(text)
    return result


def blank_targets(text):
    return LINK.sub(']()',text)


def tracked_markdown(root):
    out=subprocess.run(['git','ls-files','-z','--','*.md'],cwd=root,capture_output=True,check=True).stdout
    names=[name for name in out.decode('utf-8').split('\0') if name]
    return [name for name in names if name!=SPEC and not name.startswith(HISTORICAL)]


def split(root,source=None,into_existing=False,names=PROSE_NAMES):
    """All files to write as {path: bytes}; writes nothing. Raises SplitError when a self-check fails."""
    root=Path(root)
    if (root/SECTIONS_DIR).exists() and not into_existing:raise SplitError(f'{SECTIONS_DIR} уже існує; --into-existing')
    data=Path(source or root/SPEC).read_bytes()
    try:text=data.decode('utf-8')
    except UnicodeError as exc:raise SplitError(f'SPEC.MD не в UTF-8: {exc}') from exc
    source_lines=[line.rstrip('\r\n') for line in text.splitlines(keepends=True)]
    planned=plan(cut(text),names);amap=anchor_map(source_lines,planned);out={}
    for path,lines,*_ in planned:
        before=[line for line,_ in lines]
        after=rewrite_lines(before,SPEC,path,amap)
        if blank_targets(''.join(after))!=blank_targets(''.join(before)):raise SplitError(f'переписування змінило текст: {path}')
        out[path]=''.join(after).encode('utf-8')
    for name in tracked_markdown(root):
        if into_existing and name==SPEC:continue
        before=(root/name).read_text(encoding='utf-8').splitlines(keepends=True)
        after=rewrite_lines(before,name,name,amap,rebase=False)
        if after!=before:out[name]=''.join(after).encode('utf-8')
    return out


def report(root,out):
    sections={path:data for path,data in out.items() if path.startswith(SECTIONS_DIR+'/')}
    largest=max(sections,key=lambda path:len(sections[path]))
    print(f'{len(sections)} файлів розділів; найбільший {largest} ({len(sections[largest])} байт); '
          f'індекс {len(out[SPEC])} байт; інших документів зі зміненими посиланнями: {len(out)-len(sections)-1}')
    stale=sorted(p.relative_to(root).as_posix() for p in (root/SECTIONS_DIR).glob('*.md')
                 if p.relative_to(root).as_posix() not in out) if (root/SECTIONS_DIR).is_dir() else []
    for name in stale:print(f'файл без вимоги в джерелі (видаліть через git rm): {name}')


def main(argv=None,names=PROSE_NAMES):
    parser=argparse.ArgumentParser(description=__doc__.split('\n',1)[0])
    parser.add_argument('--root',default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--check',action='store_true',help='print the plan, write nothing')
    parser.add_argument('--from',dest='source',help='read the monolith from this file instead of SPEC.MD')
    parser.add_argument('--into-existing',action='store_true',help='overwrite files in an existing docs/spec-sections')
    args=parser.parse_args(argv);root=Path(args.root)
    try:out=split(root,args.source,args.into_existing,names)
    except (SplitError,OSError,subprocess.CalledProcessError) as exc:
        print(f'split_spec: {exc}',file=sys.stderr);return 1
    if not args.check:
        for path,data in out.items():
            target=root/path;target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(data)
    report(root,out)
    return 0


if __name__=='__main__':sys.exit(main())
