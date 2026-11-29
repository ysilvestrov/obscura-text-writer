# Rewriting from memory

This mode helps you rewrite a scene's AI draft in your own words instead of editing it mechanically. At any moment you either read the original or write, never both at once. The result becomes your manual draft, which you can proofread with the Redactor as usual or accept as prose right away.

## Getting started

1. Open the scene and the **Draft** stage. The draft must be saved.
2. Click **Rewrite from memory**. A full-screen mode opens.

You can also open the mode with a link from a [chat client](mcp.md). The link opens in a new tab and starts the mode for the scene's current draft, the same as the button. If the draft was changed after the chat gave the link, or the scene has an unfinished rewrite of an older draft, the mode does not open and the page explains why: continue or cancel the old rewrite with the button.

The draft is split into blocks of about two lines: a paragraph, with short paragraphs such as dialogue lines joined to the following ones. Scene separators (`***`) are carried into the result as they are, unless you remove them.

## Writing

- You see the current draft block. As soon as you start typing, it disappears and only your text remains.
- **Peek:** while you hold `Tab`, your text is hidden, the draft block is shown and typing is locked. For mouse and touch there is a **Peek (hold)** button.
- `Ctrl+Enter` or **Next** moves to the next block, **Back** to the previous one. On the last block `Ctrl+Enter` saves, like **Save as draft**.
- **Skip block** deliberately leaves a fragment out of the new draft; **Restore block** undoes that.
- On a scene separator, **Remove separator** leaves it out of the new draft and **Restore separator** undoes that.
- `Esc` moves the cursor out of the field, because `Tab` in the field is taken by the peek.
- Pasting is disabled, and the draft text cannot be selected or copied.

## Saving

**Save as draft** becomes available once every block is written or explicitly skipped; skipped blocks need a confirmation. Saving creates a new manual draft; the AI draft stays in history unchanged. Then follow the usual path: run the Redactor, which fixes spelling and punctuation without rewriting, or accept the draft as prose.

Under such a version in the history you see statistics: blocks rewritten and skipped, the share of your text that matches the draft verbatim (by four-word fragments), the number of peeks and of blocked pastes. Nothing is sent to models or anywhere else.

## Unsaved rewriting

Until you save or cancel, the rewrite is kept in this browser: after closing the tab the button reads **Continue rewriting**. In another browser or after clearing site data the unsaved text is gone. **Cancel rewriting** deletes it after you confirm with **Delete my text**.

If the draft changed after you started, the mode warns you: you keep rewriting the version you started from.

## Limitations

The mode is a discipline for the author, not a protection: the draft can be opened in another tab. The overlap share sees only verbatim matches, not close paraphrase.
