# Memory

Once prose is accepted, the Archivist records what happened in the scene: facts, character states, open plot lines and the timeline. Every entry rests on a quotation from the prose. Later scenes receive this memory in the Plotter, Scribe and Copyeditor context.

## Viewing

Open a scene → **Memory**. The table shows the text of each entry, its category and the source scene. **Show evidence** opens the quotation from the prose. The source scene filter first shows entries of the current scene; choose another scene or **All scenes** to see inherited entries.

## What to pass forward

Clear **Share forward** next to entries you do not need and press **Save**. A choice made in scene 5 applies from scene 6, inherited facts included; the entry itself stays in the journal. In a later scene you can tick it again.

Only the entry in the memory block for the models is switched off, not the fact in your outline or prose. Finished texts are not rewritten automatically, but dependent materials of later scenes may become stale: review and accept them or generate them again.

## Protagonist core state

For the protagonist, memory keeps a core state: clothing, items carried, location, physical state and who they are with. The Scribe's memory block starts with these values. If the hero already wore something else earlier the same day (for example, undressed to swim), the clothing line also shows that value: "clothing: naked (earlier this day: dress, sandals)", so a hero dressing again does not get invented clothes. The same fields of the hero of another arc or of an earlier book of the series go into the request among the current states with a label: "Christine · company: George". When the prose shows it, the Archivist records where removed clothes were left. When a change of day is visible from the `Start:` (or `Початок:`) line of the scene outline (a calendar date such as `14.11.2025` or `2025-11-14`, with an hour after a comma or a space or without one, `day N`, or a mark made of a year, month and day in any order, negative ones included: `Start: Year 2, Day 14, 08:00`, `Start: Year -20`; `Start: unknown` means the moment is unknown), the model decides separately what carries over to the new day. The Plotter, the Scribe and a chat over MCP also get a "DAY CHANGED" note, and the standard prompts ask them not to contradict the core, to show a change of clothes or any other change explicitly, and not to carry yesterday's clothing over silently. The first scene of the hero in [a new book of a series](series.md#chronology) has the same note. Custom prompts do not get these rules, but they still see the note. If you change the day in the `Start:` line of the hero's previous scene, the brief and the draft of the next scene become out of date; your own manual texts do not.

You can check the model's core decisions in the panel above the table: **Accept**, **Keep previous** or **Write in…** your own value with or without a quotation. **Keep previous** is available only for versions produced by the Archivist. If the model closed a thread in a scene where none of its participants appear, a warning with their names is shown under the resolution: check that the resolution is really about these characters and not, say, their look-alikes with another card. Edits to outdated memory are rejected: regenerate this scene's memory first. **Apply** and **Cancel** change only the panel draft. **Confirm** without edits only marks the memory as checked, while **Confirm with edits (N)** creates a new memory version; memory of later scenes then becomes stale. An unsaved core draft is protected like unsaved text.

An author entry without a quotation is a truth of the world the reader has not seen yet. The Scribe gets it marked "unknown to the reader" and has to introduce it in the text as new.

## When memory does not fit

While the request fits the role limits, memory is passed in full. Otherwise the application selects the most important part and warns you: the protagonist core always in full, then recent protagonist states, open lines involving the scene participants, other participants' states, facts, records about the scene's place, old timeline events involving a scene participant (other than the protagonist) or taking place at the scene's place, the timeline of the last 20 scenes and "atmosphere". If even the core does not fit, the request is not sent.

The **Type** column guides the selection: **Auto**, **Core** (always shown) or **Atmosphere** (only within a small share). In the table the type is a compact icon button, and the “Entry type:” line above the table explains the icons. Click the button or press the down arrow to open the menu and pick a type. The choice is saved at once and applies to the whole story.

## Locations

The `Location:` line of a scene plan names where the scene happens: `Location: Lighthouse / lamp room`. Separate several places with a comma, a semicolon, `→` or the words "then", "later" and "and": `Location: Pier, then lighthouse`, `Location: Flat and engine room`. A slash nests one place in another, so `Lighthouse / lamp room` gives two cards, "Lighthouse" and "Lighthouse / lamp room". To keep "and" inside a name, put the name in quotes or brackets: `Hotel "Bed and Breakfast"`. A name with a comma, such as "Bar, where it smells of coffee", can be glued on the **Locations** page (see below). Older versions of Obscura did not split on "and". A plan saved in such a version is split the next time you save it, and you can merge the old combined card into a new one on the **Locations** page. Cards appear on their own when you save the plan; the same name (ignoring case and extra spaces) is the same card. For a book that is already written, the [character and place search in the prose](characters.md#character-and-place-search-in-the-prose) can propose the places of scenes without a `Location:` line; run it before building memory, because the Archivist marks records with the places the scene has at that time.

The Archivist marks records with the scene's places. When memory does not fit, a later scene in the same place, in a place that contains it or in one inside it gets those records, including the state of a character who is not in the scene. Records made before this change have no places.

![The Locations page with the tree of places and the card of the lighthouse](../../images/site/en/locations-desktop.png)

The cards are on the **Locations** page: open it with the map-pin button in the story header or with the **Story locations →** line at the bottom of the **Memory** tab of any scene. **← Return to scene** returns to the same scene. If you typed an entry and did not save it, Obscura asks before you leave the page. The page also has:

- **The tree of places** on the left: pick a place and its card opens on the right. The Back and Forward buttons of the browser switch places. **Decisions: N** means the card waits for you, and **not saved** that a typed entry is left in it. **Only those waiting for a decision** keeps only such places, and the search looks in names and entries.
- **Places of earlier books outside the plan.** In a book of a series Obscura hides inherited places that no scene leads to and this book added nothing about. **Show places of earlier books outside the plan** shows them in a group of their own; the search finds them while hidden too.
- **Possible duplicates** opens the list of look-alike places, such as the typo "Pier" / "Peir". Pairs where the description of one place does not reach the scenes of the other come first. Choose which name to keep and press **Merge**, or **These are different places** so that Obscura does not suggest the pair again.
- **Merge with another place…** merges a card with any other. Plan texts stay as they are; drafts of the scenes the merge affects become outdated. A merged card is named on the card it went into: **Split** undoes the merge.
- **Glue with…** appears on a card the parse cut off from its neighbour, such as "Bar" from the line `Location: Bar, where it smells of coffee`. Choose the phrase and confirm: in every scene of the story the phrase becomes one name at once, plan texts stay as they are, and drafts of the affected scenes become outdated. The former parts stay as cards without these scenes; if memory records were marked with such a part, merge it into the glued card with **Merge with another place…**. Glued phrases are listed under **Glued names**; **Unglue** splits the phrase again, and your merges stay, so bring a merged part back with **Split**.
- **Remove from «N. Title»** is offered only for a scene whose place the prose search proposed. After you confirm, the place is removed from the scene; material built with it (brief, memory) may become outdated, and your prose is not changed. A new search or a `Location:` line in the plan brings the place back. Change a place from a `Location:` line in the scene plan.

After you add, change or delete an entry, or merge, split, glue, unglue or remove a place, Obscura asks: “Locations changed: … Mark the dependent scenes as unchecked? Scenes: N.” Dependent scenes are the scenes with a brief whose shown entries of places or memory of nearby places changed. **Yes** makes the brief and prose of these scenes “Unchecked” until you approve or regenerate them; **No** changes nothing.

Nothing is merged without your decision. If the story was changed in another tab, saving is refused and the typed entry stays in the field. The memory table shows each record's places as "Locations: …" and the participants of a fact, thread or timeline event as "Participants: …" (the character names current in that scene). A record of a hero's constant field (clothing, carried, location, body, company) starts with the name and the field: "Anna · company: Borys". Search finds a record by a place name, by the name of a participant or hero, and by the field. Records added to memory after this update have participants; older records can get participants and locations by marking from the chat (MCP), and the result shows in the memory table as the "Participants" and "Locations" lines. Until they are marked, older records show no such lines.

### Place entries

An entry is a short note about the lasting setting of a place: the floor, walls, furniture, appliances, the view from the window. The Plotter and the Scribe see it (also through MCP) in the "Scene locations" section, as a line under the place name, so the model does not invent the setting anew. The Archivist sees entries only in a separate step after the scene memory, when it adds the lasting setting from the scene prose (see [Setting from the scene prose](#setting-from-the-scene-prose)). An entry of the place "House" also applies in places inside it, such as "House / Kitchen".

- **Aspect** is one of: layout, floor or ground, walls, ceiling, windows, doors, furniture, appliances, lighting, finish, smell and sound, general. The text is one line of up to 300 characters, up to 2000 for "general"; one card holds up to 200 entries.
- **Availability.** "From the beginning" applies in every scene of the place. "From scene N" applies from that scene on; the model is not shown it for earlier scenes.
- **Floor, walls and ceiling** have one current entry per place: a new "from scene N" entry of the same aspect replaces the old one from scene N (a renovation), while earlier scenes still see the old one. The page does not accept a second entry of these aspects with the same start: change the existing one instead. For the other aspects all available entries apply.
- **Scene in the trash.** If the scene an entry starts from is moved to the trash, the entry does not reach the request and the page marks it "scene in the trash". Pick another scene or delete the entry.
- **Request limit.** A scene request carries up to 2000 characters of entries. When there are more, Obscura removes them one at a time and the rest does not go to the model: first the "general" entries of wider places, then the "general" entries of the scene's own places, then the other entries of wider places, then the entries of the scene's places that may hold several, and last the floor, walls and ceiling of the scene's places; within each step from the end of the display order. The last line of the section says "…N more (Locations page)".
- **The page** groups the entries of a place by aspect. Under each one stands its source: "prose, “Title of the book”, scene 5. Morning, 26 Dec 2026" or "plan, scene 5" with a link and a quote, "file …", "from the book «…»" for one inherited from an earlier book, "written by you". If you accepted or edited an entry you did not write, the source stays: "you, from the prose of scene 5". For entries from older versions of Obscura the source is worked out from an equal text and marked "probably". A separate line says where the entry applies from: "applies from the start of the book" or "applies from scene N". **Edit** and **Delete** (after confirmation) are on every entry, also one of a merged card; if the entry stands in a "Contradiction" block, decide that first. An entry you change becomes the author's. An entry with the same aspect, text and start as another one of the card is refused: "This entry already exists". The description of a place from an older Obscura became a "general" entry; if it had several lines, the edit field shows it on one line, **Save** stays disabled until you change something, and the first save turns line breaks into spaces.
- **Contradictions.** If a `locations.md` file, the prose of a scene or the [place settings search](#searching-for-place-settings) brought a different text for the floor, walls or ceiling than the place already has, that aspect shows a "Contradiction" block with both texts, the source of each and a line that says which one applies now. Until you decide, the models see the existing entry; the exception is a pair whose older text is from a file or an earlier book and the newer one from the prose: there the prose applies from its scene, even if you chose the older text over another one before. If the scene of the new text is earlier than the existing entry, though, that scene itself sees no entry of this aspect until you decide. For furniture, appliances and the other aspects a contradiction is marked by the Archivist when it [compares the new entries](#comparing-the-setting), or by you: **Contradicts another…** next to an entry. Actions:
  - **Choose** — this entry applies in the whole book, from the earlier of the two starts. The other one stays on the card, muted: "not used: another one was chosen". The chosen one goes on applying even if you later rewrite the scene it came from.
  - **Merge the entries** — for a place where both are true: the lake has gravel and grass. A field opens with the two texts joined by "; ". Correct it if you need to and save: one entry of yours applies, up to 300 characters, and the two earlier texts stay as "not used: merged".
  - **Changed from scene N** — a renovation: the older text applies until scene N, the newer one from it. There is no such button when both texts apply from the same scene and, for the floor, walls and ceiling, when the new text is from a file or its scene was deleted.
  - **No contradiction** — both apply. The floor, walls and ceiling hold one entry at a time, so they have no such button.
  - **Change the choice** next to the entry that applies opens the block again: Obscura erases nothing, so you can go back on a decision at any time.
  - After an action Obscura asks about dependent scenes, as after editing an entry. If the contradiction was settled in another tab meanwhile, the page says "The story has changed" and shows the fresh state.
  - An undecided contradiction of the floor, walls or ceiling leaves the page on its own when you rewrite the passage it quotes: the quote is no longer in the prose or the plan of the scene. If another scene says the same text, the contradiction stays and shows that scene.
- **Merge disagreement.** When merged cards have different texts for the floor, walls or ceiling, the card shows the decision "…: the merged cards differ" with every text and the one the Scribe gets. While the disagreement lasts, a scene sees the target's own entry (or, without one, the earliest). **Both are right** opens a field with both texts: edit it into one line of up to 300 characters and save. **Keep the first** or **Keep the second** takes one of the texts, **Different places, split them** undoes the merge. The common text applies from the earliest scene of those texts. The entries of the merged cards stay stored and muted, so after **Split** each card has its earlier text again, unless you have changed the common one since. A new different entry on a merged card opens the decision again. A target entry whose scene is in the trash makes no disagreement.
- **Irreversible.** Once this version of Obscura has opened your library, an older version cannot open the data folder. The only way back is a [backup](install.md#backup).

#### Setting from the scene prose

After the memory of each scene with places, the Archivist adds the lasting setting from the prose of that scene to the cards in a separate short call: the floor, walls, furniture, appliances, the view from the window, but not things one can pick up, not states and not actions. It sees the scene prose and the places under the same wider place, with the entries that apply in this scene. There is nothing to confirm: new entries have the source "prose, scene N" with a quote, and you edit them on the **Locations** page like any other.

- **Where.** When an Obscura model builds the scene memory (in any story mode, also during the [book memory build](#building-the-book-memory)), the step runs on its own right after it, and the run preview counts its call for every scene with places. When the chat writes the scene memory, it is a separate task the chat gets after the scene memory ([MCP](mcp.md#place-setting-from-the-chat)); if the chat does not do it, the cards are not filled in. In the run progress the step is called **Place setting**.
- **When it does not run.** For a scene without places or without approved prose, for a flashback, in a world-bible story, and when the prose and places of the scene have not changed since the step last ran for it. A change of the scene prose or places runs it again. If a scene lost its places or became a flashback, Obscura removes what the step recorded from it before.
- **A detail that is already there** is not duplicated: the entry gets one more source, this scene with a quote. A new detail becomes a "from scene" entry of this scene. The quote is always verbatim from the scene prose; an item without such a quote is dropped.
- **Two areas in one scene.** If a scene is the first to describe the ground, walls or ceiling of a place and names two different ones ("gravel" by the water, "grass" further on), that is one entry "gravel; grass", not a conflict. If the two together would be over 300 characters, the second text becomes a conflict.
- **A part of the text.** When the entry already says "gravel; grass" and a scene says only "grass", that is a repeat, not a conflict. Texts with "not", "no", "without" or "except" are not compared this way. If the prose of the scene with the full text changed and only scenes with parts are left, the entry goes and those scenes wait to be recorded again.
- **A different text for the floor, walls or ceiling** is otherwise not added but becomes a conflict (see above), even if the model thinks it is the same. The same holds when a scene says "tiles", a later entry from memory says "linoleum", and nobody recorded a renovation: that is a conflict, and you add the renovation yourself, from the right scene. A later entry recorded by you or by a file is an explicit start, so the earlier scene gets an entry of its own without a conflict.
- **Running again.** When the scene prose or places change, and also when an entry the scene had a conflict with has gone, or, in a book from an older version, another scene of the same place stopped saying a conflicting text this scene may have repeated (so its fact must be checked again), Obscura first removes what it recorded from it before and then applies the new answer. An entry another scene also confirms stays; an entry with no source left goes, together with the conflicts on it. The same facts change nothing. Your entries stay, as do your decisions on contradictions while both texts are there. A scene whose conflict went this way does not run the step on its own: that happens the next time an Obscura model builds its memory, the chat goes through its task or you press [**Record the setting of scenes**](#recording-the-setting-of-scenes). Entries and conflicts you accepted from the [place settings search](#searching-for-place-settings) are not removed by running again.
- **A failed step** does not break the scene memory: the run goes on, and its summary shows a warning with the scene title. A card holds up to 200 entries; beyond that the step adds no new ones.
- **The scene changed its place.** When the plan moves a scene from "Flat" to "Office", everything Obscura recorded from it on the cards of the flat goes at once and at no cost, together with its conflicts. Your entries, entries from a file and those you accepted from the place settings search stay; a contradiction with a text that went goes with it. The new place waits until the scene is read again: press [**Record the setting of scenes**](#recording-the-setting-of-scenes). A move between rooms of one top place ("House / Living room" → "House / Kitchen") removes nothing by itself; the next run reads the scene again.
- **Limits.** The model may miss part of the setting or give a detail the wrong aspect (such as "a worn strip" as the floor), which makes a false conflict: press **Choose** next to the right entry.

#### Searching for place settings

For a book that is already written, the lasting setting can be gathered in one pass. On the **Locations** page, in the **Place settings in the prose and plans** section, press **Search for place settings**. The model of the "Archivist" role reads the prose and the plans of scenes (also scenes that have only a plan) and proposes entries with verbatim quotes. This search proposes no character cards.

- First comes a preview: how many scenes and groups will be read, the maximum number of calls, the usual price and the upper bound on the cost. Nothing starts without **Start**. While the search runs, you can pause, resume or cancel it, as the [character search](characters.md#character-and-place-search-in-the-prose).
- **Review the proposal** opens a ready proposal. Its window has the groups **Scene places** (for scenes without a `Location:` line), **New entries** and **The book differs from the card**. Under each row you read what will happen once you save. Next to an entry you see the scene it will apply from, and its quotes, marked "from the plan" when a quote comes from the plan.
- Entries only from a plan start unselected: a plan often mixes the lasting setting with passing details. An entry the prose confirms is selected.
- If the plan and the prose say different things about the floor, walls or ceiling, the prose becomes the entry and the plan a conflict with it. A conflict can be accepted only together with its entry.
- You can decide a conflict at once: **Replace from scene…**, **Replace everywhere**, **Both are right** (with a common text), **Leave as it is**. **Decide later** leaves the decision on the card of the place, **Do not save** writes nothing, and the next search may propose it again.
- If you untick an entry the search had selected, Obscura will not propose it again. Add it yourself if you change your mind.
- Texts that only name their aspect ("windows") or repeat a part of an existing entry stand in a collapsed list at the bottom and are not saved.
- **Save** writes what you selected with its source and quote. If the prose, plan or card changed after the search, the item is skipped, and the summary gives the reason. Running the step after memory again does not remove what you accepted.
- There is one proposal per book: a new character or place settings search makes an unaccepted proposal unacceptable. If the latest proposal comes from the character search, the **Locations** page links to **Characters**, and the other way round.
- **The search costs money** at the price of the "Archivist" model, although it is usually cents per book. A cloud model needs a story budget limit.

#### Recording the setting of scenes

Some scenes wait for their setting: the step after memory has not run for them yet or has to run again (for example after new prose). Then the **Locations** page has the button **Record the setting of scenes (N)**, where N is the number of such scenes.

- The button opens a preview: the scenes, the number of model calls and the cost. Nothing starts without **Start**. If the scenes changed in the meantime, Obscura shows a new preview.
- The run goes through the scenes one by one with the same step as after memory. A failure of one scene only adds a warning with its title; a provider or budget failure stops the run, and the scenes it did not record keep waiting, so the button offers them again.
- **Reading one scene again.** An entry or conflict that came from a scene now waiting is marked "waiting to be read again: scene N", and the card has the button **Read again: scene N**. It opens the same preview for that one scene. Entries added by you, a file or the place settings search have no such mark: reading the scene again does not change them.
- It works in any story mode: the step writes no prose. While the run is going there is no button; when all scenes are recorded, it disappears.

#### Comparing the setting

After the setting of a scene is recorded, the Archivist compares its new entries with those already in force in the place, in one more short call: from a file, an earlier book or another scene. What cannot be true at the same time ("a round table" and "a long narrow table") becomes a "Contradiction" block, and you decide. Additions and repeats are left alone. The run preview already counts this call.

Entries recorded earlier, and more than eight new ones in a scene, wait for a separate run. Then the **Locations** page has the button **Compare the setting (N)…**, where N is the number of such scenes.

- The preview shows the scenes, the number of calls and the cost. Nothing starts without **Start**. **The run costs money** at the price of the "Archivist" model.
- A compared pair is not asked about again until one of the two texts changes. Neither is a pair you have decided on.
- For the floor, walls and ceiling the model compares only conflicts of the prose with a text from a file or an earlier book: the others already show as a contradiction.
- The model can be wrong. **No contradiction** takes off a false mark, and you can mark a missed pair yourself with **Contradicts another…**. The floor, walls and ceiling have no such buttons: there press **Choose** next to the right entry.
- It works in any story mode. While this run or the recording of the setting is going there is no button; when nothing is left to compare, it disappears.

#### The locations.md file

Entries can be loaded from a file, like the outline and the characters: in the **Add materials** block (template **Locations (.md)**) or from the chat through [MCP](mcp.md). For each place write a second-level heading with a path separated by "/", as in the `Location:` line; the cards of all parts of the path are created on their own. Under the heading each line is one entry:

```
## House / Kitchen
walls: grey
furniture: a table and two chairs
The window opens onto the yard.
```

- The aspect is a key or a label in Ukrainian or English, case does not matter (`walls`, `Walls`, `стіни`). A line with an unknown prefix, a `###` line or any other line under a place becomes a "general" entry as a whole line; blank lines and an aspect without text are skipped.
- Entries from the file apply from the start of the story. Add a change of setting from a particular scene on the Locations page.
- Importing again does not duplicate entries with the same aspect and text. A file that adds nothing does not change the story and does not reach the journal.
- A different text for the floor, walls or ceiling, when the place already has an entry of that aspect, becomes a conflict (see above); the same text as in an already recorded conflict is a repeat.
- The whole file is refused: an empty `##` heading without a path or an entry longer than 300 characters (2000 for "general") with a line number; a card that would hold more than 200 entries with the card's name, without a line number.
- If the file changed entries that scenes with a brief see, after the import Obscura asks the same question as the Locations page: “Locations changed: … Mark the dependent scenes as unchecked? Scenes: N.” “Yes” marks these scenes “Unchecked”, “No” leaves them as they are. A repeated import without changes and a file that brought only conflicts ask nothing.

The file result shows "New location entries: N. Conflicts: N. Repeats skipped: N."

In the `Location:` line of the plan, separate places with a comma and nest a place with "/" from wider to narrower: `Location: House / Kitchen, Garden / Gazebo`. Write a place the same way every time: Obscura recognises the card and its entries by this path.

## Timeline summaries

A selected request includes timeline older than 20 scenes only through the scene participants (other than the protagonist) or the scene's place; the rest is left out. To keep the model aware of the rest of what happened earlier, create a summary in the **Timeline summaries** section of the memory panel. A block is a part of the book, or, in a book without parts, every 10 scenes (1–10, 11–20…). The **Create summary** button is highlighted once the first scene of the block leaves the timeline window. The summary is written by the Archivist role model: you see the model and the token estimate before the run, and the call is paid. You can correct the finished text with **Edit**.

A summary is used only when memory does not fit: it replaces all timeline entries of its block with one line. If the prose or memory of a scene in the block changes, or the block's scenes change, the summary is marked "stale" and is not sent until you rebuild it.

## Memory merge

In a book with [arcs](book-structure.md) each arc keeps its own memory. Where arcs come together — in a meeting scene, in the first scene of the next part, in the first scene of an arc after several arcs have ended, and at the end of the book — the memory has to be merged. What changed in one arc only carries over without questions, and so does the same result in both arcs. When the arcs changed the same record differently (say, Anna put on a jacket in one and a raincoat in the other), that is a conflict, and you decide it.

The **Memory merge** section in the memory tab of such a scene shows the arcs that meet and one row per conflict: the value of each arc and **Own value**. Choose a value in every row and press **Confirm merge**. If the book or the arc memory changed while you were choosing, the app warns you, reads the merge again and keeps your choice wherever the conflict is the same.

Until the merge is confirmed, writing this scene does not start: a run stops before it, and an **Open memory merge** button appears next to the run status. After confirming, press **Continue** — the run goes on from the same scene.

If the memory of one of the arcs changes later, the merge becomes out of date and has to be confirmed again; decisions for the same conflicts with the same values are filled in by themselves and marked as carried over. The end-of-book merge appears in the memory tab of the last scene: it does not stop writing, but the summary of the last part needs it.

## Flashbacks

A flashback scene tells about the past and does not move the present on. Mark it with the **Flashback** checkbox in the scene settings, with a `Flashback: yes` line in the outline, or with a mark in the time line: `Start: Year -20 (flashback)` (also `(спогад)`). When the mark sets the flashback, the checkbox is on and cannot be changed. The scene list shows “flashback” under the title of such a scene.

If the `Start:` line is filled in but the app cannot read it (for example, `day 2, 17;30` or `week 2`), “The scene time was not recognised” appears above the scene outline with that value and samples. Without a time the app does not see a change of day, so correct the line and save the outline, or write `unknown`. A new scene takes its “Start:” from the “End:” line of the previous one, so the note can appear in it at once.

The memory of a flashback only adds facts, up to six per scene: character states, open threads and the timeline do not change, so the next scene of the present sees the hero as before the flashback and gets the new facts. Saving flashback memory by hand that changes anything else is refused with “A flashback adds only facts”. A flashback neither gives a "DAY CHANGED" note nor breaks one: the scene after it compares its day with the scene before it.

In a story (no parts or arcs) the model writing a flashback gets no memory at all. In a book with arcs it gets the facts, threads and timeline without the hero's core state.

A scene of a book with arcs also sees **The past of other arcs**: facts from flashbacks of other arcs that stand above it in the text and describe the time before its arc starts. See [Parts and arcs](book-structure.md), “Flashbacks in a book with arcs”.

## Confirming earlier memory

If updating a scene's memory relies on an old journal of the previous scene, the application asks for confirmation. The dialog shows the memory scene, the number of new versions and of changed texts; **Cancel** does not start the model. Confirmation keeps the old sources and quotations; it does not verify the facts. If the sources change again, confirm again.

## Carrying memory to later scenes

The memory of each scene continues the memory of the previous one. When a scene gets a new memory — from the memory stage, a manual edit, a chat stage result or picking another version in the history — Obscura carries the records of later scenes over to the new memory on its own. The carry goes through the scenes in reading order, with no model and no cost; in the run summary it shows as **Memory carry**. The facts of later scenes do not change, so their briefs, prose and status stay as they were.

Until the carry reaches a scene, model runs for it are refused with the explanation “Memory is being carried”; you can still read and edit the text by hand. The exception is the Copyeditor in **Errors only** mode (and any targeted language edits or revision with change review): it does not need the memory, so a separate editing run works right away. Runs of a whole scene or of the rest of the story wait in any mode. If the application was closed during a carry, it continues on its own after the next launch.

The carry stops when a scene's records refer to a fact the new memory of the previous scene does not have. This happens almost every time the memory of an early scene is generated again: the model words the records differently, the new records get new labels, and the carry usually stops at the very next scene. Records that stay word for word the same in the new memory (the same text and the same quote from the prose) keep their labels even after the prose changes, so the carry does not stop on them. The run summary then shows a warning naming the scene, and its panel shows **The memory was not carried over** with **New memory for this scene only** and **New memory for this and the following scenes**. The new memory of that scene is built on the new memory of the previous one, and the carry continues, but it may stop again at the next scene. **New memory for this and the following scenes** has a model create their memory in one run; like other model runs, it shows the number of calls and asks for your consent. In a book you are still writing it covers the scenes in a row up to the first one without finished prose: the dialog names the scene numbers, the scene the run will stop before, and how many written scenes after it the run will not rebuild. The carry also stops before a scene that needs a memory merge: confirm the merge, and the carry continues from the scene after it.

If the carry was paused, ended with an error, or the application was closed while it was being cancelled, the panel of a scene it has not reached shows **The memory carry stopped** with **Resume carry** and **Cancel carry**. Resuming costs nothing. After a cancel, model runs for these scenes are available again, but their memory stays built on the old memory of the previous scene.

The scenes after the one where the carry failed wait too: their memory still relies on the old one. Their panel names the scene where the carry stopped and offers **New memory for that scene only** or **New memory for that and the following scenes**.

### Editing while the carry is stopped

You can edit the finished drafts of later scenes without waiting until you sort out the memory. A draft is not considered outdated only because the carry stopped.

First look at the scene panel. If it offers **Resume carry**, do that: resuming is free. Until then the full literary revision waits. **Cancel carry** ends the waiting too, but if the prose of earlier scenes changed, Obscura may still ask you to update the memory of the previous scene. Obscura asks about the old memory only when the carry could not apply the new memory to a scene: the panel then names that scene.

- **Errors only**, targeted language edits and revision with change review start as usual when you edit a scene on its own.
- **Full literary revision** reads the memory, and there is no new one yet. So Obscura asks whether to use the old one: the dialog names the scene where the carry stopped and says how many texts have changed since. If you agree, the Copyeditor may miss changes in earlier scenes, so check the facts yourself. **Cancel** starts nothing. If the texts or the memory of earlier scenes change after your consent, Obscura stops the run or asks again.

**Edit from the last scene to the first.** Accepted edits change the prose of a scene, and the drafts of later scenes written after it become outdated. If you go from the end, this does not happen.

If a draft is already outdated, look at what the refusal says:

- **The brief or the prose is unchecked.** Open the named scene and press **I checked it myself** in the “Scene consistency” panel if everything matches. Do not change the text and do not accept the prose as the author's: then the draft really becomes outdated. After that, go on editing; if the refusal names one more scene, do the same there.
- **The draft is outdated, and a new one cannot be created.** Create a new memory for the scene where the carry stopped, and once the carry reaches your scene, a new draft. There is a second way, but not in the Microsoft Store edition, which does not have this button. Open the old draft in the version history and press **Review and accept text** — after that you can edit it. Obscura then treats it as current although earlier scenes changed, so compare the facts yourself. If you change an earlier scene again later, the draft becomes outdated again.
- **A discrepancy was found.** The Continuity Reader thinks the brief or the prose of the named scene does not match something. Open the scene and reread it. If the Continuity Reader is wrong, press **No discrepancy** in the “Scene consistency” panel and go on editing. If it is right, fix the scene; the draft then really becomes outdated, and the advice above applies.

If you changed the prose but the facts stayed the same, press **Keep the earlier memory** in the panel below the text ([scene status](workspace.md#scene-status-valid-or-unchecked)). The next scene then does not ask for confirmation because of this prose change. A chat that works with Obscura can do the same with your consent (see [Chat clients (MCP)](mcp.md)): it compares the prose with the memory and keeps the memory instead of building a new one.

## What the model receives

Before building memory Obscura says in one line what exactly the Archivist's model receives, for example: "The model "provider / model" receives: the prose of 3 scenes (≈ 4200 words), character names and the memory of earlier scenes, the paths of the scene places." The line lists only the parts that really go into the request: the prose (how many scenes and roughly how many words), character names and the memory of earlier scenes, the paths of the scene [locations](#locations), series bible facts. You see it in the **Build memory** dialog and in the tooltip of the main button on the **Prose** tab. For a local provider the line adds: "Obscura sends the text only to an address on this computer; where the model server passes it next depends on that server."

## Building the book memory

When a book already has prose but no memory yet (for example after a [manuscript import](manuscript-import.md)), the memory of all scenes is built with one run. The **Build memory (scenes: N)** item in the **☰ Story actions** menu is visible when the book has scenes without valid memory and every scene from the first such scene to the end of the book has prose; N is the number of these scenes. In a book you are still writing the item is not shown: update a scene's memory in the workspace. Memory is not valid when there is none, when it was marked stale by a change it depends on (for example, the scene's prose), or when the scene's participants changed after it. Memory the scene panel shows as stale only because of a link check or changed inputs is not counted by this item. For such a scene the additional actions of the workspace have **Rebuild subsequent memory**: the run covers it and the following scenes to the end of the book or to the first scene without finished prose (scenes where nothing changed are not paid for again). **Update memory** builds the memory of that scene only. In the free version the item is not shown for a book with parts or a series book: there it is read-only.

The item opens a preview, and nothing starts until you press **Build**. The preview shows:

- how many scenes and Archivist calls there will be (including at most one automatic retry per scene after a failure: “up to N, including automatic retries after a failure: up to K”), from which scene, and which model;
- **About $X, at most $Y** for a cloud model with a known price: [the usual price and the upper bound](models.md#call-budget). For a local model it simply says "Cost unknown": it is not paid by a price list. For a cloud model without a price it says "Cost unknown" with the reason. This does not block the run. For the bound each scene is priced at the largest request and the longest answer the Archivist role allows, so the real price is usually much lower than the bound. If the model's price changed after the preview, Obscura starts nothing and shows a new preview;
- the scenes that do not fit the Archivist's limits, with links: the run will stop on them, because the text is not truncated. Split such a scene or raise the role limit;
- how many character cards there are, who the protagonist is and how many scenes get participants from the names in the prose (see [Importing a manuscript](manuscript-import.md#characters-before-memory)). Without cards the preview warns "No character cards: the memory will have no hero state" with links to **Characters**, **Import characters from Markdown** and **Find characters and places in the prose…** ([search by a model](characters.md#character-and-place-search-in-the-prose)); the run is still possible;
- in a series book that has not taken its start snapshot from the previous book although that book already has memory, an offer to press **Update from the previous book** first. Without it the memory will not take the previous book into account;
- if the previous memory awaits your confirmation, **Build** is unavailable with that reason and an **Open scene N** link: confirm the memory in the scene and come back to the build.

**Build** writes the participants of scenes with your prose (prose a model wrote is not changed and does not become stale) and starts an ordinary memory run: pause, resume and cancel are in the run row. The story budget and the run limit apply as for other runs. If the book, the cards or the Archivist's model changed between the preview and the press, Obscura starts nothing and shows a new preview: "The build plan has changed. Check the preview again." While another run is active, **Build** is unavailable. If a build of this book is already queued or running (for example in another tab or from a chat), Obscura does not start a second one and says: "A memory build of this story is already queued or running: wait for it or cancel it in the runs panel". A paused build does not block a new one. But a paused or interrupted build cannot be resumed while another one is running: Obscura says "Another memory build of this story is already queued or running: wait for it or cancel it before resuming this one". Closing the dialog before the run request is sent cancels the build; scene participants already written stay.

## Memory supplement

Lasting facts of the world that are not in the scene memory are stored by a separate pass, **Extend the memory**. In the table such records are marked as a supplement and have a **Remove** button. They do not help to write the next scenes: the [fact check](fact-check.md#memory-supplement) reads them.

## Advanced editing

**JSON for advanced editing** opens the memory journal as JSON with all quotation checks. Use it only when the table is not enough.

Stale memory is shown read-only: update it first. If memory changed in another tab, your choice stays in the form, and **Refresh table** lets you reread the current data explicitly.
