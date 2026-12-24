import copy
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures' / 'msstore'
PRODUCT = '9PRODUCT0000'
FLIGHT = '00000000-0000-4000-8000-00000000f117'
GROUP = '1152921500000000001'
DRAFT = '1152921500000000100'
IDENTITY = 'YuriySilvestrov.ObscuraTextWriter'
PUBLISHER = 'CN=74457D8E-5083-4D1C-A880-E84A3C21BA0D'



def _load():
    spec = importlib.util.spec_from_file_location('submit_flight_under_test', ROOT / 'scripts' / 'submit_flight.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sf = _load()


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding='utf-8'))


def config_file(tmp_path, **overrides):
    config = {'product_id': PRODUCT, 'identity_name': IDENTITY, 'publisher': PUBLISHER, 'flight_name': 'Codex acceptance',
              'group_ids': [GROUP], 'flight_id': FLIGHT}
    config.update(overrides)
    path = tmp_path / 'store_flight.local.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    return path


def msix(tmp_path, version='1.0.4.0', name=IDENTITY, publisher=PUBLISHER, architecture='x64'):
    path = tmp_path / f'Obscura-{version}.msix'
    manifest = ('<?xml version="1.0" encoding="utf-8"?>'
                '<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10">'
                f'<Identity Name="{name}" Publisher="{publisher}" Version="{version}" ProcessorArchitecture="{architecture}" />'
                '</Package>')
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('AppxManifest.xml', manifest)
    return path


class FakeCli:
    """Answers each call from a queue per command key; records every argument list."""

    def __init__(self, answers):
        self.answers = {key: list(value) for key, value in answers.items()}
        self.calls = []

    def run(self, args):
        self.calls.append(list(args))
        if args[0] == 'publish':
            key = 'publish'
        elif args[:2] == ['flights', 'submission']:
            key = ' '.join(args[:3])
        else:
            key = ' '.join(args[:2])
        return self.answers[key].pop(0)

    def commands(self):
        return [' '.join(call[:3]) for call in self.calls]


def ok(obj):
    return 0, json.dumps(obj), 'Retrieving\n'


def flight_with_draft():
    flight = fixture('flights_get_published.json')
    flight['PendingFlightSubmission'] = {'Id': DRAFT, 'ResourceLocation': f'flights/{FLIGHT}/submissions/{DRAFT}'}
    return flight


def empty_draft():
    draft = fixture('flight_submission_pending.json')
    draft['FlightPackages'] = []
    return draft


def draft_with(file_name, **fields):
    draft = fixture('flight_submission_pending.json')
    draft['FlightPackages'][0]['FileName'] = file_name
    draft.update(fields)
    return draft


# Task 1: configuration and the CLI runner

def test_config_refuses_missing_field(tmp_path):
    path = config_file(tmp_path)
    data = json.loads(path.read_text(encoding='utf-8'))
    del data['flight_name']
    path.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(sf.Refused, match='flight_name'):
        sf.load_config(path)


def test_config_refuses_publisher_without_cn(tmp_path):
    with pytest.raises(sf.Refused, match='publisher'):
        sf.load_config(config_file(tmp_path, publisher='74457D8E'))


def test_config_refuses_empty_group_list(tmp_path):
    with pytest.raises(sf.Refused, match='group_ids'):
        sf.load_config(config_file(tmp_path, group_ids=[]))


def test_config_refuses_absent_file(tmp_path):
    with pytest.raises(sf.Refused, match='store_flight.local.json'):
        sf.load_config(tmp_path / 'store_flight.local.json')


def test_save_config_round_trips_with_lf(tmp_path):
    path = tmp_path / 'c.json'
    sf.save_config(path, {'a': 'б'})
    assert path.read_bytes() == '{\n  "a": "б"\n}\n'.encode('utf-8')


def test_redact_hides_sas_signature():
    assert sf.redact('https://x/blob?sv=1&sig=abc%2F&se=1') == 'https://x/blob?sv=1&sig=<приховано>&se=1'


def test_cli_json_refuses_nonzero_exit_with_redacted_stderr():
    cli = FakeCli({'flights get': [(127, '', 'Retrieving Flight\n💥 Error!\nsig=XYZ\n')]})
    with pytest.raises(sf.Refused) as refused:
        sf.cli_json(cli, ['flights', 'get', PRODUCT, FLIGHT])
    message = str(refused.value)
    assert '💥 Error!' in message
    assert 'sig=<приховано>' in message
    assert 'XYZ' not in message


