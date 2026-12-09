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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'store_flight.local.json'
CLI_TIMEOUT = 2400
FIELDS = ('product_id', 'identity_name', 'publisher', 'flight_name', 'group_ids', 'flight_id')
VERBOSE = {'-v', '--verbose'}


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
