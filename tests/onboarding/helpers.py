"""Test helpers of the onboarding wizard."""
from storygen.onboarding.wizard import load_record, save_record


def dismiss_wizard(repo):
    """Mark the wizard closed, so an empty library shows the library, as before the wizard (Review Focus 1)."""
    record = load_record(repo)
    return save_record(repo, record.model_copy(update={'dismissed_at': '2026-12-05T00:00:00+00:00'}), record.revision)
