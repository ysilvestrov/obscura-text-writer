"""WAITLIST-001: the waitlist Worker. Node runs workers/waitlist/test once with the junit reporter; each
scenario test here checks that the Node tests named with its id passed. Without Node the tests fail, not skip."""
import re
import shutil
import sqlite3
import subprocess
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / 'workers' / 'waitlist'


@pytest.fixture(scope='module')
def node_results(tmp_path_factory):
    node = shutil.which('node')
    if node is None:
        pytest.fail('Node.js ≥ 22 потрібен для тестів Worker списку очікування')
    report = tmp_path_factory.mktemp('waitlist-node') / 'junit.xml'
    subprocess.run([node, '--test', '--test-reporter=junit', f'--test-reporter-destination={report}',
                    str(WORKER / 'test' / 'index.test.mjs')], cwd=ROOT, capture_output=True, timeout=120)
    assert report.exists(), 'Node не записав звіт junit'
    results = {}
    for case in ET.parse(report).getroot().iter('testcase'):
        results[case.get('name')] = not any(case.find(tag) is not None for tag in ('failure', 'error', 'skipped'))
    return results


def assert_scenario(results, prefix):
    names = [name for name in results if name.startswith(f'{prefix}:')]
    assert names, f'немає тестів Node для {prefix}'
    failed = [name for name in names if not results[name]]
    assert not failed, failed


def wrangler():
    return tomllib.loads((WORKER / 'wrangler.toml').read_text(encoding='utf-8'))


@pytest.mark.req('WAITLIST-001')
def test_s01_new_address_is_recorded(node_results):
    assert_scenario(node_results, 'S01')


@pytest.mark.req('WAITLIST-001')
def test_s02_repeat_address_changes_nothing(node_results):
    assert_scenario(node_results, 'S02')


@pytest.mark.req('WAITLIST-001')
def test_s03_invalid_form_skips_turnstile(node_results):
    assert_scenario(node_results, 'S03')


@pytest.mark.req('WAITLIST-001')
def test_s04_turnstile_refusal_writes_nothing(node_results):
    assert_scenario(node_results, 'S04')


@pytest.mark.req('WAITLIST-001')
def test_s05_foreign_requests_are_refused(node_results):
    assert_scenario(node_results, 'S05')


@pytest.mark.req('WAITLIST-001')
def test_s06_failure_logs_no_address(node_results):
    assert_scenario(node_results, 'S06')


@pytest.mark.req('WAITLIST-001')
def test_s09_old_rows_are_purged_daily(node_results):
    assert_scenario(node_results, 'S09')
    config = wrangler()
    assert config['triggers']['crons'] == ['17 3 * * *']
    assert config['vars']['RETENTION_MONTHS'] == '24'


@pytest.mark.req('WAITLIST-001')
def test_privacy_edition_matches_site():
    privacy = (ROOT / 'docs' / 'site' / 'uk' / 'privacy.md').read_text(encoding='utf-8')
    day, month, year = re.search(r'Редакція від (\d{2})\.(\d{2})\.(\d{4})', privacy).groups()
    assert wrangler()['vars']['PRIVACY_EDITIONS'] == f'2026-12-06,{year}-{month}-{day}'
    english = (ROOT / 'docs' / 'site' / 'en' / 'privacy.md').read_text(encoding='utf-8')
    assert re.search(r'Version of (\d{2})\.(\d{2})\.(\d{4})', english).groups() == (day, month, year)


@pytest.mark.req('WAITLIST-001')
def test_wrangler_config_keeps_no_secret():
    text = (WORKER / 'wrangler.toml').read_text(encoding='utf-8')
    assert not re.search(r'^\s*TURNSTILE_SECRET\s*=', text, re.MULTILINE)
    config = wrangler()
    assert config['vars']['ALLOWED_ORIGINS'] == 'https://obscurawriter.com'
    assert {'pattern': 'waitlist.obscurawriter.com', 'custom_domain': True} in config['routes']


@pytest.mark.req('WAITLIST-001')
def test_s11_variant_is_kept(node_results):
    assert_scenario(node_results, 'S11')


# The waitlist table as #119 created it, before the #408 migration.
OLD_WAITLIST = """CREATE TABLE waitlist (
  email TEXT PRIMARY KEY,
  lang TEXT NOT NULL CHECK (lang IN ('uk','en')),
  privacy_edition TEXT NOT NULL,
  created_at TEXT NOT NULL
);"""


def columns(db, table):
    return [(row[1], row[2], row[3]) for row in db.execute(f'PRAGMA table_info({table})')]


