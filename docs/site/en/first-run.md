# First run

In a few steps, the **Set up models** wizard connects Obscura to OpenRouter, picks the models and the budget, takes your manuscript and builds the memory of its first chapters. You do not need to set up roles by hand. The wizard opens by itself when the library is empty. Later, the **Set up models** link in the top bar opens it.

You can close the wizard at any time: **Skip and go to the library**. After that the library no longer opens it by itself, and the **Set up models** link opens the wizard at the step where you stopped. The numbered step buttons at the top take you back to the steps you have already passed. Steps you have not reached yet are inactive; steps 6 and 7 open once the wizard has a book.

![The first step of the wizard: choosing the way, OpenRouter active, Claude and ChatGPT marked «soon»](../../images/site/en/welcome-way-desktop.png)

## The way

For now, only the **OpenRouter** way is available: one key opens models from different makers, and you pay from your OpenRouter balance. The Claude and ChatGPT subscriptions are marked «soon».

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

The wizard shows the characters it found, with the quote of their first mention, and the memory records. **Open the book** takes you to the workspace. **Process the rest** shows the price of the character search over the rest of the book and starts it. You review and accept the proposal on the characters page, and build the rest of the memory from the book menu, **Build memory**. If the search over the rest cannot start now, there is no button and the wizard says why. If the rest of the book will still need consent for the models or character ages, the wizard warns you in advance.

![The wizard result: a character with a quote, a memory record, «Open the book» and «Process the rest»](../../images/site/en/welcome-result-desktop.png)

## An empty balance

If the OpenRouter balance is empty or the key limit is used up, the run stops and the wizard says: «The OpenRouter balance is empty or the key limit is used up». Add credit through the link and press **Retry**: the run continues from where it stopped.

## If the default models were not applied

If a story could not get the models of the way (for example, the saved bundle is damaged), the story settings and the workspace show a line «Default models not applied» with the reason. **Apply again** tries again. A story with roles of its own is not changed by the retry.
