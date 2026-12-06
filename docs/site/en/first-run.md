# First run

In a few steps, the **Set up models** wizard connects Obscura to OpenRouter or Claude Desktop, picks the writing mode, takes your manuscript and builds the memory of its first chapters. You do not need to set up roles by hand. The wizard opens by itself when the library is empty. Later, the **Set up models** link in the top bar opens it.

You can close the wizard at any time: **Skip and go to the library**. After that the library no longer opens it by itself, and the **Set up models** link opens the wizard at the step where you stopped. The numbered step buttons at the top take you back to the steps you have already passed. Steps you have not reached yet are inactive; steps 6 and 7 open once the wizard has a book.

## The way

There are two ways. **OpenRouter key**: one key opens models from different makers, and you pay from your OpenRouter balance; the steps of this way are described below. **Claude subscription**: Claude builds the characters and the memory in the Claude Desktop app on your subscription, with no key and no model bundle ([The Claude way](#the-claude-way)). **ChatGPT through Codex** is available for acceptance testing from source. The option is unavailable in the Microsoft Store build.

You can change the way at any time: the **1. Way** button at the top takes you back to the choice.

## The OpenRouter key

1. Create a key on the [OpenRouter keys page](https://openrouter.ai/settings/keys).
2. Add $5–10 of credit on the [credits page](https://openrouter.ai/settings/credits).
3. Paste the key into the field and press **Check**.

The check is free and calls no model. Obscura stores the key only after OpenRouter accepts it, so a key pasted by mistake never replaces a working one. The key is kept in the system password store. If the key is set in the `.env` file ([Provider keys](install.md#provider-keys)), the wizard takes it from there and does not offer to replace it.

![The key step: the steps with links to OpenRouter, the key field and the «Check» button](../../images/site/en/welcome-key-desktop.png)

## Bundle and budget

The wizard offers three model bundles for the four roles ([Models, roles and budget](models.md#built-in-bundles)):

- **Cheapest**: the lowest price, good for memory and first tries;
- **Balanced**: better prose at a moderate price;
- **Best**: the best prose; you pay mostly for the writer.

Each bundle shows an approximate price of 10,000 words at the current OpenRouter rates. The wizard takes the prices from the live OpenRouter catalog, so there is no screenshot of this step here. A bundle with no suitable model in the catalog is unavailable, and the wizard explains why.

The default budget is **$5** per story and **$1** per run. The run budget cannot be larger than the story budget. You can change both later in the story settings ([Call budget](models.md#call-budget)).

## Mode

**I write with AI**: the Obscura models write the texts. **I write myself**: you write the prose, and the models keep the memory and check consistency ([the «I write myself» mode](workspace.md#the-i-write-myself-mode)). After this step the wizard saves the way: new stories get this bundle, budget and mode right when they are created. If the library already has stories, the wizard offers **Apply to existing books too** and names the stories it will skip, with the reason.

## Manuscript and age rating

**Choose a manuscript (DOCX, Markdown, TXT)…** opens the same dialog as the library's [manuscript import](manuscript-import.md), with two differences: the age rating is required, and the parts of the book become plain chapters. **I have no manuscript** creates a short built-in sample story, so you can try everything without a text of your own.

![The manuscript step: «Choose a manuscript» and «I have no manuscript»](../../images/site/en/welcome-manuscript-desktop.png)

If the book has no scene to process, the wizard stays on this step and says why; pick another manuscript.

If the rating is above 0 and the bundle models have no Uncensored mark, the wizard lists these models and asks for your consent. Without consent, no memory is built. The consent holds for this role and model in all stories ([Consent for a model without Uncensored](models.md#consent-for-a-model-without-uncensored)).

## Characters and memory of the first chapters

The wizard works with the first chapters of the book, up to about 8,000 words. At each step it shows one action and two prices: the upper bound the run will not exceed, and the expected price from the word count. A sum below a cent reads «< $0.01». If the run cannot start now (for example, a role has no model), the wizard says why instead of the prices and the button. The prices in the screenshots are illustrative.

![The first chapters step: the list of chapters, the progress line and «Find characters» with two prices](../../images/site/en/welcome-first-desktop.png)

1. **Find characters**: Obscura reads the first chapters and proposes character cards, scene casts and places.
2. **Accept all**: everything in the proposal is marked; you can unmark what you do not need ([Character search](characters.md)).
3. **Age**: only when sexual content is above 0. For a character without an age, enter the age as a number or «adult». If a character is a minor, the wizard explains that scenes with them are not built at this rating and links to the scene: there you can remove them from the cast or lower the scene's rating ([Character age](content-rating.md#character-age)).
4. **Build memory**: the memory of the first chapters.

If a scene's cast has a character with no card, the wizard links to the scene's plan so you can remove them from the cast. After fixing the scenes in the workspace, press **Check again**.

If the character search stopped and cannot go on (it is finished or the prose has changed), the wizard offers **Start the search again** at the same price.

You can close the window in the middle of a step: runs already going are finished by Obscura itself, and next time the wizard shows the next action.

## Done

The wizard shows the characters it found, with the quote of their first mention, and the memory records. **Open the book** opens the prose of the first scene in the workspace. **Process the rest** shows the price of the character search over the rest of the book and starts it. You review and accept the proposal on the characters page, and build the rest of the memory from the book menu, **Build memory**. If the search over the rest cannot start now, there is no button and the wizard says why. If the rest of the book will still need consent for the models or character ages, the wizard warns you in advance.

![The wizard result: a character with a quote, a memory record, «Open the book» and «Process the rest»](../../images/site/en/welcome-result-desktop.png)

## The Claude way

This way has no key and no bundle steps: the wizard has the steps **Way, Claude Desktop, Mode, Manuscript, Memory, Result**. Claude does the tasks in Claude Desktop, and Obscura gives it the material, takes the answers and keeps the characters and the memory.

### Connecting Claude Desktop

You need the Claude Desktop app for Windows ([claude.ai/download](https://claude.ai/download)). Open it at least once after installing, so that it creates its settings file.

1. Press **Add Obscura to Claude Desktop**. The wizard shows which file Obscura was added to.
2. Restart Claude Desktop: **Restart Claude now** closes Claude completely: the open conversation with unsent text and the Claude Code sessions in the Claude app, so the wizard asks first. If Claude does not reopen by itself after the restart, open it from the Start menu. **I will restart it myself** explains how to quit Claude from its icon next to the clock.
3. In Claude Desktop, open Settings → Plugins: the connectors should include “obscura” marked “Local MCP server”. Then press **Next**. Obscura cannot see whether Claude has read the entry, so **Next** is always available.

If there is no settings file, the wizard offers a fallback: **Prepare the extension file** creates `obscura.mcpb`, which you drag into the Claude Desktop settings ([Chat clients (MCP)](mcp.md#connecting)).

Whether local apps work on the free Claude plan is not guaranteed. If Claude does not see Obscura, a paid Claude subscription or the OpenRouter way will help.

![The Claude Desktop step: instructions, «Add Obscura to Claude Desktop», the path of the settings file and the restart choice](../../images/site/en/welcome-claude-desktop.png)

### Mode and manuscript

The mode step has **Claude writes** (Claude drafts the scenes in a conversation with you) and **I write myself**. The manuscript and the age rating work as on the OpenRouter way, but there is no consent for models here. If the book has sexual content, the wizard warns: Claude may refuse to work with explicit content, and then the OpenRouter way will help. The import is not blocked by this.

### Characters and memory in Claude

Instead of model runs, the wizard opens Claude with the request ready. There are no prices on this way: the work goes on your subscription.

1. **Find the characters in Claude**: Obscura prepares the search over the first chapters and opens Claude. In Claude, press **Send**: the request is already typed.
2. While Claude works, the wizard shows «Claude is working» and the progress: the search groups, then the memory scenes. The step updates by itself.
3. You review and accept the proposed characters in the wizard, as on the OpenRouter way; the ages with sexual content work the same.
4. **Build the memory in Claude**: Claude builds the memory of the first chapters.

![The first chapters step on the Claude way: «Claude is working», the group progress, «Open Claude again» and «Switch to OpenRouter»](../../images/site/en/welcome-claude-first-desktop.png)

If Claude stopped at the subscription limit or refused, press **Open Claude again**: the work goes on from the same place. If Obscura did not accept Claude's answer three times in a row, the wizard explains that Claude gave no usable answer and suggests opening Claude again or switching to the OpenRouter way. **Switch to OpenRouter** takes you back to the choice of the way.

If Claude Desktop is not found, the wizard shows the request in a field with a **Copy** button: paste it into a new Claude conversation and send it. The work is already prepared by then.

A story in “Obscura writes” mode does not let Claude build the memory: the wizard says why and suggests changing the mode in the story settings.

At the **Done** step Claude works through the rest of the book the same way: **Find the characters of the rest in Claude**, review of the proposal on the characters page, the participants' ages if needed, then **Build the memory of the rest in Claude**.

## An empty balance

If the OpenRouter balance is empty or the key limit is used up, the run stops and the wizard says: «The OpenRouter balance is empty or the key limit is used up». Add credit through the link and press **Retry**: the run continues from where it stopped.

## If the default models were not applied

If a story could not get the models of the way (for example, the saved bundle is damaged), the story settings and the workspace show a line «Default models not applied» with the reason. **Apply again** tries again. A story with roles of its own is not changed by the retry.


## The Codex option

For an acceptance test from a source checkout, start Obscura with `OBSCURA_CODEX_ONBOARDING_PREVIEW=1`. Install the [ChatGPT app for Windows](https://chatgpt.com/download/), sign in and select local Codex. In the wizard, choose **ChatGPT through Codex** and **Save connection to profile**. Obscura saves the `obscura` entry and backs up the existing file before changing it. In Codex, reload the profile through **Settings → MCP servers → Restart** or restart the app, then check `/mcp`. For a different profile, use **Manual connection**. [Chat clients (MCP)](mcp.md)

Choose **Codex writes** or **I write myself**, then import a manuscript or open the sample. Run character search and memory building in turn. Codex opens a new chat with the prompt in the input field. Send it yourself and return to the wizard to follow progress and accept the cards. If the input is empty or the app did not open, select **Copy prompt** and paste the text in a local chat. Stop the previous Codex request before retrying. For a longer manuscript, the wizard offers to process the rest after the first chapters.

Codex processes task material under your account terms and limits. If you switch to OpenRouter, the wizard keeps your book. Configure that book’s memory role and limits separately, then return to the wizard and give consent if prompted.
