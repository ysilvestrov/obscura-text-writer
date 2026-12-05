"""ONBOARDING-BUNDLES (spec 2026-12-05 §3): the built-in OpenRouter bundles and their composition rules."""
import subprocess
import sys
from itertools import product
from pathlib import Path

from storygen.generation.extract_context import EXTRACT_MIN_OUTPUT_TOKENS
from storygen.onboarding.bundles import load_bundles

ROOT = Path(__file__).resolve().parents[2]


def test_file_loads():
    data = load_bundles()
    assert [bundle.id for bundle in data.bundles] == ['cheap', 'balanced', 'best']
    assert data.data_version >= 1
    for bundle in data.bundles:
        assert set(bundle.roles) == {'planner', 'writer', 'editor', 'memory'}
        assert bundle.name['uk'] and bundle.name['en'] and bundle.description['uk'] and bundle.description['en']


def test_every_role_has_two_candidates():
    for bundle in load_bundles().bundles:
        for role, candidates in bundle.roles.items():
            assert len(candidates) >= 2, (bundle.id, role)


def test_output_below_context():
    for bundle in load_bundles().bundles:
        for candidates in bundle.roles.values():
            for candidate in candidates:
                assert candidate.max_output_tokens < candidate.context_tokens, candidate.model


def test_memory_output_fits_extract():
    assert EXTRACT_MIN_OUTPUT_TOKENS == 24000
    for bundle in load_bundles().bundles:
        for candidate in bundle.roles['memory']:
            assert candidate.max_output_tokens >= EXTRACT_MIN_OUTPUT_TOKENS, (bundle.id, candidate.model)


def test_writer_editor_differ():
    for bundle in load_bundles().bundles:
        for writer, editor in product(bundle.roles['writer'], bundle.roles['editor']):
            assert writer.model != editor.model, (bundle.id, writer.model)


def test_no_glm_editor():
    for bundle in load_bundles().bundles:
        assert 'z-ai/glm-5.3-flash' not in {candidate.model for candidate in bundle.roles['editor']}


def test_skill_table_in_sync():
    result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'sync_setup_models_bundles.py'), '--check'],
                            capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
