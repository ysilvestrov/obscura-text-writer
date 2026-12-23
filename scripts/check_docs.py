"""Read-only structural traceability check; does not execute or grade tests."""
import ast
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT=Path(__file__).resolve().parents[1]
ID=r'[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+'
HEADER=re.compile(r'^#{3,4} (Requirement|Scenario): (.+)$')
SECTIONS_DIR='docs/spec-sections'
MATRIX='docs/verification/traceability.json'
MATRIX_DIR='docs/verification/traceability'
DEFAULT_DOCS=['SPEC.MD','README.md','CONTRIBUTING.md','docs/STATUS.md',
              'docs/verification/README.md','docs/verification/manual.md','docs/adr/README.md']


def fence_states(lines):
    """For each line: True when it is Markdown text, False inside a fenced code example or on its fence."""
    fence=None;states=[]
    for line in lines:
        marker=re.match(r'^\s*(`{3,}|~{3,})',line)
        if marker:
            token=marker[1]
            if fence is None:fence=token
            elif token[0]==fence[0] and len(token)>=len(fence):fence=None
            states.append(False);continue
        states.append(fence is None)
    return states


def markdown_lines(text):
    """Exclude fenced code examples from normative headers and link checks."""
    lines=text.splitlines()
    for line,plain in zip(lines,fence_states(lines)):
        if plain:yield line


def spec_index(text):
    return spec_index_files([('SPEC.MD',text)])


def spec_index_files(files):
    """Requirements and scenarios of the spec files; a scenario belongs to a requirement of its own file."""
    requirements={};scenarios={};errors=[];all_ids=set()
    for name,text in files:
        label='SPEC' if name=='SPEC.MD' else name;current=None
        for line in markdown_lines(text):
            match=HEADER.match(line)
            if not match:continue
            kind,title=match.groups()
            id=title.split(' — ',1)[0]
            if not re.fullmatch(ID,id):
                errors.append(f'{label}: {kind} без сталого ID: {title}')
                current=None if kind=='Requirement' else current
                continue
            if id in all_ids:errors.append(f'{label}: повторний ID {id}')
            all_ids.add(id)
            if kind=='Requirement':requirements[id]=[];current=id
            elif current is None:errors.append(f'{label}: сценарій {id} без Requirement')
            else:scenarios[id]=current;requirements[current].append(id)
    for id,items in requirements.items():
        if not items:errors.append(f'SPEC: вимога {id} без Scenario')
    if not requirements:errors.append('SPEC: немає Requirements')
    return requirements,scenarios,errors


def spec_files(root):
    """SPEC.MD alone (monolith) or the index followed by every docs/spec-sections/*.md (sections layout)."""
    root=Path(root);folder=root/SECTIONS_DIR
    if not folder.is_dir():return ['SPEC.MD']
    return ['SPEC.MD']+[p.relative_to(root).as_posix() for p in sorted(folder.glob('*.md'))]


def file_headers(text):
    return [match.groups() for match in map(HEADER.match,markdown_lines(text)) if match]


def layout_errors(root):
    """Sections layout: a file named by an ID holds exactly that requirement, prose holds none, the index lists every file."""
    root=Path(root)
    if not (root/SECTIONS_DIR).is_dir():return []
    errors=[];index=(root/'SPEC.MD').read_text(encoding='utf-8-sig')
    if file_headers(index):errors.append('SPEC.MD: індекс не містить вимог')
    linked=set()
    for line in markdown_lines(index):
        for target in re.findall(r'\]\((<[^>]+>|[^\s)]+)\)',line):
            parsed=urlsplit(target.strip('<>'))
            if parsed.scheme or parsed.netloc or not parsed.path:continue
            try:linked.add(inside(root,unquote(parsed.path)))
            except ValueError:continue
    for name in spec_files(root)[1:]:
        path=root/name;stem=path.stem
        ids=[title.split(' — ',1)[0] for kind,title in file_headers(path.read_text(encoding='utf-8-sig')) if kind=='Requirement']
        if re.fullmatch(ID,stem):
            if len(ids)>1:errors.append(f'{name}: файл має містити рівно одну вимогу')
            elif ids!=[stem]:errors.append(f'{name}: файл має містити вимогу {stem}')
        elif ids:errors.append(f'{name}: прозовий розділ не містить вимог')
        if path.resolve() not in linked:errors.append(f'розділ поза змістом: {name}')
    return errors


def inside(root,path):
    resolved=(root/path).resolve()
    if not resolved.is_relative_to(root.resolve()):raise ValueError('шлях поза репозиторієм')
    return resolved


def explicit_anchors(line):
    return re.findall(r'''<a\s+(?:id|name)=["']([^"']+)["']''',line)


def heading_slug(line):
    """GitHub-style slug of a Markdown heading line before duplicate numbering, or None."""
    match=re.match(r'^#{1,6}\s+(.+?)\s*#*$',line)
    if not match:return None
    title=re.sub(r'<[^>]*>','',match[1]).lower()
    return re.sub(r'[^\w\-\s]','',title).replace(' ','-')


