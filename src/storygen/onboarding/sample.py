"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 5): «У мене немає рукопису» imports a short original story shipped with
the app (uk and en, rating 0/0/0) through the ordinary manuscript import, so the wizard still ends with memory."""
from importlib import resources

from ..application.manuscript_import import apply_import, preview
from ..publication.manuscript_structure import ParseSettings

ZERO = {'sexual': 0, 'violence': 0, 'themes': 0}


def import_sample(repo, language: str) -> dict:
    """The answer of `apply_import` for the sample in `language`; a new book every call."""
    if language not in ('uk', 'en'):
        raise ValueError('Невідома мова зразка')
    name = f'sample_{language}.md'
    content = resources.files('storygen.onboarding').joinpath(f'resources/{name}').read_bytes()
    shown = preview(repo, content, name, ParseSettings())
    title = content.decode('utf-8').splitlines()[0].lstrip('# ').strip()
    body = {'fingerprint': shown.fingerprint, 'title': title, 'language': language, 'content_rating': ZERO,
            'scenes': [{'start': scene.start, 'title': scene.title} for scene in shown.scenes], 'parts': []}
    return apply_import(repo, shown.import_id, body)
