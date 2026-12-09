"""Put a Store package into a Partner Center package flight through the Microsoft Store Developer CLI (msstore).

  upload --msix <file>   check the package, upload it into the flight draft without committing it
  commit --submission <id> --sha256 <prefix>
                         send the draft that `upload` reported to certification (only after the owner's yes)
  status                 show the state of the flight's latest submission

The CLI must already be configured with `msstore reconfigure`; this script never reads or asks for credentials.
Settings live in store_flight.local.json (not in git). The CLI's exit code proves nothing: every step is checked
against the submission's state.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from storygen.packaging import package_version  # noqa: E402

CONFIG = ROOT / 'store_flight.local.json'
CLI_TIMEOUT = 2400
FIELDS = ('product_id', 'identity_name', 'publisher', 'flight_name', 'group_ids', 'flight_id')
VERBOSE = {'-v', '--verbose'}
APPX = '{http://schemas.microsoft.com/appx/manifest/foundation/windows10}'


class Refused(Exception):
    pass


def load_config(path: Path) -> dict:
    if not path.is_file():
        raise Refused(f'Немає файла налаштувань {path.name}: створіть його за docs/packaging.md.')
    try:
        config = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise Refused(f'Не вдалося прочитати {path.name}: {error}') from None
    if not isinstance(config, dict):
        raise Refused(f'{path.name} має бути об’єктом JSON.')
    missing = [field for field in FIELDS if field not in config]
    if missing:
        raise Refused(f'У {path.name} бракує полів: {", ".join(missing)}.')
    for field in ('product_id', 'identity_name', 'publisher', 'flight_name', 'flight_id'):
        if not isinstance(config[field], str):
            raise Refused(f'Поле {field} у {path.name} має бути рядком.')
    if not config['publisher'].startswith('CN='):
        raise Refused(f'Поле publisher у {path.name} має починатися з CN= (Product identity у Partner Center).')
    groups = config['group_ids']
    if not isinstance(groups, list) or not groups or not all(isinstance(group, str) and group for group in groups):
        raise Refused(f'Поле group_ids у {path.name} має бути непорожнім списком рядків.')
    return config


def save_config(path: Path, config: dict) -> None:
    path.write_bytes((json.dumps(config, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))


def redact(text: str) -> str:
    return re.sub(r'sig=[^&\s"]*', 'sig=<приховано>', text)


class Msstore:
    def __init__(self, executable: str):
        self.executable = executable

    @classmethod
    def find(cls) -> 'Msstore':
        executable = os.environ.get('MSSTORE') or shutil.which('msstore')
        if not executable:
            raise Refused('Не знайдено msstore: встановіть Microsoft Store Developer CLI і виконайте msstore reconfigure.')
        return cls(executable)

    def run(self, args: list[str]) -> tuple[int, str, str]:
        try:
            done = subprocess.run([self.executable, *args], capture_output=True, text=True, encoding='utf-8',
                                  errors='replace', timeout=CLI_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise Refused(f'msstore {" ".join(args[:3])} не завершився за {CLI_TIMEOUT} с.') from None
        except OSError as error:
            raise Refused(f'Не вдалося запустити msstore: {error}') from None
        return done.returncode, done.stdout, done.stderr


def run_cli(cli, args: list[str]) -> tuple[str, str]:
    if VERBOSE & set(args):
        raise Refused('Ключ -v заборонено: з ним CLI друкує SAS-посилання для завантаження.')
    code, stdout, stderr = cli.run(args)
    if code:
        tail = '\n'.join(stderr.strip().splitlines()[-5:])
        raise Refused(f'msstore {" ".join(args[:3])} завершився з кодом {code}:\n{redact(tail)}')
    return stdout, stderr


def cli_json(cli, args: list[str]) -> dict:
    stdout, _ = run_cli(cli, args)
    try:
        data = json.loads(stdout)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise Refused(f'msstore {" ".join(args[:3])}: несподівана відповідь CLI замість JSON:\n{redact(stdout.strip()[:500])}')
    return data


def read_identity(msix: Path) -> dict:
    try:
        with zipfile.ZipFile(msix) as archive:
            root = ET.fromstring(archive.read('AppxManifest.xml'))
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as error:
        raise Refused(f'{msix.name} не є пакетом MSIX з AppxManifest.xml: {error}') from None
    identity = root.find(APPX + 'Identity')
    if identity is None:
        raise Refused(f'У маніфесті {msix.name} немає елемента Identity.')
    return {'name': identity.get('Name'), 'publisher': identity.get('Publisher'), 'version': identity.get('Version') or '',
            'architecture': identity.get('ProcessorArchitecture')}


def version_text(version: tuple[int, ...]) -> str:
    return '.'.join(map(str, version))


def check_identity(identity: dict, config: dict) -> tuple[int, ...]:
    if identity['name'] != config['identity_name']:
        raise Refused(f'Identity Name пакета {identity["name"]!r}, а в налаштуваннях {config["identity_name"]!r}.')
    if identity['publisher'] != config['publisher']:
        raise Refused(f'Identity Publisher пакета {identity["publisher"]!r}, а в налаштуваннях {config["publisher"]!r}.')
    if identity['architecture'] != 'x64':
        raise Refused(f'ProcessorArchitecture пакета {identity["architecture"]!r}, очікується x64.')
    version = identity['version']
    try:
        valid = len(version.split('.')) == 4 and package_version(version) == version
    except ValueError:
        valid = False
    if not valid:
        raise Refused(f'Version пакета {version!r}: потрібні чотири числа 0–65535 без провідних нулів, четверте — 0.')
    return tuple(int(part) for part in version.split('.'))


def submitted_versions(app_submission: dict, flight_submission: dict) -> list[tuple[int, ...]]:
    versions = []
    for packages in (app_submission.get('ApplicationPackages'), flight_submission.get('FlightPackages')):
        for package in packages or []:
            version = package.get('Version')
            if version:
                versions.append(tuple(int(part) for part in version.split('.')))
    return versions


def check_newer(version: tuple[int, ...], submitted: list[tuple[int, ...]]) -> None:
    newest = max(submitted, default=None)
    if newest is not None and version <= newest:
        raise Refused(f'Версія {version_text(version)} не новіша за вже подану {version_text(newest)}: '
                      'підніміть версію в pyproject.toml і зберіть пакет заново (PACKAGING-001).')
