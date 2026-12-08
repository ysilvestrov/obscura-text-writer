"""SPEC-SECTIONS: the spec as an index (SPEC.MD) plus one file per requirement in docs/spec-sections/."""
import json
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