@pytest.mark.req('WAITLIST-001')
def test_schema_and_migration_agree():
    migration = (WORKER / 'migrations' / '2026-12-ab-test.sql').read_text(encoding='utf-8')
    old = sqlite3.connect(':memory:')
    old.executescript(OLD_WAITLIST)
    old.execute("INSERT INTO waitlist VALUES ('a@example.com', 'uk', '2026-11-16', '2026-11-20T10:00:00Z')")
    old.executescript(migration)
    assert old.execute('SELECT variant FROM waitlist').fetchall() == [(None,)]
    with pytest.raises(sqlite3.IntegrityError):
        old.execute("INSERT INTO waitlist VALUES ('b@example.com', 'uk', 'e', 't', 'mid')")
    with pytest.raises(sqlite3.OperationalError, match='duplicate column'):
        old.executescript(migration)
    fresh = sqlite3.connect(':memory:')
    fresh.executescript((WORKER / 'schema.sql').read_text(encoding='utf-8'))
    for table in ('waitlist', 'signup_counts'):
        assert columns(fresh, table) == columns(old, table)


@pytest.mark.req('WAITLIST-001')
def test_s12_signups_are_counted_by_source(node_results):
    assert_scenario(node_results, 'S12')
    assert wrangler()['vars']['SOURCES'] == 'fb,fb_group,reddit,reddit_hub,reddit_wwai,reddit_lounge,reddit_bookai,reddit_ads,discord,drukarnia,arkush,ukrwriter,youtube,store_app,store_trial,rewrite'


@pytest.mark.req('WAITLIST-001')
def test_s13_retry_keeps_source(node_results):
    assert_scenario(node_results, 'S13')


def worker_sql(name):
    """The SQL string constant `name` of the Worker, as production runs it."""
    source = (WORKER / 'src' / 'index.js').read_text(encoding='utf-8')
    return re.search(rf"^const {name} =\s*'([^']+)';", source, re.MULTILINE).group(1)


@pytest.mark.req('WAITLIST-001')
def test_s12_counter_sql_runs_on_sqlite():
    db = sqlite3.connect(':memory:')
    db.executescript((WORKER / 'schema.sql').read_text(encoding='utf-8'))
    insert, count = worker_sql('INSERT'), worker_sql('COUNT')
    for email in ('a@example.com', 'b@example.com', 'a@example.com'):
        added = db.execute(insert, (email, 'en', '2026-12-04', '2026-12-04T10:00:00Z', 'low')).rowcount
        if added == 1:  # the Worker counts only when the row was new (meta.changes === 1)
            db.execute(count, ('reddit', 'low', 'en'))
    assert db.execute('SELECT source, variant, lang, n FROM signup_counts').fetchall() == [('reddit', 'low', 'en', 2)]


@pytest.mark.req('WAITLIST-001')
def test_s22_site_opens_are_counted(node_results):
    assert_scenario(node_results, 'S22')


@pytest.mark.req('WAITLIST-001')
def test_s23_sent_forms_are_counted(node_results):
    assert_scenario(node_results, 'S23')


@pytest.mark.req('WAITLIST-001')
def test_s26_edition_comes_from_the_form(node_results):
    assert_scenario(node_results, 'S26')


@pytest.mark.req('WAITLIST-001')
def test_s22_s23_tables_and_counters_on_sqlite():
    migrated = sqlite3.connect(':memory:')
    migration = (WORKER / 'migrations' / '2027-01-visit-counts.sql').read_text(encoding='utf-8')
    migrated.executescript(migration)
    visit, submit = worker_sql('VISIT'), worker_sql('SUBMIT')
    for day in ('2027-01-05', '2027-01-05', '2027-01-06'):
        migrated.execute(visit, (day, 'paid', 'reddit_lounge', 'en'))
    for _ in range(2):
        migrated.execute(submit, ('captcha', 'reddit_lounge', 'en'))
    migrated.executescript(migration)  # a second run keeps the numbers
    assert migrated.execute('SELECT * FROM visit_counts ORDER BY day').fetchall() == [
        ('2027-01-05', 'paid', 'reddit_lounge', 'en', 2), ('2027-01-06', 'paid', 'reddit_lounge', 'en', 1)]
    assert migrated.execute('SELECT * FROM submit_counts').fetchall() == [('captcha', 'reddit_lounge', 'en', 2)]
    with pytest.raises(sqlite3.IntegrityError):
        migrated.execute(visit, ('2027-01-05', 'submit', 'none', 'en'))
    fresh = sqlite3.connect(':memory:')
    fresh.executescript((WORKER / 'schema.sql').read_text(encoding='utf-8'))
    for table in ('visit_counts', 'submit_counts'):
        assert columns(fresh, table) == columns(migrated, table)
