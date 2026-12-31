# Models, roles and budget

Four roles prepare a scene: the **Plotter** writes the outline and brief, the **Scribe** writes the draft and suggests the book synopsis, the **Copyeditor** suggests changes, and the **Archivist** records what happened. A fifth role, the **Continuity Reader**, writes nothing: on your request it checks that the scene’s brief, prose and memory match each other ([Continuity Reader](#continuity-reader)). Each role can have its own model.

![Model settings](../../images/site/en/settings-models-desktop.png)

## Role settings

Open the story settings → **Models** and choose a role. Enter the provider, API address, exact model ID, context, response reserve and input limit. **Get model list** shows the available IDs and known prices. The list stays until the page is reloaded and applies to every role with the same provider and address, so the price under the model remains after saving. Save the role with the **Save:** button carrying the role name; other roles' settings stay unchanged.

Providers:

- **Venice** and **OpenRouter** are cloud providers: they need a key, either in `.env` or in the "Provider key" block under the model field (see [Installation](install.md#provider-keys)), and a call budget. Models without the Uncensored mark need [consent](#consent-for-a-model-without-uncensored).
- **Anthropic** and **OpenAI** are cloud providers called directly with your key (`ANTHROPIC_API_KEY` or `OPENAI_API_KEY`) at the official address the form fills in. They need a budget and a [manual tariff](#call-budget): these providers publish no prices in their model lists. See [Anthropic and OpenAI](#anthropic-and-openai).
- **Local** is a server on your computer, such as LM Studio or Bionic; the default address is `http://localhost:1235/v1`. No key or budget is needed.
- **Codex CLI** uses your existing Codex sign-in; the text is sent to the Codex service.

The input limit in characters is a safeguard, not a token count. Before sending, the application estimates the tokens of the whole request and adds the response reserve; the sum must fit the context. Raising the numbers in the form does not increase the model's real context. Text is never silently cut: a request that does not fit is not sent.

When the Venice or OpenRouter model list reports the chosen model's maximum context or maximum response, the form does not let you save larger values: an explanation appears under the model and the field shows the allowed maximum. The server checks the same on save, including for the separate Scribe model, the classifier and the shared provider. If the list is unavailable or the model reports no bounds, saving is not blocked.

## Continuity Reader

The Continuity Reader checks the links of a scene when you press **Check with the Continuity Reader** in the “Scene consistency” panel ([checking a scene](workspace.md#checking-a-scene-with-the-continuity-reader)) or start [book validation](workspace.md#validating-the-book) from the story menu. It does not change any text. Until you save its form, it uses the **Copyeditor**’s provider and model, the **Plotter**’s limits and temperature 0.2; the Continuity Reader form reminds you with the note “Until the Continuity Reader is saved, it uses the Copyeditor’s model.” Once saved, the settings are its own, and changing the Copyeditor’s model no longer affects the Continuity Reader.

The Continuity Reader has three prompts. The role prompt checks the prose against the brief, and the prompts block also holds the **Brief check prompt** (the brief against the plan and the previous scene’s memory) and the **Memory check prompt** (the scene memory against its prose). An empty text brings back the standard prompt.

Consent for a model without Uncensored and the refusal mark are separate for the Continuity Reader: the Copyeditor’s consent for the same model does not carry over. The shared provider button changes the Continuity Reader’s model only once the Continuity Reader is saved; an unsaved Continuity Reader follows the Copyeditor’s model anyway. The Continuity Reader goes into a saved preset only when it is saved (such a preset has format version 3).

The Continuity Reader’s input limit has to fit the plan or brief, the previous scene’s memory, the prose, the character cards and the canon. If the input does not fit, that link is not checked and nothing is charged ([troubleshooting](troubleshooting.md#while-working)).

The Continuity Reader’s model also [extends the memory](fact-check.md#memory-supplement) and reviews doubtful pairs of the [fact check](fact-check.md); the Archivist’s model labels and compares the records for it. The own prompts of these roles do not apply there.

## A separate Scribe model for scenes 0-1

In the **Scribe** settings, the **Separate model for scenes rated 0-1** checkbox opens its own provider, API address, model, limits, temperature and timeout. The prompt and response mode stay shared with the main model. The variant is used when no axis of the scene's [rating](content-rating.md) (its own, or the story's when the scene has none) is 2; for level 2 scenes the main model writes. Generation cannot start until the story has a rating, so a scene without its own rating is always judged by the story's. The variant applies to the Draft and Rewrite stages.

The variant model has its own [consent](#consent-for-a-model-without-uncensored) and its own [refusal mark](#refusal-mark), like any other Scribe model. The pre-run check lists the variant model among the roles and counts its provider in the budget limit. Unchecking the box and saving returns every scene to the main model. The variant is part of [saved presets](#saved-presets) (such a preset uses format version 2), while the shared provider button changes only the main model. Limitations: the variant form does not check in advance that the reply reserve is smaller than the context (the server rejects the save), and the variant has no separate key field: on the same provider it uses the main model's key, on another provider that provider's default key name.

## Model list

Instead of a field with suggestions, the role form and the connection block show the provider's catalog. At the top is the chosen model: its ID, badges, context, price and a **Change** button. Below are a search box, filters and a sortable table; the footer "Showing N of M" tells you how many models the filters hide.

Badges come only from catalog fields, never from the model name:

- **Uncensored** — the provider explicitly marked the model as uncensored.
- **TEE**, **Private**, **Anonymous** — the Venice privacy level. "Privacy unknown" means the catalog did not report the field, as with OpenRouter.
- **JSON Schema** — the catalog says the model supports structured output by schema.
- **Retiring DD.MM.YYYY** — the provider announced it removes the model on that day. The chosen model's line shows the date and the replacement if the provider named one (Venice does, OpenRouter does not).

Filters: search by name or ID, **Uncensored only**, **Privacy** (default "Private and above"; you can choose "any" or "TEE only") and **JSON Schema**. For providers that do not report privacy (OpenRouter, local) the privacy filter is inactive and models are shown with "privacy unknown". A missing field always means "unknown", never "yes" or "no".

Venice lists all online models, including those without Uncensored, and they can be chosen. An ID that is not in the catalog can be typed manually; it is kept and marked "not in catalog".

### A model the provider is retiring

Obscura never changes the model by itself. A model marked "Retiring" can be chosen and saved, but saving the settings shows a warning with the date and the replacement instead of the usual message, and every run on that model adds the same warning to its status. Once the provider removes the model, a Venice run stops before any paid request with a message that the model is not in the catalog. Pick another model in the role settings beforehand.

### JSON Schema mode

If a role or connection uses the **JSON Schema** response mode, the JSON Schema filter is on and locked, and models the catalog marks as lacking schema support are visible but cannot be chosen. Models with unknown support (for example, all local ones) can be chosen and saved; a hint beside them says "JSON Schema support is unknown: check the model yourself." Changing the response mode rebuilds the list at once. If the already chosen model does not support JSON Schema, the form will not save, and the server also rejects such a save with an explanation: choose another model or the "JSON via prompt" mode. If the catalog is unavailable or support is unknown, saving is allowed. Before a call the app checks the model against the catalog only for Venice; for OpenRouter and local models check schema support yourself. In "JSON via prompt" mode the filter is ordinary and optional.

When you change the model and the catalog confirms it supports JSON Schema, the response mode switches to **JSON Schema** by itself. A model with unknown or missing support leaves the mode as it is. If you need "JSON via prompt", choose it after changing the model: that choice is saved. The separate model for level 0–1 scenes does not change the mode, because it answers in the main model's mode.

### Reasoning on OpenRouter

Some OpenRouter models (Qwen and GLM among them) "think" first and only then write the answer. The reasoning counts toward the role's output limit and is paid for. If the model spends the whole limit on it, there is no text, and the stage stops with an "Output limit exhausted" error.

A role with the OpenRouter provider has a **Reasoning** field in its form. Until you press **Get model list**, every choice is shown, though the model may not support each of them. Once the list is loaded, only the ones it accepts are left:

- **Model default** — Obscura sends nothing, and the model behaves as usual.
- **Off** — reasoning is turned off. Once the list is loaded, this choice is missing when the model's reasoning is mandatory.
- **minimal … max** — the reasoning level. Once the list is loaded, only the levels the model accepts are shown.

A chosen or saved value the model does not accept is marked "not supported by the model": pick another one. Reasoning that is off or lower leaves more of the limit for text, but it can affect the role's quality. The `setup-models` skill sets reasoning on its own only for the Copyeditor, and says so. The separate Scribe model for scenes 0-1 has no such field and runs with its model's default reasoning.

### Anthropic and OpenAI

Neither provider accepts a temperature for its current models, so for them the **Temperature** field is inactive and the value is not sent. The form has an **Effort** field instead:

- for **Anthropic**, `low` … `max`: how deeply the model reasons before answering; after **Get model list** the levels the model does not accept become inactive and marked "not supported by the model";
- for **OpenAI**, `none` … `max`: the reasoning level; not every model accepts every value, and then the provider returns an error.

**Model default** sends nothing. Reasoning counts against the response reserve and is billed: at a high Effort leave a larger reserve, or the stage stops with the "Output limit exhausted" error.

The Anthropic model list reports the context, the maximum response, JSON Schema support and the model's removal date; the form checks these limits as it does for Venice. The OpenAI list reports only the ID and the removal date, so the limits and schema support show as "unknown" there. If Anthropic refuses to answer because of the content, the application sets a [refusal mark](#refusal-mark) and calls no other model. For these providers [consent](#consent-for-a-model-without-uncensored) is asked for any model: their lists carry no Uncensored mark.

## Consent for a model without Uncensored

A cloud model (Venice, OpenRouter, Anthropic, OpenAI) that the provider has not marked as Uncensored may refuse explicit text. So when the request rating is above 0 on at least one axis, the application does not call such a model until you agree. The request rating is the highest level on each axis among the story rating and the scene of the stage; material of earlier scenes (memory, the end of the previous prose) does not raise it. Publication-suggestion and timeline-summary stages read several scenes, so their rating also counts those scenes. For a 0/0/0 story with one 2/0/0 scene, consent is needed only for that scene.

Under the chosen model in the role settings (and in the evaluation classification settings for the Copyeditor role) a warning with an "I agree…" checkbox appears. The checkbox acts at once, without the **Save:** button: "Consent saved…" appears under it, and the form stays "No changes". After you clear it, "Consent withdrawn." is shown. Consent belongs to the "role + model + API address" pair and applies in all stories; another role, model or address needs its own consent. Clearing the checkbox blocks calls again. Local models need no consent.

Without consent the stage stops with an explanation of which model, role and rating are involved, and no request is sent to the provider. For Venice the Uncensored state comes from the catalog, so the warning appears only after the model list is loaded.

## Refusal mark

If a model refused to write because of the content (the provider returned a content-policy refusal), the application remembers the rating at which it happened for that role and model. From then on calls with the same or a higher rating on every axis are blocked, and lower ones are not: after a refusal at 2/0/0 a 1/1/0 scene is allowed, a 2/1/0 scene is not. A red notice appears under the model with the refusal ratings and the buttons **Clear the mark** and **Choose another model**.

The application never switches the model by itself: you clear the mark yourself (for example after changing the prompt) or choose another model. A refusal the model expresses in plain text ("I can't write about this") is not recognized and leaves no mark.

## Call budget

For Venice, OpenRouter, Anthropic and OpenAI open the story settings → **Call budget**:

1. Set **Total story limit, USD** and press **Save limits**. Without it no cloud model receives a request.
2. Optionally set a default per-run limit; on the workspace page you can change it for the next run.
3. For pricing choose the provider and the exact model ID and press **Update from catalog**. This request carries none of your text; the tariff is valid for 24 hours, and when it has gone stale the run preview refreshes it from the catalog itself (it does not replace a manual tariff). The consent dialog shows two amounts: “About $X, at most $Y.” The first is what such a run usually costs: Obscura takes the size of the latest calls of this step on this model, and average values for a new model. It is an estimate, and a long scene may cost more. The second is the upper bound at the full limits of the role, usually much larger than the actual spending. When there is nothing to estimate from, you see only the bound. You can also save manual pricing with a source and an end date. Anthropic and OpenAI have no **Update from catalog** button: enter the input and output prices from the provider's official pricing page, a link to it as the source and the date the tariff is valid until. A manual tariff does not count caching discounts, so the estimate comes out slightly above the bill.

The limit is cumulative: restarts, the bin and new attempts do not reset it. To allow more spending, raise the total.

What the amounts mean:

- **Confirmed** — the provider reported the cost, or you reconciled it by hand.
- **Calculated from tokens** — the actual token count × the tariff. An estimate, not a bill.
- **Reserved** — the request is sent, the result is not recorded yet.
- **Needs reconciliation** — the cost is unknown after a failure or cancellation. The reserve stays until you reconcile the amount in **Call history and reconciliation**.

**Call history and reconciliation** shows where the money went. Each scene has a row: the number of calls, the repeated ones, those without a result, the estimated and the actual cost, and the amount not confirmed. Press the scene title to see its calls: stage, role, model, cost and result.

- **Estimated** — the actual tokens × the catalog price at the time of the call. **Ratio** shows how many times higher or lower the actual cost is. The app does not know why: the provider may have charged another rate or given a cache discount.
- **Repeated** — calls for the same stage of the same scene in a later run, or the same request after a failure. The passes of one editing run are not repeats.
- **No result** — failed, interrupted and cancelled calls. The provider may have charged for them too.
- **The whole book** — calls that do not belong to one scene, such as the character search.

**Copy table** puts all calls of the story on the clipboard; paste them into Excel or Google Sheets. The decimal separator follows the language of the app: if the amounts arrive as text, switch the language and copy again.

The reserve before a call is conservative: it counts the whole request and the full response limit. This is an internal control, not a guarantee of the provider's bill. Local models and Codex have no dollar price: the application shows usage, not an invented zero. Missing token data is shown as "No data", an explicit zero as 0. Enable **Request streaming usage (if supported)** only when the endpoint supports it.

## Built-in bundles

The [First run](first-run.md) wizard offers three built-in OpenRouter bundles: **Cheapest**, **Balanced** and **Best**. The wizard fills each role with the first model from its list that is in the OpenRouter catalog and is not being retired. It limits the role's limits to what the catalog says about the model. If the catalog confirms that the model supports JSON Schema, the role gets the **JSON Schema** response mode ([JSON Schema mode](#json-schema-mode)), otherwise «JSON via prompt». The chosen bundle is saved as an ordinary preset «OpenRouter — <name> (built-in, …)» in **Saved presets**: you can preview, change, export or delete it. New stories get this bundle and budget when they are created. A story that could not get the bundle shows a «Default models not applied» line with an **Apply again** button.

After you choose a bundle, the wizard offers **Apply to existing books too**. Only stories without roles and stories with an unchanged previous built-in bundle get it. Stories whose roles you set up by hand are skipped and named. The budget is added only to stories that have none yet, and the writing mode is not changed.

## Saved presets

The **Saved model presets** block stores the settings of the roles together with their prompts (the Continuity Reader’s only when it is saved), so you can apply them to another story.

1. Save all roles with the usual forms.
2. Expand **Save current settings or import a preset**, enter a name and press **Save preset**.
3. In another story choose the preset and version, press **Preview preset**, check the models and limits, and apply it. Unsaved form changes will be lost.

**Export JSON** and file import work without model calls. The JSON contains no keys, only environment variable names: on another computer add the key to `.env` separately. Do not put a key in a model name or a prompt.

Role settings and the writing profile can also be changed from a [chat client](mcp.md#settings-from-the-chat). When you return to an open settings page, it checks for changes from the chat or another tab by itself: without unsaved edits the page refreshes, and with edits it stays and says "Settings were changed elsewhere".

## Local models

A local model costs nothing, but large books need many calls and time. Tested profile for an 8 GB GPU: **Huihui-Qwen3.5-9B-abliterated Q4_K_M** with a 131072 context in Bionic, the **Plotter** role, address `http://localhost:1235/v1`, response reserve 12288, temperature 0.1, JSON Schema and **Disable thinking (reasoning_effort=none)** enabled. Other roles can keep using cloud models.

The context estimate is conservative. If an answer does not fit its reserve or a quotation is not found in the text, the stage stops and keeps the finished parts. Obscura retries a run stage that failed this way by itself once per scene: a later stage of the same scene gets no retry; the editing loop has no automatic retry ([while working](troubleshooting.md#while-working)).