def test_cli_json_refuses_text_instead_of_json():
    cli = FakeCli({'flights get': [(0, 'Done\n', '')]})
    with pytest.raises(sf.Refused, match='несподівана відповідь CLI'):
        sf.cli_json(cli, ['flights', 'get', PRODUCT, FLIGHT])


@pytest.mark.parametrize('stdout', ['', '{"a": 1}\nDone\n'])
def test_cli_json_refuses_empty_or_trailing_text(stdout):
    cli = FakeCli({'flights get': [(0, stdout, '')]})
    with pytest.raises(sf.Refused, match='несподівана відповідь CLI'):
        sf.cli_json(cli, ['flights', 'get', PRODUCT, FLIGHT])


def test_cli_json_refuses_json_that_is_not_an_object():
    cli = FakeCli({'flights get': [(0, '[1]', '')]})
    with pytest.raises(sf.Refused, match='несподівана відповідь CLI'):
        sf.cli_json(cli, ['flights', 'get', PRODUCT, FLIGHT])


def test_cli_json_refuses_verbose_flag():
    cli = FakeCli({})
    with pytest.raises(sf.Refused, match='-v'):
        sf.cli_json(cli, ['flights', 'get', PRODUCT, FLIGHT, '-v'])
    assert cli.calls == []


def test_cli_json_reads_flight_fixture():
    cli = FakeCli({'flights get': [(0, (FIXTURES / 'flights_get_published.json').read_text(encoding='utf-8'), 'Retrieving Flight\n')]})
    assert sf.cli_json(cli, ['flights', 'get', PRODUCT, FLIGHT])['FlightId'] == FLIGHT


def test_real_runner_timeout_is_refused(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd='msstore', timeout=1)
    monkeypatch.setattr(sf.subprocess, 'run', timeout)
    with pytest.raises(sf.Refused, match='flights get'):
        sf.Msstore('msstore').run(['flights', 'get', PRODUCT, FLIGHT])


def test_real_runner_refuses_missing_cli(monkeypatch):
    monkeypatch.delenv('MSSTORE', raising=False)
    monkeypatch.setattr(sf.shutil, 'which', lambda name: None)
    with pytest.raises(sf.Refused, match='msstore'):
        sf.Msstore.find()


# Task 2: the package manifest and versions

def config_dict(tmp_path):
    return sf.load_config(config_file(tmp_path))


def test_identity_matches_config_returns_version(tmp_path):
    identity = sf.read_identity(msix(tmp_path, version='1.0.3.0'))
    assert sf.check_identity(identity, config_dict(tmp_path)) == (1, 0, 3, 0)


@pytest.mark.parametrize('package, field', [
    ({'name': 'Obscura.CI'}, 'Name'),
    ({'publisher': 'CN=Obscura CI'}, 'Publisher'),
    ({'architecture': 'arm64'}, 'ProcessorArchitecture'),
    ({'version': '1.0.3.1'}, 'Version'),
    ({'version': '1.0.65536.0'}, 'Version'),
    ({'version': '1.0.03.0'}, 'Version'),
    ({'version': '1.0.3'}, 'Version'),
])
def test_identity_refuses_a_mismatching_field(tmp_path, package, field):
    identity = sf.read_identity(msix(tmp_path, **package))
    with pytest.raises(sf.Refused, match=field):
        sf.check_identity(identity, config_dict(tmp_path))


def test_read_identity_refuses_non_zip(tmp_path):
    path = tmp_path / 'Obscura-1.0.4.0.msix'
    path.write_text('not a package', encoding='utf-8')
    with pytest.raises(sf.Refused, match='Obscura-1.0.4.0.msix'):
        sf.read_identity(path)


def test_read_identity_refuses_package_without_identity(tmp_path):
    path = tmp_path / 'Obscura-1.0.4.0.msix'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('AppxManifest.xml', '<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10" />')
    with pytest.raises(sf.Refused, match='Identity'):
        sf.read_identity(path)


def test_submitted_versions_skip_null():
    assert sf.submitted_versions(fixture('submission_get_published.json'), fixture('flight_submission_pending.json')) == [(1, 0, 2, 0)]


def test_submitted_versions_take_both_app_and_flight():
    assert sf.submitted_versions(fixture('submission_get_published.json'),
                                 fixture('flight_submission_published.json')) == [(1, 0, 2, 0), (1, 0, 3, 0)]


