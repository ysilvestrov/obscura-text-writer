"""Тести аналізу прогону. Запуск: <.venv>/Scripts/python -m pytest <ця тека>/test_analyze.py -q"""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

_spec = importlib.util.spec_from_file_location('record_analyze', Path(__file__).resolve().parent / 'analyze.py')
an = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(an)


def finding(scene, fact_scene):
    return {'scene': scene, 'error_quote': 'e', 'fact_scene': fact_scene, 'fact_quote': 'f', 'type': 'traits',
            'explanation': 'x', 'quotes_ok': True}


def test_hits_are_classified_from_the_findings_in_the_checked_scenes_only(monkeypatch):
    seen = []

    def fake_classify(findings, patches, scenes):
        seen.append([f.scene for f in findings])
        return SimpleNamespace(hits={'d01': 0} if any(f.scene == 'fact' for f in findings) else {})

    monkeypatch.setattr(an, 'classify', fake_classify)
    corpus = SimpleNamespace(patches=[], patched=[])
    run = {'findings': [finding('fact', 'error'), finding('error', 'fact')]}
    assert an.hits_in(run, corpus, {'error'}) == set()  # the reversed hit in the fact scene is dropped
    assert seen == [['error']]
    assert an.hits_in(run, corpus, {'error', 'fact'}) == {'d01'}
