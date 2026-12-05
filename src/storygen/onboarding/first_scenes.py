"""ONBOARDING (spec 2026-12-05 §5): the «first chapters» the wizard builds memory for before the rest of the book."""
FIRST_WORDS = 8000
FIRST_MIN = 1
FIRST_MAX = 10


def first_scenes(view) -> list[str]:
    """IDs of the active scenes in reading order, from the first, until their words reach FIRST_WORDS: at least FIRST_MIN,
    at most FIRST_MAX. A scene's words are its target words, which a manuscript import sets to the words of its prose."""
    scenes = sorted((s for s in view.list_scenes(view.story.id) if not s.trashed_at), key=lambda s: s.position)
    chosen, words = [], 0
    for scene in scenes[:FIRST_MAX]:
        if len(chosen) >= FIRST_MIN and words >= FIRST_WORDS:
            break
        chosen.append(scene.id)
        words += scene.target_words
    return chosen