def test_submitted_versions_skip_missing_version_key():
    app = {'ApplicationPackages': [{'FileName': 'a.msix'}]}
    assert sf.submitted_versions(app, {'FlightPackages': []}) == []


def test_submitted_versions_refuse_unrecognised_app_answer():
    with pytest.raises(sf.Refused, match='ApplicationPackages'):
        sf.submitted_versions({}, {'FlightPackages': []})


def test_submitted_versions_refuse_unrecognised_flight_answer():
    with pytest.raises(sf.Refused, match='FlightPackages'):
        sf.submitted_versions({'ApplicationPackages': []}, {})


def test_check_newer_refuses_equal_version():
    with pytest.raises(sf.Refused, match='1.0.3.0'):
        sf.check_newer((1, 0, 3, 0), [(1, 0, 2, 0), (1, 0, 3, 0)])


def test_check_newer_refuses_older_version():
    with pytest.raises(sf.Refused, match='1.0.10.0'):
        sf.check_newer((1, 0, 9, 0), [(1, 0, 10, 0)])


def test_check_newer_accepts_newer():
    assert sf.check_newer((1, 0, 4, 0), [(1, 0, 2, 0), (1, 0, 3, 0)]) is None


# Task 3: upload

PUBLISHED_OK = (0, 'Successfully uploaded the application package.\nSkipping submission commit.\n', '')


def upload_answers(*, first_flight=None, first_draft=None, after_flight=None, after_draft=None, publish=PUBLISHED_OK):
    return {
        'flights get': [ok(first_flight or flight_with_draft()), ok(after_flight or flight_with_draft())],
        'submission get': [ok(fixture('submission_get_published.json'))],
        'flights submission get': [ok(first_draft or empty_draft()), ok(after_draft or draft_with('Obscura-1.0.4.0.msix'))],
        'publish': [publish],
    }


def run_upload(tmp_path, cli, package=None, **config):
    out = io.StringIO()
    path = config_file(tmp_path, **config)
    code = sf.upload(cli, path, package or msix(tmp_path), out)
    return code, out.getvalue(), path


def test_upload_refuses_empty_flight_id_before_cli(tmp_path):
    cli = FakeCli({})
    with pytest.raises(sf.Refused, match='create-flight'):
        run_upload(tmp_path, cli, flight_id='')
    assert cli.calls == []


def test_upload_refuses_foreign_package_before_cli(tmp_path):
    cli = FakeCli({})
    with pytest.raises(sf.Refused, match='Name'):
        run_upload(tmp_path, cli, package=msix(tmp_path, name='Obscura.CI'))
    assert cli.calls == []


def test_upload_refuses_group_mismatch(tmp_path):
    flight = flight_with_draft()
    flight['GroupIds'] = ['1152921500000000002']
    cli = FakeCli(upload_answers(first_flight=flight))
    with pytest.raises(sf.Refused, match='GroupIds'):
        run_upload(tmp_path, cli)
    assert [call[0] for call in cli.calls].count('publish') == 0


def test_upload_refuses_draft_with_package(tmp_path):
    cli = FakeCli(upload_answers(first_draft=draft_with('Obscura-1.0.3.0.msix')))
    with pytest.raises(sf.Refused, match='Partner Center'):
        run_upload(tmp_path, cli)
    assert [call[0] for call in cli.calls].count('publish') == 0


def test_upload_after_published_flight_compares_with_published_version(tmp_path):
    cli = FakeCli(upload_answers(first_flight=fixture('flights_get_published.json'),
                                 first_draft=fixture('flight_submission_published.json')))
    with pytest.raises(sf.Refused, match='1.0.3.0'):
        run_upload(tmp_path, cli, package=msix(tmp_path, version='1.0.3.0'))
    assert [call[0] for call in cli.calls].count('publish') == 0


def test_upload_after_published_flight_does_not_treat_published_packages_as_a_draft(tmp_path):
    cli = FakeCli(upload_answers(first_flight=fixture('flights_get_published.json'),
                                 first_draft=fixture('flight_submission_published.json')))
    code, _, _ = run_upload(tmp_path, cli)
    assert code == 0
    assert [call[0] for call in cli.calls].count('publish') == 1


