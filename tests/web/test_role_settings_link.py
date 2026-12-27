"""ROLE-SETTINGS-LINK-S01: role-setup diagnostics link to the role settings; the server texts stay equal to the catalog."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from storygen.generation import entities_context, extract_context, literary_output

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / 'src/storygen/web/static/i18n.json').read_text(encoding='utf8'))


def test_role_setup_diagnostics_render_as_role_settings_links():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node required')
    result = subprocess.run([node, str(Path(__file__).parent / 'js/role_settings_link.mjs')],
                            capture_output=True, encoding='utf8', timeout=15)
    assert result.returncode == 0, result.stderr


def test_server_role_setup_texts_match_the_linked_catalog_keys():
    uk = CATALOG['uk']
    assert uk['memory_entities.server.no_memory_role'] == entities_context.NO_MEMORY_ROLE
    assert uk['character_extract.server.no_memory_role'] == extract_context.NO_MEMORY_ROLE
    assert uk['literary.server.reasoning_limit'] == literary_output.REASONING_LIMIT
    sources = {
        'publication.configure_writer': 'src/storygen/generation/publication_metadata.py',
        'summaries.error.no_role': 'src/storygen/generation/timeline_summary.py',
        'classification.server.configure_profile': 'src/storygen/generation/edit_classification.py',
    }
    for key, path in sources.items():
        assert repr(uk[key]) in (ROOT / path).read_text(encoding='utf8'), key
