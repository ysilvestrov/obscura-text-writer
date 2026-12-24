"""LIBRARY-STATS: the «Статистика» section of the library block; behaviour in tests/web/js/library_stats.mjs."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from storygen.library import client

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / 'src/storygen/web/static'


@pytest.mark.req('LIBRARY-STATS')
@pytest.mark.parametrize('name', [
    'nothing_is_asked_until_the_section_opens', 'a_story_shows_totals_days_chapters_and_sources', 'the_library_shows_books',
    'a_late_answer_does_not_replace_a_newer_one', 'a_late_failure_does_not_cover_a_newer_answer',
    'a_failure_keeps_the_numbers_and_is_translated', 'an_empty_period_says_so', 'chart_days_start_with_the_counting',
    'labels_follow_the_rules_of_the_library', 'a_post_link_is_made_only_for_a_published_story',
])
def test_section(name):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    result = subprocess.run([node, str(ROOT / 'tests/web/js/library_stats.mjs'), str(ROOT), name], capture_output=True,
                            encoding='utf-8', errors='replace', timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.req('LIBRARY-STATS')
def test_texts_are_in_both_languages_and_all_used():
    texts = json.loads((STATIC / 'i18n.json').read_text(encoding='utf-8'))
    script = (STATIC / 'library-stats.js').read_text(encoding='utf-8')
    used = set(re.findall(r"'(library_stats\.[a-z_.]+)'", script)) | {'library_stats.server.unsupported'}
    for locale in ('uk', 'en'):
        assert {key for key in texts[locale] if key.startswith('library_stats.')} == used
    assert texts['uk']['library_stats.server.unsupported'] == client.NO_STATS
    assert 'innerHTML' not in script
