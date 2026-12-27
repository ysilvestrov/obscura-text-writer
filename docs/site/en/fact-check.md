# Fact check

The check looks for places where a scene contradicts what the book said earlier: hair colour, family ties, who was where and who knows what. It shows both statements with quotations, and you decide. The check does not change the prose, the memory or its supplements.

![The Facts panel with a finding: both statements, quotations, the score and the explanation](../../images/site/en/fact-check-desktop.png)

## What to expect

- In the measurement the check found about half of the errors. An empty list does not prove that there are no contradictions.
- It was measured on English prose with specific models, which the preview names. Another model may differ. For Ukrainian stories the check is **experimental**: the Ukrainian prompt is a translation and was not measured.
- The check compares [memory](memory.md) records, not all text with all text. What is not in the records it will not see.
- The hero's clothing, belongings, place, physical state and company are compared with the other records about the hero, but not with the previous value of the same field: that is a change, not a contradiction. Check again the scenes checked before the “Anna · clothing” label appeared: such records were mostly not compared then.
- It does not check style, plot logic or the brief: for the brief, the prose and the memory there is the [Continuity Reader](models.md#continuity-reader).

## Memory supplement

The ordinary memory keeps what the next scene needs, and many lasting facts of the world never get there. **Extend the memory** in the **☰ Story actions** menu reads the prose of the scenes with the [Continuity Reader](models.md#continuity-reader)'s model and stores such facts separately, with verbatim quotations.

- You see the supplement in the **Memory** table (marked as a supplement) and the fact check reads it. The models that write and edit the text do not receive it, and the scene memory does not become stale because of it.
- **Remove** turns off a fact you do not need, **Restore** turns it on again. A removed fact that a new pass words differently comes back as a new one.
- A fact is valid while its quotation is in the current prose. After edits the supplement of a scene may become older than the prose: extend it again.

The check also works without supplements, but warns that the result may be incomplete.

## Running

**Extend the memory** and **Check the facts** are in the **☰ Story actions** menu when some scene has finished prose. Choose the whole book or the open scene. Flashbacks and the book of the world are not checked.

The preview starts nothing. It shows how many scenes go into the run, the largest number of calls and the upper price bound, the role models, the warnings and the reason why the run is impossible. When the price is not known, the preview says so. Only **Start** starts the run. If the book or the settings have changed, you get a new preview.

Two roles do the check: the **Archivist** labels the facts, merges the names and looks for pairs, and the **Continuity Reader** reviews doubtful pairs against the text. Facts already labelled and unchanged scenes are not paid for again. Pause, resume and cancel are in the run row; the [story budget and the run limit](models.md#call-budget) apply.

The price bound counts input tokens by the size of the request. For text with many tokens per byte, the input of the largest request may cost up to 20% more than in the bound, in the supplement and in the check alike.

> **Irreversible.** After the first run an older version of Obscura cannot open the data folder. The only way back is a [backup](install.md#backup).

## The Facts panel

The **Facts** section on the right shows the state of the open scene:

| State | What it means |
|---|---|
| **Not checked** | The scene has not been checked yet. |
| **Partly checked** | Something was not read; the reason is named next to it. |
| **The scene changed after the check** | The records of the scene or of the book before it are different now; check the facts again. |
| **No contradictions found** | The check is complete and there is nothing to show. This is not proof. |

The reasons of a partial check: no valid memory, record quotes are gone from the prose, some records are not labelled, names are not merged, the model gave no answer, the request is too large, or too many facts for one scene.

A finding shows the statement of this scene, the statement of the book, their quotations, the source scene, the score and the explanation. “Not reviewed yet” means that the Continuity Reader has not looked at a doubtful pair. **Show in the text** selects the quotation in the prose. **Dismiss** moves the finding to the **Dismissed** section, from where you can **Return** it; this calls no model.

**Check again** repeats the check of a scene that has not changed and is paid for anew; there is no such repeat for the whole book. **Overview of the book** shows the state and the number of findings of every scene.

## Confidence threshold

The threshold is in the story settings, **Writing → Fact check** (1–99, 80 by default). A pair whose score is not below the threshold is shown at once; a pair below it is shown only if the Continuity Reader kept it or has not reviewed it yet. Lower means fewer misses, higher means fewer alarms. Changing the threshold calls no model.

## Series

From the earlier books of a series only the ordinary memory the book took at its start is seen; the check does not see the supplements of earlier books. Such records are labelled “earlier book of the series”, and their quotation cannot be shown in the text.

## What the provider receives

A cloud model receives only what the stage needs:

- the supplement — the prose of the scene, the valid memory before it, the facts stored earlier, the names from the story's character cards and the scene's locations;
- labelling, name merging and the search for pairs — the texts of the memory and supplement records, the names in them and the heroes' names from the character cards;
- the review of doubtful pairs — both records with their quotations and the heroes' names from the character cards, the explanation given by the search for pairs, the text of the scene and the source paragraphs.

A local model sends nothing.

## From a chat

A chat over [MCP](mcp.md) can show the preview, start the supplement or the check with your consent and read the findings. The chat cannot dismiss or return findings, remove facts, change the threshold or run “Check again”.
