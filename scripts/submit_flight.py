"""Put a Store package into a Partner Center package flight through the Microsoft Store Developer CLI (msstore).

  create-flight          create the flight for the configured groups once and record its ID
  upload (--msix <file> | --run <store-build run id>)
                         check the package, upload it into the flight draft without committing it
  commit --submission <id> --sha256 <prefix>
                         send the draft that `upload` reported to certification (only after the owner's yes)
  status                 show the state of the flight's latest submission

The CLI must already be configured with `msstore reconfigure`; this script never reads or asks for credentials.
Settings live in store_flight.local.json (not in git). The CLI's exit code proves nothing: every step is checked
against the submission's state.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from storygen.packaging import package_version  # noqa: E402

CONFIG = ROOT / 'store_flight.local.json'
CLI_TIMEOUT = 2400
UPLOAD_TIMEOUT = '1800'
GH_TIMEOUT = 900
ACCEPTANCE = Path('C:/work/obscura-acceptance')
FIELDS = ('product_id', 'identity_name', 'publisher', 'flight_name', 'group_ids', 'flight_id')
VERBOSE = {'-v', '--verbose'}
ACCEPTED = ('PreProcessing', 'Certification', 'Release', 'Publishing', 'Published')
MIN_SHA = 12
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
    for submission, field in ((app_submission, 'ApplicationPackages'), (flight_submission, 'FlightPackages')):
        packages = submission.get(field)
        if not isinstance(packages, list):
            raise Refused(f'несподівана відповідь CLI: у поданні немає списку {field}.')
        for package in packages:
            version = package.get('Version')
            if version:
                versions.append(tuple(int(part) for part in version.split('.')))
    return versions


def check_newer(version: tuple[int, ...], submitted: list[tuple[int, ...]]) -> None:
    newest = max(submitted, default=None)
    if newest is not None and version <= newest:
        raise Refused(f'Версія {version_text(version)} не новіша за вже подану {version_text(newest)}: '
                      'підніміть версію в pyproject.toml і зберіть пакет заново (PACKAGING-001).')


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def pending_id(flight: dict) -> str | None:
    pending = flight.get('PendingFlightSubmission')
    if pending is None:
        return None
    draft_id = pending.get('Id') if isinstance(pending, dict) else None
    if not isinstance(draft_id, str) or not draft_id:
        raise Refused(f'несподівана відповідь CLI: PendingFlightSubmission без Id: {pending!r}.')
    return draft_id


def checked_flight(cli, config: dict) -> dict:
    flight = cli_json(cli, ['flights', 'get', config['product_id'], config['flight_id']])
    if sorted(flight.get('GroupIds') or []) != sorted(config['group_ids']):
        raise Refused(f'GroupIds flight-у {flight.get("GroupIds")} не збігаються з group_ids у налаштуваннях {config["group_ids"]}.')
    return flight


def package_names(submission: dict) -> list[str]:
    """The packages the submission will contain. A new draft copies the published package, and `--replacePackages` keeps
    it in the list as PendingDelete until the draft is published (#677)."""
    return [package.get('FileName') for package in submission.get('FlightPackages') or []
            if package.get('FileStatus') != 'PendingDelete']


def print_details(submission: dict, out) -> None:
    details = submission.get('StatusDetails') or {}
    for kind in ('Errors', 'Warnings'):
        for item in details.get(kind) or []:
            print(redact(f'{kind[:-1]}: {item.get("Code")}: {item.get("Details")}'), file=out)


def check_draft(submission: dict, draft_id: str, file_name: str) -> None:
    if submission.get('Id') != draft_id:
        raise Refused(f'CLI повернув подання {submission.get("Id")}, а чернетка flight-у — {draft_id}.')
    errors = (submission.get('StatusDetails') or {}).get('Errors') or []
    if errors:
        listed = '; '.join(f'{item.get("Code")}: {item.get("Details")}' for item in errors)
        raise Refused(redact(f'У чернетці {draft_id} є помилки: {listed}'))
    if submission.get('Status') != 'PendingCommit':
        raise Refused(f'Чернетка {draft_id} у стані {submission.get("Status")}, очікується PendingCommit.')
    if package_names(submission) != [file_name]:
        raise Refused(f'У чернетці {draft_id} пакети {package_names(submission)}, очікується [{file_name!r}].')


def upload(cli, config_path: Path, msix: Path, out) -> int:
    config = load_config(config_path)
    if not config['flight_id']:
        raise Refused('У налаштуваннях порожній flight_id: спершу виконайте create-flight.')
    version = check_identity(read_identity(msix), config)
    product, flight_id = config['product_id'], config['flight_id']
    flight = checked_flight(cli, config)
    app_submission = cli_json(cli, ['submission', 'get', product])
    flight_submission = cli_json(cli, ['flights', 'submission', 'get', product, flight_id])
    check_newer(version, submitted_versions(app_submission, flight_submission))
    draft_before = pending_id(flight)
    if draft_before is not None and flight_submission.get('Id') != draft_before:
        raise Refused(f'несподівана відповідь CLI: чернетка flight-у {draft_before}, а прочитано подання {flight_submission.get("Id")}.')
    if draft_before is not None and package_names(flight_submission):
        raise Refused(f'У чернетці {draft_before} уже є пакети {package_names(flight_submission)}: видаліть цю чернетку '
                      'в Partner Center і повторіть upload.')
    digest = sha256_of(msix)
    if 'last_upload' in config:
        # An approval given for an earlier upload must not survive an upload that fails halfway.
        del config['last_upload']
        save_config(config_path, config)
    print(f'Завантаження {msix.name} ({version_text(version)}) у flight {config["flight_name"]}…', file=out)
    run_cli(cli, ['publish', str(msix), '-id', product, '-f', flight_id, '--noCommit', '--replacePackages',
                  '--uploadTimeout', UPLOAD_TIMEOUT])
    draft_id = pending_id(checked_flight(cli, config))
    if draft_id is None:
        raise Refused('Після publish у flight-і чернетки немає: CLI не завантажив пакет, хоча завершився без помилки.')
    draft = cli_json(cli, ['flights', 'submission', 'get', product, flight_id])
    check_draft(draft, draft_id, msix.name)
    config['last_upload'] = {'flight_id': flight_id, 'submission_id': draft_id, 'file_name': msix.name, 'sha256': digest}
    save_config(config_path, config)
    print_details(draft, out)
    print(f'Чернетка {draft_id} готова: {msix.name}, SHA-256 {digest}.', file=out)
    print('Після згоди власника відправте її на сертифікацію:', file=out)
    selected = '' if config_path.resolve() == CONFIG.resolve() else f' --config "{config_path}"'
    print(f'  python scripts/submit_flight.py{selected} commit --submission {draft_id} --sha256 {digest[:12]}', file=out)
    return 0


def approved_upload(config: dict, submission_id: str, sha_prefix: str) -> dict:
    record = config.get('last_upload')
    if not isinstance(record, dict):
        raise Refused('Немає запису про завантаження: спершу виконайте upload.')
    if record.get('flight_id') != config['flight_id']:
        raise Refused(f'Останнє завантаження було в інший flight ({record.get("flight_id")}).')
    if submission_id != record.get('submission_id'):
        raise Refused(f'--submission {submission_id} не збігається з останнім завантаженням ({record.get("submission_id")}).')
    if len(sha_prefix) < MIN_SHA:
        raise Refused(f'--sha256 має містити щонайменше {MIN_SHA} знаків відбитка, який надрукував upload.')
    if not str(record.get('sha256', '')).startswith(sha_prefix.lower()):
        raise Refused('--sha256 не збігається з відбитком останнього завантаження: схвалено інший файл.')
    return record


def commit(cli, config_path: Path, submission_id: str, sha_prefix: str, out, *, sleep=time.sleep, interval: int = 30,
           limit: int = 1800) -> int:
    config = load_config(config_path)
    record = approved_upload(config, submission_id, sha_prefix)
    product, flight_id = config['product_id'], config['flight_id']
    draft_id = pending_id(checked_flight(cli, config))
    if draft_id is None:
        raise Refused('У flight-і чернетки немає: її вже відправлено або видалено.')
    if draft_id != submission_id:
        raise Refused(f'Чернетка flight-у тепер {draft_id}, а схвалено {submission_id}.')
    check_draft(cli_json(cli, ['flights', 'submission', 'get', product, flight_id]), draft_id, record['file_name'])
    run_cli(cli, ['flights', 'submission', 'publish', product, flight_id])
    print(f'Чернетку {draft_id} ({record["file_name"]}) відправлено, чекаю завершення відправки…', file=out)
    elapsed = 0
    while True:
        sleep(interval)
        elapsed += interval
        submission = cli_json(cli, ['flights', 'submission', 'get', product, flight_id])
        if submission.get('Id') != draft_id:
            print(f'CLI повернув подання {submission.get("Id")}, а відправлено {draft_id}.', file=out)
            return 1
        state = submission.get('Status')
        if state != 'CommitStarted':
            break
        if elapsed >= limit:
            print(f'Відправка не завершилась за {limit} с; стан CommitStarted. Перевірте пізніше командою status.', file=out)
            return 1
    print_details(submission, out)
    print(f'Стан подання: {state}', file=out)
    if state in ACCEPTED:
        print('Подання прийнято; далі сертифікація — стан показує команда status.', file=out)
        return 0
    return 1


def status(cli, config_path: Path, out) -> int:
    config = load_config(config_path)
    submission = cli_json(cli, ['flights', 'submission', 'get', config['product_id'], config['flight_id']])
    print(f'Подання {submission.get("Id")}: {submission.get("Status")}', file=out)
    for package in submission.get('FlightPackages') or []:
        print(f'{package.get("FileName")} {package.get("Version")} {package.get("Architecture")}', file=out)
    print_details(submission, out)
    for report in (submission.get('StatusDetails') or {}).get('CertificationReports') or []:
        print(redact(f'Звіт сертифікації {report.get("Date")}: {report.get("ReportUrl")}'), file=out)
    return 0


class LazyMsstore:
    """Finds the CLI on the first call, so that refusals that need no CLI do not depend on it."""

    def __init__(self):
        self.cli = None

    def run(self, args: list[str]) -> tuple[int, str, str]:
        if self.cli is None:
            self.cli = Msstore.find()
        return self.cli.run(args)


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', type=Path, default=CONFIG, help='налаштування (за замовчуванням store_flight.local.json)')
    commands = parser.add_subparsers(dest='command', required=True)
    upload_parser = commands.add_parser('upload', help='завантажити пакет у чернетку flight-у')
    source = upload_parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--msix', type=Path)
    source.add_argument('--run', help='ID запуску store-build з ідентичністю Partner Center')
    upload_parser.add_argument('--into', type=Path, help='тека для артефакту (за замовчуванням C:/work/obscura-acceptance/run-<ID>)')
    commit_parser = commands.add_parser('commit', help='відправити схвалену чернетку на сертифікацію')
    commit_parser.add_argument('--submission', required=True)
    commit_parser.add_argument('--sha256', required=True)
    commands.add_parser('status', help='стан останнього подання flight-у')
    commands.add_parser('create-flight', help='створити flight для груп із налаштувань і записати його ID')
    return parser.parse_args(argv)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # Ukrainian messages on a console whose code page cannot hold them.
        stream.reconfigure(encoding='utf-8')
    args = parse(sys.argv[1:] if argv is None else argv)
    cli = LazyMsstore()
    try:
        if args.command == 'upload':
            package = args.msix or fetch_run(Gh.find(), args.run, args.into or ACCEPTANCE / f'run-{args.run}')
            return upload(cli, args.config, package, sys.stdout)
        if args.command == 'create-flight':
            return create_flight(cli, args.config, sys.stdout)
        if args.command == 'commit':
            return commit(cli, args.config, args.submission, args.sha256, sys.stdout)
        return status(cli, args.config, sys.stdout)
    except Refused as refused:
        print(f'Відмова: {refused}', file=sys.stderr)
        return 1


class Gh:
    def __init__(self, executable: str):
        self.executable = executable

    @classmethod
    def find(cls) -> 'Gh':
        executable = os.environ.get('GH') or shutil.which('gh')
        if not executable:
            raise Refused('Не знайдено gh (GitHub CLI): він потрібен для --run.')
        return cls(executable)

    def run(self, args: list[str]) -> tuple[int, str, str]:
        try:
            done = subprocess.run([self.executable, *args], capture_output=True, text=True, encoding='utf-8',
                                  errors='replace', timeout=GH_TIMEOUT, cwd=ROOT)
        except subprocess.TimeoutExpired:
            raise Refused(f'gh {" ".join(args[:2])} не завершився за {GH_TIMEOUT} с.') from None
        except OSError as error:
            raise Refused(f'Не вдалося запустити gh: {error}') from None
        return done.returncode, done.stdout, done.stderr


def run_gh(gh, args: list[str]) -> str:
    code, stdout, stderr = gh.run(args)
    if code:
        raise Refused(f'gh {" ".join(args[:2])} завершився з кодом {code}:\n{redact(stderr.strip()[-500:])}')
    return stdout


def fetch_run(gh, run_id: str, into: Path) -> Path:
    into = into.resolve()
    if into.exists() and (not into.is_dir() or any(into.iterdir())):
        raise Refused(f'Тека {into} має бути порожньою або ще не існувати.')
    try:
        run = json.loads(run_gh(gh, ['run', 'view', run_id, '--json', 'workflowName,conclusion']))
    except ValueError:
        raise Refused('gh run view: несподівана відповідь замість JSON.') from None
    if run.get('workflowName') != 'store-build' or run.get('conclusion') != 'success':
        raise Refused(f'Запуск {run_id} — {run.get("workflowName")} зі станом {run.get("conclusion")}; '
                      'потрібен успішний store-build.')
    run_gh(gh, ['run', 'download', run_id, '-n', 'store-build-reports', '-D', str(into)])
    if (into / 'BUILD-FAILED.txt').exists():
        raise Refused(f'В артефакті запуску {run_id} є BUILD-FAILED.txt: збирання відмовило.')
    if not (into / 'BUILD-OK.json').is_file():
        raise Refused(f'В артефакті запуску {run_id} немає BUILD-OK.json.')
    packages = sorted(into.rglob('*.msix'))
    if len(packages) != 1:
        raise Refused(f'В артефакті запуску {run_id} пакетів .msix: {len(packages)}, потрібен рівно один.')
    return packages[0]


def create_flight(cli, config_path: Path, out) -> int:
    config = load_config(config_path)
    if config['flight_id']:
        raise Refused('У налаштуваннях уже є flight_id. Щоб створити новий flight, очистіть flight_id вручну: '
                      'помилку мережі не відрізнити від відсутнього flight-у, а дубль скрипт не прибере.')
    created = cli_json(cli, ['flights', 'create', config['product_id'], config['flight_name'], '--group-ids', *config['group_ids']])
    flight_id = created.get('FlightId')
    if not isinstance(flight_id, str) or not flight_id:
        raise Refused('несподівана відповідь CLI: flights create не повернув FlightId.')
    config['flight_id'] = flight_id
    save_config(config_path, config)
    print(f'Створено flight {config["flight_name"]}: {flight_id} (записано в {config_path.name}).', file=out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
