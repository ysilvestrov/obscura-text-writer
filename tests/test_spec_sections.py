"""SPEC-SECTIONS: the spec as an index (SPEC.MD) plus one file per requirement in docs/spec-sections/."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.check_docs import check, spec_files

REQ = '### Requirement: {id} — Контракт\n\n#### Scenario: {id}-S01 — Приклад\n- GIVEN дані\n- WHEN дія\n- THEN результат\n'
INDEX = '# Spec\n\n## Група\n\n- [DEMO-001](docs/spec-sections/DEMO-001.md)\n- [вступ](docs/spec-sections/intro.md)\n'


def sections(root):
    (root/'docs/verification').mkdir(parents=True)
    (root/'docs/spec-sections').mkdir()
    (root/'tests').mkdir()
    (root/'SPEC.MD').write_text(INDEX,encoding='utf-8')
    (root/'docs/spec-sections/DEMO-001.md').write_text(REQ.format(id='DEMO-001'),encoding='utf-8')
    (root/'docs/spec-sections/intro.md').write_text('Прозовий вступ.\n',encoding='utf-8')
    (root/'tests/test_demo.py').write_text('def test_demo():\n    assert True\n',encoding='utf-8')
    matrix={'version':1,'scenarios':[{'id':'DEMO-001-S01','requirement':'DEMO-001','tests':['tests/test_demo.py::test_demo'],'scope':'Конкретний результат.'}]}
    (root/'docs/verification/traceability.json').write_text(json.dumps(matrix,ensure_ascii=False),encoding='utf-8')


def append(root,relative,text):
    path=root/relative
    path.write_text(path.read_text(encoding='utf-8')+text,encoding='utf-8')


def orphan(root):
    (root/'docs/spec-sections/EXTRA-001.md').write_text(REQ.format(id='EXTRA-001'),encoding='utf-8')


def wrong_name(root):
    (root/'docs/spec-sections/DEMO-001.md').rename(root/'docs/spec-sections/DEMO-002.md')
    (root/'SPEC.MD').write_text(INDEX.replace('DEMO-001.md','DEMO-002.md'),encoding='utf-8')


def two_requirements(root):
    append(root,'docs/spec-sections/DEMO-001.md','\n'+REQ.format(id='DEMO-003'))


def requirement_in_prose(root):
    append(root,'docs/spec-sections/intro.md','\n'+REQ.format(id='DEMO-004'))


def requirement_in_index(root):
    append(root,'SPEC.MD','\n'+REQ.format(id='DEMO-005'))


def dangling(root):
    append(root,'SPEC.MD','- [зник](docs/spec-sections/GONE-001.md)\n')


def duplicate_id(root):
    (root/'docs/spec-sections/COPY-001.md').write_text(REQ.format(id='COPY-001').replace('COPY-001-S01','DEMO-001-S01'),encoding='utf-8')
    append(root,'SPEC.MD','- [копія](docs/spec-sections/COPY-001.md)\n')


def test_sections_layout_is_valid(tmp_path):
    sections(tmp_path)
    assert check(tmp_path,documents=spec_files(tmp_path))==[]


@pytest.mark.parametrize('mutate,expected',[
    (orphan,'розділ поза змістом: docs/spec-sections/EXTRA-001.md'),
    (wrong_name,'docs/spec-sections/DEMO-002.md: файл має містити вимогу DEMO-002'),
    (two_requirements,'docs/spec-sections/DEMO-001.md: файл має містити рівно одну вимогу'),
    (requirement_in_prose,'docs/spec-sections/intro.md: прозовий розділ не містить вимог'),
    (requirement_in_index,'SPEC.MD: індекс не містить вимог'),
    (dangling,'файл не існує'),
    (duplicate_id,'повторний ID DEMO-001-S01'),
])
@pytest.mark.req('SPEC-SECTIONS')
def test_sections_layout_fault_is_error(tmp_path,mutate,expected):
    sections(tmp_path);mutate(tmp_path)
    errors=check(tmp_path,documents=spec_files(tmp_path))
    assert any(expected in error for error in errors),errors


@pytest.mark.req('SPEC-SECTIONS')
def test_scenario_does_not_cross_files(tmp_path):
    sections(tmp_path)
    (tmp_path/'docs/spec-sections/DEMO-001.md').write_text('### Requirement: DEMO-001 — Контракт\n\nТекст.\n',encoding='utf-8')
    (tmp_path/'docs/spec-sections/intro.md').write_text('#### Scenario: DEMO-001-S01 — Приклад\n- GIVEN дані\n',encoding='utf-8')
    errors=check(tmp_path,documents=spec_files(tmp_path))
    assert 'docs/spec-sections/intro.md: сценарій DEMO-001-S01 без Requirement' in errors,errors
    assert 'SPEC: вимога DEMO-001 без Scenario' in errors,errors


def test_spec_files_monolith(tmp_path):
    (tmp_path/'SPEC.MD').write_text(REQ.format(id='DEMO-001'),encoding='utf-8')
    assert spec_files(tmp_path)==['SPEC.MD']


def test_spec_files_sections(tmp_path):
    sections(tmp_path)
    assert spec_files(tmp_path)==['SPEC.MD','docs/spec-sections/DEMO-001.md','docs/spec-sections/intro.md']


# --- split_spec.py ---------------------------------------------------------------------------

import shutil
import subprocess

from scripts.split_spec import SplitError, blank_targets, coverage_errors, cut, layout, main, plan, split

FIXTURE = Path(__file__).parent/'fixtures'/'spec_split'
NAMES = {'### A1. Межі':'architecture-a1.md','## Known limitations and deviations':'known-limitations.md'}
GIT = ['git','-c','user.name=t','-c','user.email=t@t','-c','commit.gpgsign=false','-c','core.autocrlf=false']


def git(root,*args):
    return subprocess.run([*GIT,*args],cwd=root,capture_output=True,text=True,encoding='utf-8')


def repo(tmp_path):
    root=tmp_path/'repo';shutil.copytree(FIXTURE,root)
    git(root,'init','-q','-b','main');git(root,'add','-A');git(root,'commit','-q','-m','M')
    return root


def fixture_text():
    return (FIXTURE/'SPEC.MD').read_text(encoding='utf-8')


def put(path,text):
    path.write_bytes(text.encode('utf-8'))  # LF as in the repository; Path.write_text would write CRLF on Windows


def write(root,files):
    for name,data in files.items():
        path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)


@pytest.mark.req('SPEC-SECTIONS')
def test_cut_is_lossless():
    blocks=cut(fixture_text())
    assert ''.join(block.text for block in blocks)==fixture_text()
    assert [block.kind for block in blocks]==['head','group','group','group','req','req','group','prose','req','group']
    assert blocks[3].text=='## Requirements\n\n'


@pytest.mark.req('SPEC-SECTIONS')
def test_cut_ignores_headings_in_fences():
    text=cut(fixture_text())[5].text
    assert '## Сцена N: Назва\n### Requirement: FAKE\n' in text


@pytest.mark.req('SPEC-SECTIONS')
def test_cut_requirement_without_anchor():
    blocks=cut(fixture_text())
    assert blocks[4].text.startswith('<a id="a-001"></a>\n### Requirement: A-001')
    assert blocks[5].text.startswith('### Requirement: B-001')
    assert blocks[4].text.endswith('Опис A.\n\n')


@pytest.mark.req('SPEC-SECTIONS')
def test_layout_files():
    index,files=layout(cut(fixture_text()),NAMES)
    assert sorted(files)==['docs/spec-sections/A-001.md','docs/spec-sections/B-001.md','docs/spec-sections/C-001.md',
                           'docs/spec-sections/architecture-a1.md','docs/spec-sections/known-limitations.md']
    assert '<a id="arch"></a>\n## Architecture\n\n- [A1. Межі](docs/spec-sections/architecture-a1.md)\n- [C-001 — Третя](docs/spec-sections/C-001.md)\n' in index
    assert files['docs/spec-sections/known-limitations.md']=='\nОбмеження.\n'


def test_layout_unknown_prose_fails():
    with pytest.raises(SplitError,match='немає імені для: ### A1. Межі'):layout(cut(fixture_text()),{})


@pytest.mark.req('SPEC-SECTIONS')
def test_anchor_map_renumbers_duplicate_slugs(tmp_path):
    out=split(repo(tmp_path),names=NAMES)
    assert '[x](B-001.md#технічний-опис-і-сумісність)' in out['docs/spec-sections/C-001.md'].decode('utf-8')


@pytest.mark.req('SPEC-SECTIONS')
def test_rewrite_rebases_relative_paths(tmp_path):
    text=split(repo(tmp_path),names=NAMES)['docs/spec-sections/architecture-a1.md'].decode('utf-8')
    assert '[A](A-001.md#a-001), [дод.](../verification/README.md), [зовні](https://example.invalid/#a-001), [г](../../SPEC.MD#arch)' in text


@pytest.mark.req('SPEC-SECTIONS')
def test_rewrite_inside_one_file_and_in_index(tmp_path):
    out=split(repo(tmp_path),names=NAMES)
    assert '[B](B-001.md#requirement-b-001--друга)' in out['docs/spec-sections/A-001.md'].decode('utf-8')
    assert '[перевірки](docs/verification/README.md) і [A](docs/spec-sections/A-001.md#a-001). [Зміст](#зміст).' in out['SPEC.MD'].decode('utf-8')
    assert '[не посилання](#absent-in-fence)' in out['docs/spec-sections/B-001.md'].decode('utf-8')


@pytest.mark.req('SPEC-SECTIONS')
def test_rewrite_keeps_group_anchor_in_index(tmp_path):
    adr=split(repo(tmp_path),names=NAMES)['docs/adr/001-x.md'].decode('utf-8')
    assert adr=='# ADR 001\n\nДив. [A](../spec-sections/A-001.md#a-001), [архітектура](../../SPEC.MD#architecture) і [специфікація](../../SPEC.MD).\n'


@pytest.mark.req('SPEC-SECTIONS')
def test_unmapped_link_fails_without_writing(tmp_path):
    root=repo(tmp_path);spec=root/'SPEC.MD'
    put(spec,spec.read_text(encoding='utf-8').replace('Опис B.','Опис B. [z](#absent).'))
    with pytest.raises(SplitError,match='неперенесене посилання: #absent'):split(root,names=NAMES)
    assert main(['--root',str(root),'--check'],names=NAMES)==1
    assert main(['--root',str(root)],names=NAMES)==1
    assert not (root/'docs/spec-sections').exists()


@pytest.mark.req('SPEC-SECTIONS')
def test_split_is_deterministic(tmp_path):
    assert split(repo(tmp_path/'a'),names=NAMES)==split(repo(tmp_path/'b'),names=NAMES)


@pytest.mark.req('SPEC-SECTIONS')
def test_refuses_existing_dir(tmp_path):
    root=repo(tmp_path);(root/'docs/spec-sections').mkdir()
    with pytest.raises(SplitError,match='docs/spec-sections уже існує; --into-existing'):split(root,names=NAMES)


@pytest.mark.req('SPEC-SECTIONS')
def test_split_output_passes_check_docs(tmp_path):
    root=repo(tmp_path);write(root,split(root,names=NAMES))
    (root/'tests').mkdir()
    (root/'tests/test_demo.py').write_text('def test_demo():\n    assert True\n',encoding='utf-8')
    rows=[{'id':f'{id}-S01','requirement':id,'tests':['tests/test_demo.py::test_demo'],'scope':'Приклад.'} for id in ('A-001','B-001','C-001')]
    (root/'docs/verification/traceability.json').write_text(json.dumps({'version':1,'scenarios':rows},ensure_ascii=False),encoding='utf-8')
    assert check(root,documents=spec_files(root)+['docs/adr/001-x.md'])==[]


@pytest.mark.req('SPEC-SECTIONS')
def test_group_anchor_line_stays_in_index():
    index,files=layout(cut(fixture_text()),NAMES)
    assert '<a id="arch"></a>' not in ''.join(files.values())
    assert index.count('<a id="arch"></a>\n## Architecture\n')==1


@pytest.mark.req('SPEC-SECTIONS')
def test_coverage_errors_name_dropped_and_repeated_lines():
    planned=plan(cut(fixture_text()),NAMES)
    path,lines,*rest=planned[1]
    broken=[planned[0],(path,lines[1:]+[lines[2]],*rest)]+planned[2:]
    assert coverage_errors(planned,fixture_text())==[]
    assert coverage_errors(broken,fixture_text())==[f'рядок {lines[0][1]+1} джерела не потрапив у жоден файл',
                                                   f'рядок {lines[2][1]+1} джерела потрапив у кілька файлів']


def test_blank_targets():
    assert blank_targets('[a](x.md#y) і ![b](<c d.png>) та [e]()')=='[a]() і ![b]() та [e]()'


@pytest.mark.req('SPEC-SECTIONS')
def test_branch_transfer_procedure(tmp_path):
    root=repo(tmp_path)
    git(root,'checkout','-q','-b','b')
    put(root/'SPEC.MD',fixture_text().replace('Текст A.','Текст A гілки.'))
    git(root,'commit','-qam','branch edits A')
    git(root,'checkout','-q','main')
    assert main(['--root',str(root)],names=NAMES)==0
    index=root/'SPEC.MD';put(index,index.read_text(encoding='utf-8').replace('<!-- split_spec: правила розкладки -->','Ручні правила.'))
    git(root,'add','-A');git(root,'commit','-q','-m','S')
    git(root,'checkout','-q','b')
    assert git(root,'merge','-q','main~1').returncode==0
    assert git(root,'merge','--no-commit','main').returncode==1
    assert git(root,'diff','--name-only','--diff-filter=U').stdout=='SPEC.MD\n'
    put(root/'branch-spec.md',git(root,'show',':2:SPEC.MD').stdout)
    git(root,'checkout','--theirs','SPEC.MD')
    assert main(['--root',str(root),'--from',str(root/'branch-spec.md'),'--into-existing'],names=NAMES)==0
    (root/'branch-spec.md').unlink()
    git(root,'add','-A');assert git(root,'commit','-q','-m','merge S').returncode==0
    git(root,'checkout','-q','main')
    c=root/'docs/spec-sections/C-001.md';put(c,c.read_text(encoding='utf-8').replace('Див.','Див. main:'))
    git(root,'commit','-qam','main edits C')
    git(root,'checkout','-q','b')
    assert git(root,'merge','-q','main').returncode==0
    assert 'Текст A гілки.' in (root/'docs/spec-sections/A-001.md').read_text(encoding='utf-8')
    assert 'Див. main:' in c.read_text(encoding='utf-8')
    assert 'Ручні правила.' in index.read_text(encoding='utf-8')


def test_check_docs_prints_utf8_whatever_the_code_page():
    """#658: with redirected output Windows gives stdout the system code page; cp1250 has no Cyrillic."""
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, 'PYTHONIOENCODING': 'cp1250', 'PYTHONUTF8': '0'}
    result = subprocess.run([sys.executable, 'scripts/check_docs.py'], cwd=root, env=env, capture_output=True, timeout=60)
    assert (result.returncode, result.stderr) == (0, b'')
    assert result.stdout.decode('utf-8').startswith('Структура SPEC (розділи: ')
