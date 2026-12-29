# Rewriting from memory

This mode helps you rewrite a scene's AI draft in your own words instead of editing it mechanically. At any moment you either read the original or write, never both at once. The result becomes your manual draft, which you can proofread with the Copyeditor as usual or accept as prose right away.

## Getting started

1. Open the scene and the **Draft** stage. The draft must be saved.
2. On the toolbar above the text, click the ghost icon (**Ghost Mode: rewrite from memory**), to the left of the main button. A full-screen mode opens. If the scene's draft is an outline, there is no such icon: the main **Ghost Mode** button opens the mode.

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

**Save as draft** becomes available once every block is written or explicitly skipped; skipped blocks need a confirmation. Saving creates a new manual draft; the AI draft stays in history unchanged. After saving, the scene switches to the Copyeditor mode **Errors only**: the Copyeditor fixes grammar, spelling and typography without rewriting your text, and shows the corrections for review. Then follow the usual path: run the Copyeditor or accept the draft as prose. If you want the Copyeditor to edit style too, switch the menu button next to editing to **Style and errors** (see [Workspace](workspace.md)). The batch runs **Whole scene** and **Run remaining scenes** still write a new draft over the rewrite, so run the stages one by one for such a scene.

Under such a version in the history you see statistics: blocks rewritten and skipped, the share of your text that matches the draft verbatim (by four-word fragments), the number of peeks and of blocked pastes. Nothing is sent to models or anywhere else.

## Unsaved rewriting

Until you save or cancel, the rewrite is kept in this browser: after closing the tab the tooltip of the ghost icon reads **Ghost Mode: continue rewriting**. In another browser or after clearing site data the unsaved text is gone. **Cancel rewriting** deletes it after you confirm with **Delete my text**.

If the draft changed after you started, the mode warns you: you keep rewriting the version you started from.

## Writing from an outline

Instead of a finished draft you can ask the Scribe for an **outline**, a step-by-step plan of the scene, and write the prose yourself in this mode.

1. On the **Brief** step, open the menu next to the main button and choose **Outline** instead of **Draft**. The choice is remembered for the scene in this browser.
2. Press the main button **Outline** (its tooltip reads **Save and write outline**). The Scribe writes short points (what happens, what to show) without ready-made sentences. The number of points depends on the target length of the scene: about 20 per 1000 words.
3. A draft with an outline carries the **Outline** badge, and the main button on the **Draft** step is **Ghost Mode** (**Open Ghost Mode**). An outline cannot be taken as prose or given to the Copyeditor.
4. In the mode every point of the outline is a block of its own, even a short one. Write the scene block by block as usual; the saved text becomes your draft.

If you pasted your own text into the outline and want to treat it as a draft, select this draft in the **History and alternative versions** list and press **This is already my text** (the button is there while the outline is the current draft of the scene): the outline mark is removed and the text becomes an ordinary author draft.

The Copyeditor only proofreads a scene written from an outline: it fixes errors and typography (quotes, dashes, apostrophes) without rewriting your text, even if another mode or a custom prompt is chosen in the settings. The corrections come for review.

The batch runs **Whole scene** and **Run remaining scenes** (in the **Additional actions and automatic mode** section) stop before a scene whose outline has not been rewritten yet, and a scene with your text goes straight to editing and memory: its brief and draft are not written again. If earlier scenes changed after you wrote the text, the run also stops: review the text and save it with changes or, if there is nothing to change, press **Review and accept text** in the **History and alternative versions** list (the Microsoft Store version does not have this button). Saving without changes does not clear the stop. The check before the run shows these stops and skips in advance.

## Text outside Obscura

You can rewrite any text the same way, not only a scene's draft, on the free [Ghost Rewrite](https://rewrite.obscurawriter.com/en/) page. Paste the text, rewrite it block by block and copy the result. No sign-up is needed, and the text stays in your browser. The page is not connected to Obscura: scene drafts do not get there, and the result does not return to the story by itself.

## Limitations

The mode is a discipline for the author, not a protection: the draft can be opened in another tab. The overlap share sees only verbatim matches, not close paraphrase.
