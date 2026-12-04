"""STYLIST-MODE: the scene's Stylist mode (spec docs/superpowers/specs/2026-12/2026-12-04-stylist-mode-design.md)."""
from typing import Literal

from ..domain import Scene, VersionRef

StylistMode = Literal['style', 'errors']


def stylist_mode_after(scene: Scene, new_head: VersionRef, restored_from: VersionRef | None = None) -> StylistMode:
    """The mode once `new_head` becomes the draft head: a Ghost Mode rewrite, or a Store-edition restore of one (a new
    manual draft that names it), turns errors-only on; nothing else changes the author's choice (§1)."""
    if new_head.ghost_rewrite is not None or (restored_from is not None and restored_from.ghost_rewrite is not None):
        return 'errors'
    return scene.stylist_mode


def effective_stylist_mode(scene: Scene) -> StylistMode:
    """An outline-mode scene is errors-only whatever the stored choice (SCENE-OUTLINE-S06, STYLIST-MODE-S04)."""
    return 'errors' if scene.outline_mode or scene.stylist_mode == 'errors' else 'style'