def test_upload_refuses_when_publish_exits_zero_but_no_draft_appears(tmp_path):
    cli = FakeCli(upload_answers(first_flight=fixture('flights_get_published.json'),
                                 first_draft=fixture('flight_submission_published.json'),
                                 after_flight=fixture('flights_get_published.json'),
                                 publish=(0, "We could not find a project publisher for the project at 'x'.\n", '')))
    with pytest.raises(sf.Refused, match='чернетки немає'):
        run_upload(tmp_path, cli)


def test_upload_refuses_when_draft_holds_other_file(tmp_path):
    cli = FakeCli(upload_answers(after_draft=draft_with('Obscura-1.0.3.0.msix')))
    with pytest.raises(sf.Refused, match='Obscura-1.0.3.0.msix'):
        run_upload(tmp_path, cli)


def test_upload_accepts_draft_that_replaces_the_published_package(tmp_path):
    package = msix(tmp_path)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    cli = FakeCli(upload_answers(first_flight=fixture('flights_get_published.json'),
                                 first_draft=fixture('flight_submission_published.json'),
                                 after_draft=fixture('flight_submission_replacing.json')))
    code, _, path = run_upload(tmp_path, cli, package=package)
    assert code == 0
    assert json.loads(path.read_text(encoding='utf-8'))['last_upload'] == {
        'flight_id': FLIGHT, 'submission_id': DRAFT, 'file_name': 'Obscura-1.0.4.0.msix', 'sha256': digest}


@pytest.mark.parametrize('state', ['Uploaded', 'PendingUpload', None])
def test_upload_refuses_extra_package_that_stays_in_the_draft(tmp_path, state):
    draft = fixture('flight_submission_replacing.json')
    draft['FlightPackages'][0]['FileStatus'] = state
    cli = FakeCli(upload_answers(after_draft=draft))
    with pytest.raises(sf.Refused, match='Obscura-1.0.3.0.msix'):
        run_upload(tmp_path, cli)


def test_upload_refuses_draft_that_only_deletes_the_published_package(tmp_path):
    draft = fixture('flight_submission_replacing.json')
    del draft['FlightPackages'][1]
    cli = FakeCli(upload_answers(after_draft=draft))
    with pytest.raises(sf.Refused, match=r'\[\]'):
        run_upload(tmp_path, cli)


def test_upload_refuses_draft_already_replacing_the_published_package(tmp_path):
    cli = FakeCli(upload_answers(first_draft=fixture('flight_submission_replacing.json')))
    with pytest.raises(sf.Refused, match=r"\['Obscura-1.0.4.0.msix'\]"):
        run_upload(tmp_path, cli)
    assert [call[0] for call in cli.calls].count('publish') == 0


def test_upload_refuses_when_draft_is_empty_after_publish(tmp_path):
    cli = FakeCli(upload_answers(after_draft=empty_draft()))
    with pytest.raises(sf.Refused, match=r'\[\]'):
        run_upload(tmp_path, cli)


def test_upload_refuses_draft_with_errors(tmp_path):
    draft = draft_with('Obscura-1.0.4.0.msix')
    draft['StatusDetails']['Errors'] = [{'Code': 'InvalidPackage', 'Details': 'broken'}]
    cli = FakeCli(upload_answers(after_draft=draft))
    with pytest.raises(sf.Refused, match='InvalidPackage'):
        run_upload(tmp_path, cli)


def test_upload_refuses_draft_in_other_state(tmp_path):
    cli = FakeCli(upload_answers(after_draft=draft_with('Obscura-1.0.4.0.msix', Status='CommitFailed')))
    with pytest.raises(sf.Refused, match='CommitFailed'):
        run_upload(tmp_path, cli)


def test_upload_refuses_when_draft_id_differs_from_flight(tmp_path):
    cli = FakeCli(upload_answers(after_draft=draft_with('Obscura-1.0.4.0.msix', Id='1152921500000000999')))
    with pytest.raises(sf.Refused, match='1152921500000000999'):
        run_upload(tmp_path, cli)


def test_upload_refuses_when_publish_fails(tmp_path):
    cli = FakeCli(upload_answers(publish=(1, '', 'Upload failed sig=SECRET\n')))
    with pytest.raises(sf.Refused) as refused:
        run_upload(tmp_path, cli)
    assert 'SECRET' not in str(refused.value)


def test_upload_records_last_upload_and_prints_commit_command(tmp_path):
    package = msix(tmp_path)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    cli = FakeCli(upload_answers())
    code, out, path = run_upload(tmp_path, cli, package=package)
    assert code == 0
    assert json.loads(path.read_text(encoding='utf-8'))['last_upload'] == {
        'flight_id': FLIGHT, 'submission_id': DRAFT, 'file_name': 'Obscura-1.0.4.0.msix', 'sha256': digest}
    assert f'commit --submission {DRAFT} --sha256 {digest[:12]}' in out