def line_anchors(line,seen):
    """Anchors a Markdown line defines, numbering repeated heading slugs through `seen`."""
    result=explicit_anchors(line);slug=heading_slug(line)
    if slug is not None:
        count=seen.get(slug,0);seen[slug]=count+1
        result.append(slug+(f'-{count}' if count else ''))
    return result


def text_anchors(text):
    seen={};result=[]
    for line in markdown_lines(text):result.extend(line_anchors(line,seen))
    return result


def anchors(path):
    return set(text_anchors(path.read_text(encoding='utf-8-sig')))


def check_link(root,document,target):
    if target.startswith('<') and target.endswith('>'):target=target[1:-1]
    parsed=urlsplit(target)
    if parsed.scheme or parsed.netloc:return
    path=inside(root,str(Path(document).parent/unquote(parsed.path))) if parsed.path else inside(root,document)
    if not path.is_file():raise ValueError(f'файл не існує: {target}')
    if parsed.fragment and path.suffix.lower() in {'.md','.markdown'} and unquote(parsed.fragment) not in anchors(path):
        raise ValueError(f'anchor не існує: {target}')


def req_marker(node):
    return isinstance(node,ast.Call) and ast.unparse(node.func)=='pytest.mark.req'


def test_index(root,requirements):
    tests=set();markers={};errors=[]
    for path in sorted((root/'tests').rglob('test_*.py')):
        relative=path.relative_to(root).as_posix()
        try:tree=ast.parse(path.read_text(encoding='utf-8-sig'),filename=relative)
        except (SyntaxError,UnicodeError) as exc:
            errors.append(f'{relative}: не вдалося прочитати AST: {type(exc).__name__}');continue
        allowed=set()
        def visit(body,prefix=''):
            disabled=set()
            for node in body:
                if isinstance(node,(ast.Assign,ast.AnnAssign)) and isinstance(node.value,ast.Constant) and node.value.value is False:
                    for target in node.targets if isinstance(node,ast.Assign) else [node.target]:disabled.add(ast.unparse(target))
            if '__test__' in disabled:return
            for node in body:
                if isinstance(node,ast.ClassDef):
                    if node.name.startswith('Test') and node.name+'.__test__' not in disabled:visit(node.body,prefix+node.name+'::')
                elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name.startswith('test_'):
                    if node.name+'.__test__' in disabled or any(ast.unparse(d.func if isinstance(d,ast.Call) else d)=='pytest.fixture' for d in node.decorator_list):continue
                    name=relative+'::'+prefix+node.name;tests.add(name)
                    for decorator in node.decorator_list:
                        if not req_marker(decorator):continue
                        allowed.add(id(decorator))
                        values=[value.value for value in decorator.args if isinstance(value,ast.Constant) and isinstance(value.value,str)]
                        if not values or len(values)!=len(decorator.args) or decorator.keywords:
                            errors.append(f'{name}: req marker вимагає буквальні ID')
                        for value in values:
                            if value not in requirements:errors.append(f'{name}: невідомий req {value}')
                            markers.setdefault(name,set()).add(value)
        visit(tree.body)
        for node in ast.walk(tree):
            if req_marker(node) and id(node) not in allowed:
                errors.append(f'{relative}: req дозволено лише на конкретній test-функції')
    return tests,markers,errors


def matrix_shape(data):
    return isinstance(data,dict) and type(data.get('version')) is int and data.get('version')==1 and isinstance(data.get('scenarios'),list)


def load_matrix(root,requirements):
    """Rows of the matrix as (source path, row), layout errors, and whether checking must stop (DOCS-TRACE).

    The monolith docs/verification/traceability.json or the directory docs/verification/traceability/ with one
    <ID>.json per requirement; the directory's presence decides the layout and both together are an error."""
    root=Path(root);monolith=root/MATRIX;folder=root/MATRIX_DIR
    if folder.is_dir() and monolith.exists():return [],[f'{MATRIX} і {MATRIX_DIR}/: дозволена лише одна розкладка матриці'],True
    if not folder.is_dir():
        if not monolith.exists():return [],[f'Не вдалося прочитати матрицю: немає ні {MATRIX}, ні {MATRIX_DIR}/'],True
        try:data=json.loads(monolith.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError) as exc:return [],[f'Не вдалося прочитати SPEC/матрицю: {exc}'],True
        if not matrix_shape(data):return [],['Некоректна схема матриці'],True
        return [(MATRIX,row) for row in data['scenarios']],[],False
    rows=[];errors=[]
    for path in sorted(folder.iterdir()):
        name=f'{MATRIX_DIR}/{path.name}'
        if not path.is_file() or path.suffix!='.json':errors.append(f'{name}: у каталозі матриці дозволені лише файли .json');continue
        try:data=json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError) as exc:errors.append(f'{name}: не JSON: {exc}');continue
        if not matrix_shape(data):errors.append(f'{name}: некоректна схема матриці');continue
        if not data['scenarios']:errors.append(f'{name}: файл без сценаріїв');continue
        if path.stem not in requirements:errors.append(f'{name}: невідома вимога {path.stem}')
        for row in data['scenarios']:
            if isinstance(row,dict) and isinstance(row.get('requirement'),str) and row['requirement']!=path.stem and path.stem in requirements:
                errors.append(f'{name}: сценарій {row.get("id")} належить вимозі {row["requirement"]}, а не {path.stem}')
            rows.append((name,row))
    return rows,errors,False


