"""SCENE-OUTLINE-S06 (owner amendment 2026-12-01): errors-only also fixes typography — quotes, dashes, apostrophes, ellipses."""
from storygen.generation.prompts import default_prompt, role_prompt
from storygen.language import load_prompt
from storygen.providers.models import ProviderSettings, RoleSettings


def test_errors_only_prompt_fixes_typography():
    uk = default_prompt('rewrite_editor', 'uk')
    assert 'типограф' in uk and '«' in uk and '—' in uk and '’' in uk and '…' in uk
    en = default_prompt('rewrite_editor', 'en')
    assert 'typograph' in en.lower() and '“' in en and '—' in en and '’' in en and '…' in en


def test_diff_role_uses_the_typography_prompt():
    role = RoleSettings(provider=ProviderSettings(model='x'), edit_mode='diff')
    assert role_prompt('edit', role, 'uk') == default_prompt('rewrite_editor', 'uk')


def test_previous_errors_only_prompt_stays_for_replay():
    assert 'типограф' not in load_prompt('rewrite_editor_v1', 'uk')
