"""CONSISTENCY-FIX: the dialog of a fix and the comparison of a fixed brief with the current one."""
import pytest

from tests.web.test_fact_run_ui import run_node


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_dialog_of_a_fix():
    run_node('link_fix.mjs')


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_changes_of_a_fixed_brief():
    run_node('brief_changes.mjs')