def row_errors(errors,row,seen,scenarios,tests,bindings,root):
    """Append the errors of one matrix row; record its ID in seen and its test bindings."""
    if not isinstance(row,dict):errors.append('Матриця: запис не є об’єктом');return
    id=row.get('id')
    if not isinstance(id,str):errors.append('Матриця: ID має бути текстом');return
    if id in seen:errors.append(f'Матриця: повторний сценарій {id}')
    seen.add(id)
    if id not in scenarios:errors.append(f'Матриця: зайвий сценарій {id}')
    if row.get('requirement')!=scenarios.get(id):errors.append(f'{id}: неправильна вимога')
    if not isinstance(row.get('scope'),str) or not row['scope'].strip():errors.append(f'{id}: немає опису меж перевірки')
    refs=row.get('tests',[])
    if not isinstance(refs,list):errors.append(f'{id}: tests має бути списком');refs=[]
    for ref in refs:
        if not isinstance(ref,str) or ref not in tests:errors.append(f'{id}: конкретний тест не існує: {ref}');continue
        if isinstance(row.get('requirement'),str):bindings.setdefault(ref,set()).add(row['requirement'])
    manual=row.get('manual')
    if manual is not None:
        if not isinstance(manual,dict) or not all(isinstance(manual.get(key),str) and manual[key].strip() for key in ['procedure','reason']):
            errors.append(f'{id}: ручна перевірка потребує procedure/reason')
        else:
            try:
                parsed=urlsplit(manual['procedure'])
                if parsed.scheme or parsed.netloc or not parsed.path or not parsed.fragment:raise ValueError('процедура має посилатися на локальний документ і anchor')
                if Path(parsed.path).suffix.lower() not in {'.md','.markdown'}:raise ValueError('процедура має бути Markdown-документом')
                check_link(root,'SPEC.MD',manual['procedure'])
            except (ValueError,OSError) as exc:errors.append(f'{id}: {exc}')
    if not refs and not manual:errors.append(f'{id}: немає способу перевірки')


def check(root=ROOT,*,documents=None):
    root=Path(root).resolve();errors=[]
    try:
        requirements,scenarios,errors=spec_index_files([(name,(root/name).read_text(encoding='utf-8-sig')) for name in spec_files(root)])
        errors=errors+layout_errors(root)
    except (OSError,UnicodeError,ValueError) as exc:return [f'Не вдалося прочитати SPEC/матрицю: {exc}']
    rows,matrix_errors,fatal=load_matrix(root,requirements)
    if fatal:return errors+matrix_errors
    errors.extend(matrix_errors)
    tests,markers,test_errors=test_index(root,requirements);errors.extend(test_errors)
    seen=set();bindings={}
    for source,row in rows:
        before=len(errors)
        row_errors(errors,row,seen,scenarios,tests,bindings,root)
        if source!=MATRIX:errors[before:]=[f'{source}: {error}' for error in errors[before:]]
    for id in sorted(set(scenarios)-seen):errors.append(f'Матриця: немає сценарію {id}')
    for name,ids in markers.items():
        for id in ids-bindings.get(name,set()):errors.append(f'{name}: req {id} не має зв’язку зі сценарієм у матриці')
    docs=documents if documents is not None else spec_files(root)+DEFAULT_DOCS[1:]+[p.relative_to(root).as_posix() for p in sorted((root/'docs/adr').glob('*.md')) if p.name!='README.md']
    for document in docs:
        try:
            path=inside(root,document)
            for line in markdown_lines(path.read_text(encoding='utf-8-sig')):
                # Inline links/images; external URLs do not trigger network access.
                for target in re.findall(r'\]\((<[^>]+>|[^\s)]+)\)',line):check_link(root,document,target)
        except (OSError,UnicodeError,ValueError) as exc:errors.append(f'{document}: {exc}')
    if (root/'docs/site/site.json').exists():
        if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))  # run as `python scripts/check_docs.py`
        from scripts.check_site import check as check_site
        errors.extend(check_site(root))
    return errors


def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')  # redirected output on Windows gets a legacy code page
    errors=check()
    if errors:
        print('\n'.join(errors));return 1
    files=spec_files(ROOT);layout=f' (розділи: {len(files)-1} файлів)' if len(files)>1 else ''
    print(f'Структура SPEC{layout}, матриця, тести, markers і локальні посилання узгоджені. Тести й ручні процедури ця команда не виконувала.')
    return 0


if __name__=='__main__':sys.exit(main())