def test_upload_publishes_the_file_into_the_flight_without_commit(tmp_path):
    package = msix(tmp_path)
    cli = FakeCli(upload_answers())
    run_upload(tmp_path, cli, package=package)
    assert [call for call in cli.calls if call[0] == 'publish'] == [
        ['publish', str(package), '-id', PRODUCT, '-f', FLIGHT, '--noCommit', '--replacePackages', '--uploadTimeout', '1800']]


def test_upload_never_passes_verbose(tmp_path):
    cli = FakeCli(upload_answers())
    run_upload(tmp_path, cli)
    assert [call for call in cli.calls if {'-v', '--verbose'} & set(call)] == []


def test_upload_prints_warnings(tmp_path):
    draft = draft_with('Obscura-1.0.4.0.msix')
    draft['StatusDetails']['Warnings'] = [{'Code': 'PackageValidationWarning', 'Details': 'runFullTrust needs approval'}]
    cli = FakeCli(upload_answers(after_draft=draft))
    _, out, _ = run_upload(tmp_path, cli)
    assert 'PackageValidationWarning: runFullTrust needs approval' in out


# Task 4: commit and status

DIGEST = 'a' * 64


def committed_config(tmp_path, **last):
    record = {'flight_id': FLIGHT, 'submission_id': DRAFT, 'file_name': 'Obscura-1.0.4.0.msix', 'sha256': DIGEST}
    record.update(last)
    return config_file(tmp_path, last_upload=record)


def commit_answers(*, draft=None, states=('PreProcessing',), flight=None):
    after = []
    for state in states:
        submission = draft_with('Obscura-1.0.4.0.msix', Status=state)
        after.append(ok(submission))
    return {
        'flights get': [ok(flight or flight_with_draft())],
        'flights submission get': [ok(draft or draft_with('Obscura-1.0.4.0.msix')), *after],
        'flights submission publish': [(0, '', 'Flight Submission Commited with status CommitStarted\n')],
    }


def run_commit(path, cli, submission=DRAFT, sha=DIGEST[:12]):
    out = io.StringIO()
    slept = []
    code = sf.commit(cli, path, submission, sha, out, sleep=slept.append, interval=30, limit=90)
    return code, out.getvalue(), slept


@pytest.mark.parametrize('submission, sha, message', [
    ('1152921500000000999', DIGEST[:12], 'submission'),
    (DRAFT, 'b' * 12, 'sha256'),
    (DRAFT, DIGEST[:11], '12'),
])
def test_commit_refuses_arguments_not_matching_last_upload(tmp_path, submission, sha, message):
    cli = FakeCli(commit_answers())
    with pytest.raises(sf.Refused, match=message):
        run_commit(committed_config(tmp_path), cli, submission, sha)
    assert cli.calls == []


def test_commit_refuses_without_last_upload(tmp_path):
    cli = FakeCli(commit_answers())
    with pytest.raises(sf.Refused, match='upload'):
        run_commit(config_file(tmp_path), cli)
    assert cli.calls == []


def test_commit_refuses_last_upload_of_other_flight(tmp_path):
    cli = FakeCli(commit_answers())
    with pytest.raises(sf.Refused, match='flight'):
        run_commit(committed_config(tmp_path, flight_id='00000000-0000-4000-8000-000000000002'), cli)
    assert cli.calls == []


def test_commit_refuses_when_flight_draft_differs(tmp_path):
    flight = flight_with_draft()
    flight['PendingFlightSubmission']['Id'] = '1152921500000000999'
    cli = FakeCli(commit_answers(flight=flight))
    with pytest.raises(sf.Refused, match='1152921500000000999'):
        run_commit(committed_config(tmp_path), cli)
    assert 'flights submission publish' not in cli.commands()


def test_commit_refuses_when_flight_has_no_draft(tmp_path):
    cli = FakeCli(commit_answers(flight=fixture('flights_get_published.json')))
    with pytest.raises(sf.Refused, match='чернетки немає'):
        run_commit(committed_config(tmp_path), cli)
    assert 'flights submission publish' not in cli.commands()


