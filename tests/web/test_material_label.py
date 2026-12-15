"""R20-WORKSPACE: the material label over the editor shows its whole text on hover and never shrinks to nothing."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / 'src/storygen/web/static'


@pytest.mark.req('R20-WORKSPACE')
def test_label_text_and_title_follow_one_render():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    result = subprocess.run([node, str(ROOT / 'tests/web/js/material_label.mjs'), str(ROOT)],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    assert result.returncode == 0, result.stderr


@pytest.mark.req('R20-WORKSPACE')
def test_only_material_label_module_writes_the_label():
    """A direct write to #current-kind would change the text without its tooltip."""
    writers = sorted(path.name for path in STATIC.glob('*.js') if '#current-kind' in path.read_text(encoding='utf-8'))
    assert writers == ['material-label.js']


@pytest.mark.req('R20-WORKSPACE')
def test_server_rendered_label_has_the_same_title():
    template = (ROOT / 'src/storygen/web/templates/story.html').read_text(encoding='utf-8')
    tag = re.search(r'<span class="material-label" id="current-kind"[^>]*>', template).group(0)
    assert """data-i18n-attrs='{"title": "m_9ecb77f7d846"}'""" in tag
