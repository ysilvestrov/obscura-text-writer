"""Story and prose language (STORY-LANGUAGE, #32): one place for the effective language and the prompt registry."""
from importlib.resources import files
from typing import Literal

Language = Literal['uk', 'en']

BOTH = frozenset({'uk', 'en'})
UK_ONLY = frozenset({'uk'})

# '<name>_<version>' -> (package, file name stem, languages). Files are resources/<name>_<language>_<version>.txt.
PROMPTS: dict[str, tuple[str, str, frozenset]] = {
    'prepare_v1': ('storygen.generation', 'prepare', BOTH),
    'brief_v2': ('storygen.generation', 'brief', BOTH),
    'brief_v3': ('storygen.generation', 'brief', BOTH),
    'brief_v4': ('storygen.generation', 'brief', BOTH),  # CARD-PHRASING
    'writer_v1': ('storygen.generation', 'writer', BOTH),
    'writer_v2': ('storygen.generation', 'writer', BOTH),
    'writer_v3': ('storygen.generation', 'writer', BOTH),  # STORY-TIME-S08: no exact clock time
    'writer_v4': ('storygen.generation', 'writer', BOTH),  # CARD-PHRASING
    'outliner_v1': ('storygen.generation', 'outliner', BOTH),  # SCENE-OUTLINE
    'editor_v1': ('storygen.generation', 'editor', BOTH),
    'copyeditor_v1': ('storygen.generation', 'copyeditor', BOTH),
    'rewrite_editor_v1': ('storygen.generation', 'rewrite_editor', BOTH),
    'rewrite_editor_v2': ('storygen.generation', 'rewrite_editor', BOTH),  # SCENE-OUTLINE-S06: + typography
    'memory_delta_v5': ('storygen.generation', 'memory_delta', BOTH),
    # Unreachable since memory_mode is always evidence_delta; kept for default_prompt('memory') compatibility.
    'memory_v1': ('storygen.generation', 'memory', UK_ONLY),
    'audit_brief_v1': ('storygen.generation', 'audit_brief', BOTH),
    'audit_prose_v1': ('storygen.generation', 'audit_prose', BOTH),
    'audit_memory_v1': ('storygen.generation', 'audit_memory', BOTH),
    'literary_v1': ('storygen.generation', 'literary', BOTH),  # LITERARY-EDITOR
    'literary_v2': ('storygen.generation', 'literary', BOTH),
    'literary_book_v1': ('storygen.generation', 'literary_book', BOTH),  # LITERARY-EDITOR: the whole book at once
    'literary_book_v2': ('storygen.generation', 'literary_book', BOTH),
    'assisted_writer_v1': ('storygen.generation', 'assisted_writer', BOTH),
    'assisted_writer_v2': ('storygen.generation', 'assisted_writer', BOTH),  # CARD-PHRASING
    'publication_metadata_v1': ('storygen.generation', 'publication_metadata', BOTH),
    'publication_metadata_v2': ('storygen.generation', 'publication_metadata', BOTH),
    'character_extract_v1': ('storygen.generation', 'character_extract', BOTH),
    'character_extract_v2': ('storygen.generation', 'character_extract', BOTH),
    'character_places_v1': ('storygen.generation', 'character_places', BOTH),  # LOCATION-ENTRIES §5
    'timeline_summary_v1': ('storygen.generation', 'timeline_summary', BOTH),
    'memory_entities_v1': ('storygen.generation', 'memory_entities', BOTH),
    'place_setting_v1': ('storygen.generation', 'place_setting', BOTH),  # LOCATION-ENTRIES
    'place_compare_v1': ('storygen.generation', 'place_compare', BOTH),  # LOCATION-ENTRIES-S16
    'stable_facts_pass_v1': ('storygen.generation', 'stable_facts_pass', BOTH),  # MEMORY-FACTS
    'fact_tags_v1': ('storygen.generation', 'fact_tags', BOTH),  # FACT-CHECK
    'fact_canon_v1': ('storygen.generation', 'fact_canon', BOTH),  # FACT-CHECK
    'fact_arbiter_v2': ('storygen.generation', 'fact_arbiter', BOTH),  # FACT-CHECK
    'fact_judge_v1': ('storygen.generation', 'fact_judge', BOTH),  # FACT-CHECK
    # Calibrated on Ukrainian only (EVAL-002): English prose is not evaluated.
    'evaluator_v1': ('storygen.evaluation', 'evaluator', UK_ONLY),
}


def story_language(story) -> Language:
    return story.language


def prose_language(story, scene) -> Language:
    """The language prose of a scene is written in: the scene override, otherwise the story language."""
    return (scene.prose_language if scene is not None else None) or story.language


def load_prompt(key: str, language: Language) -> str:
    if key not in PROMPTS:
        raise ValueError(f'Unknown prompt {key}')
    package, name, languages = PROMPTS[key]
    if language not in languages:
        raise ValueError(f'Prompt {key} has no {language} version')
    version = key.rsplit('_', 1)[1]
    return files(package).joinpath('resources', f'{name}_{language}_{version}.txt').read_text(encoding='utf-8')