def test_commit_refuses_draft_with_two_packages(tmp_path):
    draft = draft_with('Obscura-1.0.4.0.msix')
    draft['FlightPackages'].append(dict(draft['FlightPackages'][0], FileName='Obscura-1.0.3.0.msix'))
    cli = FakeCli(commit_answers(draft=draft))
    with pytest.raises(sf.Refused, match='Obscura-1.0.3.0.msix'):
        run_commit(committed_config(tmp_path), cli)
    assert 'flights submission publish' not in cli.commands()


def test_commit_sends_draft_that_replaces_the_published_package(tmp_path):
    cli = FakeCli(commit_answers(draft=fixture('flight_submission_replacing.json')))
    code, _, _ = run_commit(committed_config(tmp_path), cli)
    assert code == 0
    assert cli.commands().count('flights submission publish') == 1


def test_commit_waits_through_commit_started_and_returns_0(tmp_path):
    cli = FakeCli(commit_answers(states=('CommitStarted', 'CommitStarted', 'PreProcessing')))
    code, out, slept = run_commit(committed_config(tmp_path), cli)
    assert code == 0
    assert slept == [30, 30, 30]
    assert 'PreProcessing' in out
    assert cli.commands().count('flights submission publish') == 1


def test_commit_failed_state_returns_1(tmp_path):
    cli = FakeCli(commit_answers(states=('CommitFailed',)))
    code, out, _ = run_commit(committed_config(tmp_path), cli)
    assert code == 1
    assert 'CommitFailed' in out


def test_commit_timeout_returns_1(tmp_path):
    cli = FakeCli(commit_answers(states=('CommitStarted', 'CommitStarted', 'CommitStarted')))
    code, out, slept = run_commit(committed_config(tmp_path), cli)
    assert code == 1
    assert slept == [30, 30, 30]
    assert '90' in out


def test_commit_unknown_state_returns_1(tmp_path):
    cli = FakeCli(commit_answers(states=('Mystery',)))
    code, out, _ = run_commit(committed_config(tmp_path), cli)
    assert code == 1
    assert 'Mystery' in out


def test_status_prints_state_packages_and_warnings(tmp_path):
    submission = fixture('flight_submission_published.json')
    submission['StatusDetails']['Warnings'] = [{'Code': 'PackageValidationWarning', 'Details': 'runFullTrust'}]
    cli = FakeCli({'flights submission get': [ok(submission)]})
    out = io.StringIO()
    assert sf.status(cli, config_file(tmp_path), out) == 0
    lines = out.getvalue().splitlines()
    assert lines[:3] == ['Подання 1152921500000000100: Published', 'Obscura-1.0.3.0.msix 1.0.3.0 x64',
                         'Warning: PackageValidationWarning: runFullTrust']


def test_status_prints_certification_reports(tmp_path):
    submission = fixture('flight_submission_published.json')
    submission['StatusDetails']['CertificationReports'] = [{'Date': '2026-12-09T12:00:00Z', 'ReportUrl': 'https://x/report?sig=S'}]
    cli = FakeCli({'flights submission get': [ok(submission)]})
    out = io.StringIO()
    sf.status(cli, config_file(tmp_path), out)
    assert out.getvalue().splitlines()[-1] == 'Звіт сертифікації 2026-12-09T12:00:00Z: https://x/report?sig=<приховано>'


def test_help_runs_without_cli(capsys):
    with pytest.raises(SystemExit) as stop:
        sf.main(['--help'])
    assert stop.value.code == 0
    assert 'upload' in capsys.readouterr().out


def test_main_reports_refusal_with_code_1(tmp_path, capsys):
    assert sf.main(['--config', str(tmp_path / 'missing.json'), 'status']) == 1
    assert 'missing.json' in capsys.readouterr().err


def test_main_writes_utf8_on_a_legacy_console(tmp_path, monkeypatch):
    raw = io.BytesIO()
    monkeypatch.setattr(sf.sys, 'stderr', io.TextIOWrapper(raw, encoding='cp1250', errors='strict'))
    assert sf.main(['--config', str(tmp_path / 'missing.json'), 'status']) == 1
    sf.sys.stderr.flush()
    assert raw.getvalue().decode('utf-8').startswith('Відмова: Немає файла налаштувань missing.json')


# Final review fixes

