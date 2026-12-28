"""EDIT-SENTENCE-GROUPS-S06: the author's variant goes through selection-preview and acceptance as a manual version."""
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import RevisionConflict
from storygen.web.app import create_app
from tests.web.test_edit_split_selection import SOURCE, copyedit_case

VARIANT = 'Борис зняв важкий робочий жилет і розстебнув комір комбінезона.'


def client_for(tmp_path):
    return TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765')


def body_for(p, **extra):
    return dict(expected_revision=p['expected_revision'], proposal_fingerprint=p['proposal_fingerprint'], selected_indices=[], **extra)


def test_preview_and_acceptance_publish_the_editor_version_then_the_author_version(tmp_path):
    repo, scene, attempt = copyedit_case(tmp_path)
    with client_for(tmp_path) as client:
        url = f'/api/scenes/{scene.id}/copyedits/{attempt.id}'
        p = client.get(url).json()
        assert (p['groups'][0]['left'], p['groups'][0]['right']) == (0, len(SOURCE))
        body = body_for(p, author_variants={'0': VARIANT})
        preview = client.post(url + '/selection-preview', json=body)
        assert preview.status_code == 200 and preview.json()['text'] == VARIANT
        applied = client.post(url, json=body)
        assert applied.status_code == 200, applied.text
        result = applied.json()
        assert repo.read_text(result['editor_version']['id']) == SOURCE and result['editor_version']['kind'] == 'edited'
        manual = repo.get_version(result['version']['id'])
        assert manual.kind == 'manual' and repo.read_text(manual.id) == VARIANT
        assert repo.get_scene(scene.id).heads['prose'] == manual.id
        assert 'author_variant_error' not in result
        again = client.post(url, json={**body, 'expected_revision': repo.get_scene(scene.id).revision})
        assert again.status_code == 400 and 'змінилася поза цією пропозицією' in again.json()['detail']
    decision = repo.get_attempt(attempt.id).context['copyedit_decisions'][-1]
    assert decision['selected_indices'] == [] and decision['result_version_id'] == result['editor_version']['id']


def test_a_variant_with_a_new_paragraph_is_accepted(tmp_path):
    repo, scene, attempt = copyedit_case(tmp_path)
    text = 'Борис зняв жилет.\n\nПотім розстебнув комір.'
    with client_for(tmp_path) as client:
        url = f'/api/scenes/{scene.id}/copyedits/{attempt.id}'
        body = body_for(client.get(url).json(), author_variants={'0': text})
        preview = client.post(url + '/selection-preview', json=body)
        assert (preview.status_code, preview.json()['text']) == (200, text)
        applied = client.post(url, json=body)
    assert applied.status_code == 200, applied.text
    assert 'author_variant_error' not in applied.json()
    assert repo.read_text(repo.get_scene(scene.id).heads['prose']) == text


def test_invalid_variant_is_refused_before_any_write(tmp_path):
    repo, scene, attempt = copyedit_case(tmp_path)
    with client_for(tmp_path) as client:
        url = f'/api/scenes/{scene.id}/copyedits/{attempt.id}'
        p = client.get(url).json()
        for variants, message in [({'0': SOURCE}, 'збігається з вихідним'),
                                  ({'1': VARIANT}, 'без позначених правок'),
                                  ({'x': VARIANT}, 'без позначених правок')]:
            for suffix in ['/selection-preview', '']:
                refused = client.post(url + suffix, json=body_for(p, author_variants=variants))
                assert refused.status_code == 400 and message in refused.json()['detail']
        selected = client.post(url, json={**body_for(p, author_variants={'0': VARIANT}), 'selected_indices': [0, 1]})
        assert selected.status_code == 400 and 'без позначених правок' in selected.json()['detail']
    assert repo.get_scene(scene.id).heads.get('prose') is None
    assert repo.get_attempt(attempt.id).context.get('copyedit_decisions', []) == []


def test_failed_author_step_keeps_the_accepted_edits_and_reports_the_variant(tmp_path, monkeypatch):
    from storygen.generation import dependencies
    repo, scene, attempt = copyedit_case(tmp_path)

    def conflict(*args, **kwargs):
        raise RevisionConflict('Сцену змінено')
    with client_for(tmp_path) as client:
        # The routes are imported with the app: a patch set before that would stay in them for the whole process.
        monkeypatch.setattr(dependencies, 'save_manual_prose', conflict)
        url = f'/api/scenes/{scene.id}/copyedits/{attempt.id}'
        p = client.get(url).json()
        applied = client.post(url, json=body_for(p, author_variants={'0': VARIANT}))
    assert applied.status_code == 200, applied.text
    result = applied.json()
    assert result['author_variant_error'] == 'Сцену змінено'
    assert result['author_variants'] == {'0': VARIANT}
    assert 'editor_version' not in result and result['version']['kind'] == 'edited'
    assert repo.get_scene(scene.id).heads['prose'] == result['version']['id']
