import copy
import hashlib
import importlib.util
import io
import json
import subprocess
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

pytestmark = pytest.mark.req('PACKAGING-001')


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
        key = ' '.join(args[:3]) if args[:2] == ['flights', 'submission'] else ' '.join(args[:2])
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


def test_submitted_versions_skip_submission_without_packages():
    assert sf.submitted_versions({}, {'FlightPackages': None}) == []


def test_check_newer_refuses_equal_version():
    with pytest.raises(sf.Refused, match='1.0.3.0'):
        sf.check_newer((1, 0, 3, 0), [(1, 0, 2, 0), (1, 0, 3, 0)])


def test_check_newer_refuses_older_version():
    with pytest.raises(sf.Refused, match='1.0.10.0'):
        sf.check_newer((1, 0, 9, 0), [(1, 0, 10, 0)])


def test_check_newer_accepts_newer():
    assert sf.check_newer((1, 0, 4, 0), [(1, 0, 2, 0), (1, 0, 3, 0)]) is None