def test_upload_forgets_previous_approval_before_publish(tmp_path):
    path = config_file(tmp_path, last_upload={'flight_id': FLIGHT, 'submission_id': DRAFT, 'file_name': 'Obscura-1.0.4.0.msix',
                                              'sha256': DIGEST})
    answers = upload_answers()
    answers['flights get'][1] = (1, '', 'network down\n')
    cli = FakeCli(answers)
    with pytest.raises(sf.Refused, match='network down'):
        sf.upload(cli, path, msix(tmp_path), io.StringIO())
    assert 'last_upload' not in json.loads(path.read_text(encoding='utf-8'))


def test_upload_refuses_when_draft_answer_has_other_id(tmp_path):
    cli = FakeCli(upload_answers(first_draft=draft_with('Obscura-1.0.4.0.msix', Id='1152921500000000999')))
    with pytest.raises(sf.Refused, match='несподівана відповідь CLI'):
        run_upload(tmp_path, cli)
    assert [call[0] for call in cli.calls].count('publish') == 0


def test_commit_refuses_success_read_from_another_submission(tmp_path):
    answers = commit_answers(states=())
    answers['flights submission get'].append(ok(fixture('flight_submission_published.json') | {'Id': '1152921500000000777'}))
    cli = FakeCli(answers)
    code, out, _ = run_commit(committed_config(tmp_path), cli)
    assert code == 1
    assert out.splitlines()[-1] == 'CLI повернув подання 1152921500000000777, а відправлено 1152921500000000100.'


def test_commit_without_state_change_returns_1(tmp_path):
    cli = FakeCli(commit_answers(states=('PendingCommit',)))
    code, out, _ = run_commit(committed_config(tmp_path), cli)
    assert code == 1
    assert out.splitlines()[-1] == 'Стан подання: PendingCommit'


# Harness task 1: upload --run

class FakeGh:
    def __init__(self, run, files=()):
        self.run_info = run
        self.files = files
        self.calls = []

    def run(self, args):
        self.calls.append(list(args))
        if args[1] == 'view':
            return 0, json.dumps(self.run_info), ''
        folder = Path(args[args.index('-D') + 1])
        for name, content in self.files:
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        return 0, '', ''


GOOD_RUN = {'workflowName': 'store-build', 'conclusion': 'success'}
BUILT = (('BUILD-OK.json', b'{}'), ('x/Obscura-1.0.4.0.msix', b'PK'))


def test_fetch_run_returns_the_single_package(tmp_path):
    gh = FakeGh(GOOD_RUN, BUILT)
    assert sf.fetch_run(gh, '42', tmp_path / 'run-42') == tmp_path / 'run-42' / 'x' / 'Obscura-1.0.4.0.msix'
    assert gh.calls == [['run', 'view', '42', '--json', 'workflowName,conclusion'],
                        ['run', 'download', '42', '-n', 'store-build-reports', '-D', str(tmp_path / 'run-42')]]


def test_fetch_run_accepts_existing_empty_folder(tmp_path):
    (tmp_path / 'run-42').mkdir()
    assert sf.fetch_run(FakeGh(GOOD_RUN, BUILT), '42', tmp_path / 'run-42').name == 'Obscura-1.0.4.0.msix'


@pytest.mark.parametrize('run, message', [
    ({'workflowName': 'ci', 'conclusion': 'success'}, 'ci'),
    ({'workflowName': 'store-build', 'conclusion': 'failure'}, 'failure'),
])
def test_fetch_run_refuses_run_that_is_not_a_successful_store_build(tmp_path, run, message):
    gh = FakeGh(run, BUILT)
    with pytest.raises(sf.Refused, match=message):
        sf.fetch_run(gh, '42', tmp_path / 'run-42')
    assert len(gh.calls) == 1


def test_fetch_run_refuses_non_empty_folder_without_gh(tmp_path):
    (tmp_path / 'run-42').mkdir()
    (tmp_path / 'run-42' / 'old.txt').write_text('x', encoding='utf-8')
    gh = FakeGh(GOOD_RUN, BUILT)
    with pytest.raises(sf.Refused, match='run-42'):
        sf.fetch_run(gh, '42', tmp_path / 'run-42')
    assert gh.calls == []


