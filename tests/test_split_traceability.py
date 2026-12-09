import json
import subprocess

import pytest

from scripts.check_docs import check
from scripts.split_traceability import SplitError, main, render, split, verify

MONO='docs/verification/traceability.json'
DIR='docs/verification/traceability'


def row(id,requirement,scope='Межа.'):
    return {'id':id,'requirement':requirement,'scope':scope,'tests':['tests/test_demo.py::test_demo']}


A1=row('A-001-S01','A-001');B1=row('B-001-S01','B-001');A2=row('A-001-S02','A-001')
STORE=row('STORE-MCP-S01','STORE-MCP-001')


def put_monolith(root,rows,version=1):
    path=root/MONO;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps({'version':version,'scenarios':rows},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def read_dir(root):
    return {path.name:path.read_bytes() for path in sorted((root/DIR).iterdir())}


@pytest.mark.req('DOCS-TRACE')
def test_split_groups_by_requirement_keeping_order(tmp_path):
    put_monolith(tmp_path,[A1,B1,A2,STORE])
    assert split(tmp_path)==[]
    assert read_dir(tmp_path)=={
        'A-001.json':render([A1,A2]).encode('utf-8'),
        'B-001.json':render([B1]).encode('utf-8'),
        'STORE-MCP-001.json':render([STORE]).encode('utf-8')}
    assert (tmp_path/MONO).exists()==False


def test_render_format():
    assert render([B1])=='{\n  "version": 1,\n  "scenarios": [\n    {\n      "id": "B-001-S01",\n      "requirement": "B-001",\n      "scope": "Межа.",\n      "tests": [\n        "tests/test_demo.py::test_demo"\n      ]\n    }\n  ]\n}\n'


@pytest.mark.req('DOCS-TRACE')
def test_split_is_deterministic(tmp_path):
    first,second=tmp_path/'one',tmp_path/'two'
    put_monolith(first,[A1,B1,A2]);put_monolith(second,[A1,B1,A2])
    split(first);split(second)
    assert read_dir(first)==read_dir(second)


@pytest.mark.parametrize('rows,version,message',[
    ([row('X-S01','../escape')],1,'невідповідне ім’я вимоги: ../escape'),
    ([row('X-S01','')],1,'невідповідне ім’я вимоги: '),
    ([row('X-S01','a/b')],1,'невідповідне ім’я вимоги: a/b'),
    ([{**A1,'requirement':['A-001']}],1,"невідповідне ім’я вимоги: ['A-001']"),
    ([row('D-001-S01','DEMO-001'),row('d-001-S01','demo-001')],1,'невідповідне ім’я вимоги: demo-001'),
    ([row('D-001-S01','DEMO-001'),row('D-002-S01','DEMO-001X'),row('D-003-S01','Demo-001')],1,'невідповідне ім’я вимоги: Demo-001'),
    ([A1],2,'некоректна схема матриці'),
    (['рядок'],1,'рядок 1 не є об’єктом'),
],ids=['escape','empty','nested','not_text','lowercase','mixed_case','version','not_object'])
@pytest.mark.req('DOCS-TRACE')
def test_invalid_input_writes_nothing(tmp_path,capsys,rows,version,message):
    put_monolith(tmp_path,rows,version)
    before=(tmp_path/MONO).read_bytes()
    assert (main(['--root',str(tmp_path)]),capsys.readouterr().err)==(1,f'split_traceability: {message}\n')
    assert ((tmp_path/DIR).exists(),(tmp_path/MONO).read_bytes())==(False,before)


def test_missing_monolith_is_error(tmp_path,capsys):
    assert main(['--root',str(tmp_path)])==1
    assert capsys.readouterr().err==f'split_traceability: немає {MONO}\n'


@pytest.mark.req('DOCS-TRACE')
def test_refuses_existing_directory_without_replace(tmp_path,capsys):
    put_monolith(tmp_path,[A1]);(tmp_path/DIR).mkdir();(tmp_path/DIR/'A-001.json').write_text('старе',encoding='utf-8')
    assert main(['--root',str(tmp_path)])==1
    assert capsys.readouterr().err==f'split_traceability: {DIR}/ уже існує; для перенесення гілки — --replace\n'
    assert ((tmp_path/DIR/'A-001.json').read_text(encoding='utf-8'),(tmp_path/MONO).exists())==('старе',True)


@pytest.mark.req('DOCS-TRACE')
def test_replace_overwrites_and_reports_stale(tmp_path,capsys):
    put_monolith(tmp_path,[A1,B1]);(tmp_path/DIR).mkdir()
    (tmp_path/DIR/'A-001.json').write_text('старе',encoding='utf-8')
    (tmp_path/DIR/'STALE-001.json').write_text('зайве',encoding='utf-8')
    assert main(['--root',str(tmp_path),'--replace'])==2
    assert capsys.readouterr().out==f'Немає в моноліті, приберіть git rm:\n  {DIR}/STALE-001.json\n'
    assert read_dir(tmp_path)=={'A-001.json':render([A1]).encode('utf-8'),'B-001.json':render([B1]).encode('utf-8'),'STALE-001.json':'зайве'.encode('utf-8')}
    assert (tmp_path/MONO).exists()==False


def git(root,*args):
    subprocess.run(['git','-c','user.name=t','-c','user.email=t@example.invalid',*args],cwd=root,check=True,capture_output=True)


@pytest.mark.req('DOCS-TRACE')
def test_verify_matches_and_detects_difference(tmp_path):
    git(tmp_path,'init','-q');put_monolith(tmp_path,[A1,B1,A2])
    git(tmp_path,'add','-A');git(tmp_path,'commit','-qm','моноліт')
    split(tmp_path)
    assert verify(tmp_path,'HEAD')=='Каталог збігається з монолітом HEAD: вимог 2, сценаріїв 3.'
    (tmp_path/DIR/'A-001.json').write_text(render([A2,A1]),encoding='utf-8')
    with pytest.raises(SplitError,match='^A-001: сценарії відрізняються від моноліту$'):verify(tmp_path,'HEAD')
    (tmp_path/DIR/'A-001.json').unlink()
    with pytest.raises(SplitError,match='^немає файлів вимог: A-001$'):verify(tmp_path,'HEAD')


def test_verify_detects_extra_file(tmp_path):
    git(tmp_path,'init','-q');put_monolith(tmp_path,[A1])
    git(tmp_path,'add','-A');git(tmp_path,'commit','-qm','моноліт')
    split(tmp_path);(tmp_path/DIR/'B-001.json').write_text(render([B1]),encoding='utf-8')
    with pytest.raises(SplitError,match='^зайві файли вимог: B-001$'):verify(tmp_path,'HEAD')


def test_split_output_passes_check_docs(tmp_path):
    (tmp_path/'tests').mkdir()
    (tmp_path/'SPEC.MD').write_text('### Requirement: DEMO-001 — Контракт\n\n#### Scenario: DEMO-001-S01 — Приклад\n- GIVEN дані\n- WHEN дія\n- THEN результат\n',encoding='utf-8')
    (tmp_path/'tests/test_demo.py').write_text('def test_demo():\n    assert True\n',encoding='utf-8')
    put_monolith(tmp_path,[row('DEMO-001-S01','DEMO-001')])
    split(tmp_path)
    assert check(tmp_path,documents=['SPEC.MD'])==[]


@pytest.mark.req('DOCS-TRACE')
def test_empty_check_ref_writes_nothing(tmp_path,capsys):
    put_monolith(tmp_path,[A1])
    before=(tmp_path/MONO).read_bytes()
    assert (main(['--root',str(tmp_path),'--check=']),capsys.readouterr().err)==(1,'split_traceability: --check потребує непорожнього ref\n')
    assert ((tmp_path/DIR).exists(),(tmp_path/MONO).read_bytes())==(False,before)
