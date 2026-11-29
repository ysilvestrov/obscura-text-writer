import shutil
import subprocess
from pathlib import Path

import pytest


def test_review_bulk_select_toggle_and_punctuation():
    """REVIEW-BULK-SELECT-S01/S02: the shared panel's bulk buttons and the punctuation-only predicate."""
    node=shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run([node,str(root/'tests/web/js/review_bulk_select.mjs'),str(root)],capture_output=True,encoding='utf-8',errors='replace',timeout=15)
    assert result.returncode==0,result.stderr


def test_review_bulk_select_labels_in_both_locales():
    import json
    root=Path(__file__).resolve().parents[2]/'src/storygen/web/static'
    catalog=json.loads((root/'i18n.json').read_text(encoding='utf-8'))
    for key in ('rewrite.select_all','change_review.clear_all','change_review.select_typography','change_review.select_typography_hint'):
        for locale in ('uk','en'):
            assert catalog[locale][key].strip(),(locale,key)