@pytest.mark.parametrize('files, message', [
    ((('BUILD-OK.json', b'{}'), ('BUILD-FAILED.txt', b'x'), ('Obscura-1.0.4.0.msix', b'PK')), 'BUILD-FAILED.txt'),
    ((('Obscura-1.0.4.0.msix', b'PK'),), 'BUILD-OK.json'),
    ((('BUILD-OK.json', b'{}'), ('a/Obscura-1.0.4.0.msix', b'PK'), ('b/Obscura-1.0.5.0.msix', b'PK')), '2'),
    ((('BUILD-OK.json', b'{}'),), '0'),
])
def test_fetch_run_refuses_artifact_without_one_good_package(tmp_path, files, message):
    with pytest.raises(sf.Refused, match=message):
        sf.fetch_run(FakeGh(GOOD_RUN, files), '42', tmp_path / 'run-42')


def test_fetch_run_refuses_gh_failure(tmp_path):
    class BrokenGh:
        def run(self, args):
            return 4, '', 'gh: To get started with GitHub CLI, please run:  gh auth login\n'
    with pytest.raises(sf.Refused, match='gh auth login'):
        sf.fetch_run(BrokenGh(), '42', tmp_path / 'run-42')


def test_main_upload_requires_msix_or_run(capsys):
    with pytest.raises(SystemExit) as stop:
        sf.main(['upload'])
    assert stop.value.code == 2


# Harness task 2: create-flight

def test_create_flight_refuses_filled_flight_id_without_cli(tmp_path):
    cli = FakeCli({})
    with pytest.raises(sf.Refused, match='flight_id'):
        sf.create_flight(cli, config_file(tmp_path), io.StringIO())
    assert cli.calls == []


def test_create_flight_records_flight_id(tmp_path):
    path = config_file(tmp_path, flight_id='')
    cli = FakeCli({'flights create': [ok(fixture('flights_create.json'))]})
    assert sf.create_flight(cli, path, io.StringIO()) == 0
    assert json.loads(path.read_text(encoding='utf-8'))['flight_id'] == FLIGHT
    assert cli.calls == [['flights', 'create', PRODUCT, 'Codex acceptance', '--group-ids', GROUP]]


def test_create_flight_refuses_answer_without_flight_id(tmp_path):
    path = config_file(tmp_path, flight_id='')
    before = path.read_bytes()
    cli = FakeCli({'flights create': [ok({'FriendlyName': 'Codex acceptance'})]})
    with pytest.raises(sf.Refused, match='FlightId'):
        sf.create_flight(cli, path, io.StringIO())
    assert path.read_bytes() == before


@pytest.mark.parametrize('command', [['create-flight'], ['status'], ['upload', '--run', '42']])
def test_script_runs_every_command_as_a_program(tmp_path, command):
    done = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'submit_flight.py'), '--config', str(tmp_path / 'missing.json'),
                           *command], capture_output=True, timeout=120, cwd=tmp_path,
                          env={**os.environ, 'GH': str(tmp_path / 'no-gh.exe')})
    assert (done.returncode, done.stderr.decode('utf-8')[:8]) == (1, 'Відмова:')


# PR cross-review fixes

def test_upload_refuses_malformed_pending_submission(tmp_path):
    flight = flight_with_draft()
    flight['PendingFlightSubmission'] = {}
    cli = FakeCli(upload_answers(first_flight=flight))
    with pytest.raises(sf.Refused, match='несподівана відповідь CLI'):
        run_upload(tmp_path, cli)
    assert [call[0] for call in cli.calls].count('publish') == 0


def test_details_and_errors_are_redacted(tmp_path):
    draft = draft_with('Obscura-1.0.4.0.msix')
    draft['StatusDetails']['Errors'] = [{'Code': 'Bad', 'Details': 'https://x/blob?sig=SECRET&se=1'}]
    with pytest.raises(sf.Refused) as refused:
        sf.check_draft(draft, DRAFT, 'Obscura-1.0.4.0.msix')
    out = io.StringIO()
    sf.print_details(draft, out)
    assert 'SECRET' not in str(refused.value) + out.getvalue()
    assert out.getvalue() == 'Error: Bad: https://x/blob?sig=<приховано>&se=1\n'


def test_fetch_run_resolves_relative_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    gh = FakeGh(GOOD_RUN, BUILT)
    assert sf.fetch_run(gh, '42', Path('download')) == tmp_path / 'download' / 'x' / 'Obscura-1.0.4.0.msix'
    assert gh.calls[1][-1] == str(tmp_path / 'download')


def test_upload_commit_command_names_a_non_default_config(tmp_path):
    cli = FakeCli(upload_answers())
    _, out, path = run_upload(tmp_path, cli)
    assert f'python scripts/submit_flight.py --config "{path}" commit --submission {DRAFT} --sha256 ' in out
