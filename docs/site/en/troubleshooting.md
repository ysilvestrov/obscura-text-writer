# Troubleshooting

## Launch

| What you see | What to do |
|---|---|
| PowerShell does not run `start.ps1` | Use the direct launch command from [Installation](install.md#launch). |
| The port is busy | Start with another port, for example `-Port 8770`. |
| "This data directory is already open by another worker" | Another server is already using this directory. Close its PowerShell window or choose another data directory. |
| The page behaves oddly after an update | Save your edits, restart the server and reload the tab. |

## Generation does not start

| What you see | What to do |
|---|---|
| Models are not set up yet, or you do not know where to start | Open **Set up models** in the top bar: the wizard sets up the key, the models and the budget. See [First run](first-run.md). |
| «The OpenRouter balance is empty or the key limit is used up» | Add credit to OpenRouter and press **Retry**. See [An empty balance](first-run.md#an-empty-balance). |
| «Default models not applied» | Press **Apply again** in the story settings. See [If the default models were not applied](first-run.md#if-the-default-models-were-not-applied). |
| Asks you to set an age rating | Set the rating in the story settings, **Writing** section. See [Age rating](content-rating.md). |
| Blocked because of character age | Add `Age:` to the card, remove the character from the scene cast, or change the scene rating. See [Character age](content-rating.md#character-age). |
| "Set an explicit story budget limit first" | Set the total limit in **Call budget**. See [Call budget](models.md#call-budget). |
| "No valid pricing" | Press **Update from catalog** or save manual pricing. |
| "Insufficient … budget" | Raise the total or the per-run limit. The reserve is conservative and counts the full response. |
| "Output limit exhausted… reasoning" | The model spent the whole response limit on reasoning. For OpenRouter turn **Reasoning** off or lower it in the role; for Venice use reasoning effort; for Anthropic and OpenAI, **Effort** or a larger response reserve ([Anthropic and OpenAI](models.md#anthropic-and-openai)); for a local model, thinking. See [Reasoning on OpenRouter](models.md#reasoning-on-openrouter). |
| "The Literary editor’s model spent the answer limit on reasoning…" | The run stopped so as not to pay for the same request again; the notes on the scenes already reviewed are kept. Click the message, turn **Reasoning** off or lower it, raise the answer limit or choose another model, save the role, go back to the story and press **Repeat interrupted stage**. The review goes on from the same scene. |
| Key or authentication error | Check the key in `.env` and restart the server. |
| The request does not fit the context | Shorten the materials, lower the response reserve or choose a model with a larger real context. Text is never silently cut. |

## While working

| What you see | What to do |
|---|---|
| The model refused | There is no automatic retry. Change the brief or the model and run the stage again. |
| The run card says “Retry after a failure: …” or “The retry after a pause failed too” | When a stage of a run fails (for example, the model returned an invalid answer), Obscura retries it by itself once per scene after 15 s; while it waits, the run card shows “Retry after a failure: stage, scene N”. A pause or a cancel during the wait does not use up the retry. Refusals of the model, the budget, the key and the settings, and the editing loop, are not retried. If the retry fails too, the run stops with “The retry after a pause failed too”: change the model or the settings and press **Repeat interrupted stage**; repeating a cloud call costs money. |
| A run was interrupted by a failure or a server shutdown | An unfinished run becomes interrupted. Continue it explicitly; repeating a cloud call may cost money. |
| A material is marked outdated | Its sources changed. Regenerate it. Or, unless you have the Microsoft Store edition (it does not have this button), in the version history press **Review and accept text** and then **Continue after accepted stage**. An accepted text counts as current although its sources changed, so compare the facts yourself. If a brief or prose is “Unchecked” and you are sure it matches, press **I checked it myself** in the “Scene consistency” panel below the scene text ([scene status](workspace.md#scene-status-valid-or-unchecked)). |
| A run is refused: “Memory is being carried” | After the previous scene gets a new memory, Obscura updates the memory of later scenes. A separate editing run in **Errors only** mode works even now; for other runs, wait for the carry to end (it shows as **Memory carry** in the run summary). If the carry stopped with a warning, create a new memory for the named scene or rebuild memory from it; if it is paused or was interrupted, resume or cancel it on the scene panel ([carry](memory.md#carrying-memory-to-later-scenes)). The **Repeat interrupted stage** button of the stopped run becomes available by itself as soon as the carry ends; if it takes longer than 2 minutes, switch the scene or reload the page. |
| The Copyeditor asks about the old memory: “The memory carry stopped at scene…” | There is no new memory for this scene yet. Agree if you are ready to check the facts that changed in earlier scenes yourself, or cancel and first create a new memory for the named scene. Edit from the last scene to the first ([editing while the carry is stopped](memory.md#editing-while-the-carry-is-stopped)). |
| “Data changed after memory approval; review it again” | While the consent dialog was open or the run was going, the texts or the memory of earlier scenes changed. Press the edit button again and review the new dialog. |
| “The draft is outdated, and a new one cannot be created…”, “…so the draft counts as outdated” or a refusal about a discrepancy | If the refusal asks you to approve a brief or prose, press **I checked it myself** in the named scene without changing the text. If it names a discrepancy, reread the named scene and press **No discrepancy**, or fix it. Otherwise create a new memory for the scene where the carry stopped, and then a new draft ([what to do with an outdated draft](memory.md#editing-while-the-carry-is-stopped)). |
| “The Continuity Reader could not check this link: The check input exceeds the Continuity Reader’s limit…” | The link’s input is larger than the Continuity Reader’s limit. Press **Open Continuity Reader settings**, raise the input limit and context or choose a model with a larger context, then press **Check with the Continuity Reader** again (in a stopped book validation, **Continue validation**). The token estimate is conservative, so the limit may trigger earlier than needed. Such a link cannot be approved. See [Continuity Reader](models.md#continuity-reader). |
| “The scene was changed during the check several times in a row” | Three times in a row the Continuity Reader gave a verdict for a scene that changed meanwhile. Finish your edits and press **Check with the Continuity Reader** again. |
| “The check plan has changed. Review it again” | Something changed between the preview and the start of the check: you approved a link or changed a text, or the Continuity Reader’s model or limits changed. Press **Review again** (for a scene, press **Check with the Continuity Reader** again) and agree to the new plan. |
| The **Check with the Continuity Reader** button says “Nothing for the Continuity Reader to check: resolve the links yourself” | Every remaining link waits for your decision or another action, not for the model: the Continuity Reader has already found a discrepancy in it, or the link cannot be checked without the previous scene’s memory. Reread the rows marked **!** in the “Scene consistency” panel and press **No discrepancy**, or fix the text on the stage tab; for rows marked **—**, take the action the row offers; if the scene check is stopped, then press **Continue** in the status row. |
| **Continue** in the status row is inactive with the hint “First decide the “…” link in the Scene consistency panel” | The stopped check would stop at this link again at once, without calling the model. Resolve it in the panel (**No discrepancy**, a fix of the text, or the action the row offers); when nothing is left to check, the button becomes **Finish the check**. |
| **Continue validation** is inactive with the hint “Resolve the link first” | The book validation waits for your decision on the link where it stopped. Reread the row with the discrepancy in the “Scene consistency” panel and press **No discrepancy** (for memory, **Keep the earlier memory** or **Create a new memory**) or change the text; then the button becomes active. If **Continue validation** is inactive with “The run line shows another run…”, wait for that run to end. |
| The check dialog says “No cost estimate: …” or shows no amount | A local model has no amount: the dialog says “No provider charge for these calls”. For a cloud model, save a current price: **Update from catalog** or a manual rate ([call budget](models.md#call-budget)). The second amount (“at most”) is an upper bound at the Continuity Reader’s full limits, so the real cost is usually much lower and close to the first (“about”). |
| The “The book is valid” item is inactive although some scenes are unfinished | The counter counts scenes that have at least one “Unchecked”, “Discrepancy” or “Unavailable” link, including a scene with only a brief whose brief is unchecked. If the item says “The book is valid”, there is nothing to check: a scene without a brief and prose has no links to check, so finish it yourself. |
| “Role is not configured: Continuity Reader” | An unsaved Continuity Reader uses the Copyeditor’s model: configure the **Copyeditor** or save the **Continuity Reader**’s own settings. |
| "Changed in another tab" | Your edits stay in the form. Refresh the data and repeat the action. |
| A cost "needs reconciliation" | After a failure the cost is unknown. Reconcile the amount in **Call history and reconciliation** once the run is over. |
| The text has «�» characters, such as «p��lm» | The provider lost a letter in transit; it cannot be recovered. The app does not save memory or classification with such words: run the stage again. Damaged Copyeditor edits are dropped and the rest are shown. In prose, a banner above the editor shows the count: **Next** selects the next one, fix the word by hand. On Venice these memory and edit stages show no live text: the screen says "Waiting for the full model answer". |
| **Facts** say “Partly checked” | The reason is named next to it. Build or confirm the scene memory; if the model gave no answer, run the check again. If the reason names the role settings, raise that limit; if it names bytes, higher limits do not help. See [Fact check](fact-check.md#the-facts-panel). |

## Export

| What you see | What to do |
|---|---|
| FB2 asks for an author or a genre | Fill them in on the publication card and press **Save card**. |
| The publication extras are required | Install them with the command from [Installation](install.md#installing-from-source). |
| Export asks for permission | Some scenes need review or have no prose. Allow an incomplete export or finish the scenes first. |

## Backups

Before an update or an experiment, make a backup as described in [Backup](install.md#backup). A restore creates a new directory and overwrites nothing. If a backup or restore was interrupted, do not use the incomplete directory: repeat the action from a verified copy into a new directory.
