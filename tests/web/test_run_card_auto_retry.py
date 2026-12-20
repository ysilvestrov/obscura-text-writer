"""RUN-AUTO-RETRY §4, §5 on the run card (`static/runs.js`, tests/web/js/runs_auto_retry.mjs): the quiet readiness poll
while the memory carry runs, and the line «Повтор після збою» while a run waits for its automatic retry; the consent texts
(`static/run-readiness.js`, tests/web/js/run_readiness_auto_retry.mjs). Without Node these fail rather than skip."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _card(scenario):
    result = subprocess.run([shutil.which('node') or 'node', str(ROOT / 'tests/web/js/runs_auto_retry.mjs'), scenario, str(ROOT)],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=30)
    assert (result.returncode, result.stdout.strip()) == (0, f'run card auto retry passed ({scenario})'), result.stderr


@pytest.mark.req('RUN-AUTO-RETRY')
def test_carry_poll_unlocks_the_repeat_without_a_scene_switch():_card('unlock')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_carry_poll_keeps_the_shown_refusal_until_its_answer():_card('keeps')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_a_failed_carry_tick_keeps_the_refusal_and_polls_on():_card('tick_error')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_blocked_carry_is_not_polled():_card('blocked')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_carry_poll_stops_after_forty_reads_per_stop():_card('cap')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_a_new_stop_of_the_same_run_restarts_the_carry_count():_card('elsewhere')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_a_new_active_run_cancels_the_carry_poll():_card('run_change')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_a_tick_answered_after_a_run_change_is_dropped():_card('stale')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_a_failed_loud_read_does_not_restart_the_carry_count():_card('refresh_error')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_a_failed_read_of_a_consent_flow_does_not_restart_the_carry_count():_card('held_error')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_the_consent_dialog_holds_the_carry_poll():_card('dialog')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_the_retry_wait_line_follows_the_server_and_the_events():_card('wait')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_the_retry_wait_line_of_prepare_has_no_scene_and_a_pause_hides_it():_card('wait_prepare')


@pytest.mark.req('RUN-AUTO-RETRY')
def test_consent_names_the_automatic_retries_in_both_languages():
    result = subprocess.run([shutil.which('node') or 'node', str(ROOT / 'tests/web/js/run_readiness_auto_retry.mjs')],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=30)
    assert (result.returncode, result.stdout.strip()) == (0, 'run readiness auto retry passed'), result.stderr
