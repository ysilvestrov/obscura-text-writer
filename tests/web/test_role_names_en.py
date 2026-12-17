"""MODEL-001: English role names are understandable without a glossary (spec 2026-12-17-en-role-names)."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / 'src/storygen/web/static/i18n.json').read_text(encoding='utf-8'))['en']
RETIRED = re.compile(r'\b(dramaturg|belletrist|redactor|inspector)\b', re.IGNORECASE)

LABELS = {
    'm_38c94c25c4af': 'Plotter', 'm_1e464d8b93dd': 'Plotter',
    'm_75515c07207a': 'Scribe', 'm_496366aa31cf': 'Scribe',
    'm_65d42cf1679c': 'Copyeditor', 'm_15d82eb3de76': 'Copyeditor', 'm_19e99ed8f039': 'Copyeditor',
    'role.memory': 'Archivist', 'm_de7953232eda': 'Archivist',
    'm_2a1a4e4b0a6f': 'Continuity Reader', 'm_491497217576': 'Continuity Reader',
}


def test_role_labels_have_the_new_english_names():
    assert {key: CATALOG[key] for key in LABELS} == LABELS


def test_english_catalog_has_no_retired_role_names():
    assert [key for key, text in CATALOG.items() if RETIRED.search(text)] == []


def test_english_guide_has_no_retired_role_names():
    pages = sorted((ROOT / 'docs/site/en').glob('*.md'))
    assert [page.name for page in pages if RETIRED.search(page.read_text(encoding='utf-8'))] == []
