# Memory

Once prose is accepted, the Archivist records what happened in the scene: facts, character states, open plot lines and the timeline. Every entry rests on a quotation from the prose. Later scenes receive this memory in the Dramaturg, Belletrist and Redactor context.

## Viewing

Open a scene → **Memory**. The table shows the text of each entry, its category and the source scene. **Show evidence** opens the quotation from the prose. The source scene filter first shows entries of the current scene; choose another scene or **All scenes** to see inherited entries.

## What to pass forward

Clear **Share forward** next to entries you do not need and press **Save**. A choice made in scene 5 applies from scene 6, inherited facts included; the entry itself stays in the journal. In a later scene you can tick it again.

Only the entry in the memory block for the models is switched off, not the fact in your outline or prose. Finished texts are not rewritten automatically, but dependent materials of later scenes may become stale: review and accept them or generate them again.

## Protagonist core state

For the protagonist, memory keeps a core state: clothing, items carried, location, physical state and who they are with. The Belletrist's memory block starts with these values. If the hero already wore something else earlier the same day (for example, undressed to swim), the clothing line also shows that value: "clothing: naked (earlier this day: dress, sandals)", so a hero dressing again does not get invented clothes. When the prose shows it, the Archivist records where removed clothes were left. When a change of day is visible from the `Start:` (or `Початок:`) line of the scene outline (`D.M.Y, H:M`, `day N`, or a mark made of a year, month and day in any order, negative ones included: `Start: Year 2, Day 14, 08:00`, `Start: Year -20`; `Start: unknown` means the moment is unknown), the model decides separately what carries over to the new day. The Dramaturg, the Belletrist and a chat over MCP also get a "DAY CHANGED" note, and the standard prompts ask them not to contradict the core, to show a change of clothes or any other change explicitly, and not to carry yesterday's clothing over silently. Custom prompts do not get these rules, but they still see the note. If you change the day in the `Start:` line of the hero's previous scene, the brief and the draft of the next scene become out of date; your own manual texts do not.

You can check the model's core decisions in the panel above the table: **Accept**, **Keep previous** or **Write in…** your own value with or without a quotation. **Keep previous** is available only for versions produced by the Archivist. If the model closed a thread in a scene where none of its participants appear, a warning with their names is shown under the resolution: check that the resolution is really about these characters and not, say, their look-alikes with another card. Edits to outdated memory are rejected: regenerate this scene's memory first. **Apply** and **Cancel** change only the panel draft. **Confirm** without edits only marks the memory as checked, while **Confirm with edits (N)** creates a new memory version; memory of later scenes then becomes stale. An unsaved core draft is protected like unsaved text.

An author entry without a quotation is a truth of the world the reader has not seen yet. The Belletrist gets it marked "unknown to the reader" and has to introduce it in the text as new.

## When memory does not fit

While the request fits the role limits, memory is passed in full. Otherwise the application selects the most important part and warns you: the protagonist core always in full, then recent protagonist states, open lines involving the scene participants, other participants' states, facts, records about the scene's place, old timeline events involving a scene participant (other than the protagonist) or taking place at the scene's place, the timeline of the last 20 scenes and "atmosphere". If even the core does not fit, the request is not sent.

The **Type** column guides the selection: **Auto**, **Core** (always shown) or **Atmosphere** (only within a small share). In the table the type is a compact icon button, and the “Entry type:” line above the table explains the icons. Click the button or press the down arrow to open the menu and pick a type. The choice is saved at once and applies to the whole story.

## Locations

The `Location:` line of a scene plan names where the scene happens: `Location: Lighthouse / lamp room`. Separate several places with a comma, a semicolon, `→` or the words "then", "later" and "and": `Location: Pier, then lighthouse`, `Location: Flat and engine room`. A slash nests one place in another, so `Lighthouse / lamp room` gives two cards, "Lighthouse" and "Lighthouse / lamp room". To keep "and" inside a name, put the name in quotes or brackets: `Hotel "Bed and Breakfast"`. A name with a comma, such as "Bar, where it smells of coffee", can be glued on the **Locations** page (see below). Older versions of Obscura did not split on "and". A plan saved in such a version is split the next time you save it, and you can merge the old combined card into a new one on the **Locations** page. Cards appear on their own when you save the plan; the same name (ignoring case and extra spaces) is the same card. For a book that is already written, the [character and place search in the prose](characters.md#character-and-place-search-in-the-prose) can propose the places of scenes without a `Location:` line; run it before building memory, because the Archivist marks records with the places the scene has at that time.

The Archivist marks records with the scene's places. When memory does not fit, a later scene in the same place, in a place that contains it or in one inside it gets those records, including the state of a character who is not in the scene. Records made before this change have no places.

![The «Locations» page with a similar-name suggestion and a place description](../../images/site/en/locations-desktop.png)

The cards are on the **Locations** page: open it with the map-pin button in the story header or with the **Story locations →** line at the bottom of the **Memory** tab of any scene. **← Return to scene** returns to the same scene. If you typed a description and did not save it, Obscura asks before you leave the page:

- **Location description** is optional text of up to 2000 characters. The Dramaturg and the Belletrist see it (also through MCP); the Archivist does not. Changing it makes the drafts of scenes in that place and the places inside it outdated.
- **Similar names** suggests possible duplicates, such as the typo "Pier" / "Peir". **Merge** makes the later card part of the first one; **Not alike** hides the suggestion for good.
- **Merge into…** merges a card with any other. Plan texts stay as they are; drafts of the scenes the merge affects become outdated. **Split** undoes the merge.
- **Glue with…** appears on a card the parse cut off from its neighbour, such as "Bar" from the line `Location: Bar, where it smells of coffee`. Choose the phrase and confirm: in every scene of the story the phrase becomes one name at once, plan texts stay as they are, and drafts of the affected scenes become outdated. The former parts stay as cards without these scenes; if memory records were marked with such a part, merge it into the glued card with **Merge into…**. Glued phrases are listed under **Glued names**; **Unglue** splits the phrase again, and your merges stay, so bring a merged part back with **Split**.
- **Remove from «N. Title»** is offered only for a scene whose place the prose search proposed. After you confirm, the place is removed from the scene; material built with it (brief, memory) may become outdated, and your prose is not changed. A new search or a `Location:` line in the plan brings the place back. Change a place from a `Location:` line in the scene plan.

After you save a description, merge, split, glue, unglue or remove a place, Obscura asks: “Locations changed: … Mark the dependent scenes as unchecked? Scenes: N.” Dependent scenes are the scenes with a brief whose shown places or memory of nearby places changed. **Yes** makes the brief and prose of these scenes “Unchecked” until you approve or regenerate them; **No** changes nothing.

Nothing is merged without your decision. If the story was changed in another tab, saving is refused and the typed description stays in the field. The memory table shows each record's places as "Locations: …" and the participants of a fact, thread or timeline event as "Participants: …" (the character names current in that scene). Search finds a record by a place name and by a participant's name. Records added to memory after this update have participants; older records can get participants and locations by marking from the chat (MCP), and the result shows in the memory table as the "Participants" and "Locations" lines. Until they are marked, older records show no such lines.

### Place details

A place detail is a memory record about a place's setting (objects, furniture, light, the state of doors) that Obscura passes on to later scenes in the same place. It goes into the brief, the draft, the edit and the rewrite as an "in memory: …" line under the place description in the "Scene locations" section, not in the memory section, so it is not repeated.

Under the description of an unmerged card on the **Locations** page there is a **What memory knows** block with the memory records of this place, newest first (timeline events and the character core are not in it). Records marked **Place detail** are the ones that fit the guidance:

- A state with no characters and this place becomes a detail by itself. A fact, thread or character state becomes one only after **Mark as place detail**. A timeline event and a character's clothing and looks cannot be marked.
- **Remove from guidance** hides the record at this place only; in the memory table the same button hides it at all places. The record stays in memory and in the memory of later scenes, so the model may still use it. The row gets the **Removed from guidance** mark, and **Return to guidance** undoes it. If a record was removed both in the memory table and on this card, you need to return it twice: the first click undoes the removal in the table, the second the one on the card. For a record the automatic rule does not pick up (an ordinary fact, for example), the button on the card does both steps at once and returns the record to guidance.
- **Move to description** appends the record's text to the place description as a new line and removes it from the guidance (the **Moved to description** mark), so it is not duplicated. While the description is unsaved, the button is disabled. If memory later changes the record, the old text stays in the description and the record shows as **Removed from guidance**: remove the old line from the description yourself if needed.
- The "Place detail" mark on the page only says that a record fits. Whether it reaches a particular scene depends on **Share forward**, on whether the character is in the scene, and on the limits: up to 12 details per place and 2000 characters per scene, newest first. The rest stays in the memory section, and in the request to the model a "…N more" line stands under the place. The Locations page itself shows up to 100 records and a "…N more records" line.
- The memory table has the same button in the record's row. It is disabled for a record that no scene's memory holds as current (the reason is in the tooltip), which happens for a thread opened and closed in the same scene. A state removed in a later scene and a thread closed in a later scene stay on the page and in the table of the earlier scene and can be marked. The requests of later scenes no longer contain such records, so the mark has no effect on them, but **Move to description** for such a record appends outdated text to the description, which later scenes then receive: check that the record is still current.

Every mark change makes the current drafts of scenes in that place outdated, and Obscura warns about it. If a mark is changed while a stage is running, its result does not become current: run the stage again. The Archivist writes a setting as a state with no characters and a change as an update of the same record, but it may write it as a fact instead: then mark it by hand.

Limits and compatibility:

- If a card with a removed detail was merged, the detail may reappear under the separated card after a split.
- When a scene's memory is rebuilt, the model may word a record differently, and the old mark no longer applies to it: a hidden detail returns to the guidance and moved text appears a second time. After a rebuild, check the **Locations** page.
- An older Obscura cannot open a book that has marks or new versions of scenes in places. You can go back to an older version only from a backup.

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

The memory of a flashback only adds facts, up to six per scene: character states, open threads and the timeline do not change, so the next scene of the present sees the hero as before the flashback and gets the new facts. Saving flashback memory by hand that changes anything else is refused with “A flashback adds only facts”. A flashback neither gives a "DAY CHANGED" note nor breaks one: the scene after it compares its day with the scene before it.

In a story (no parts or arcs) the model writing a flashback gets no memory at all. In a book with arcs it gets the facts, threads and timeline without the hero's core state.

A scene of a book with arcs also sees **The past of other arcs**: facts from flashbacks of other arcs that stand above it in the text and describe the time before its arc starts. See [Parts and arcs](book-structure.md), “Flashbacks in a book with arcs”.

## Confirming earlier memory

If updating a scene's memory relies on an old journal of the previous scene, the application asks for confirmation. The dialog shows the memory scene, the number of new versions and of changed texts; **Cancel** does not start the model. Confirmation keeps the old sources and quotations; it does not verify the facts. If the sources change again, confirm again.

## Carrying memory to later scenes

The memory of each scene continues the memory of the previous one. When a scene gets a new memory — from the memory stage, a manual edit, a chat stage result or picking another version in the history — Obscura carries the records of later scenes over to the new memory on its own. The carry goes through the scenes in reading order, with no model and no cost; in the run summary it shows as **Memory carry**. The facts of later scenes do not change, so their briefs, prose and status stay as they were.

Until the carry reaches a scene, model runs for it are refused with the explanation “Memory is being carried”; you can still read and edit the text by hand. If the application was closed during a carry, it continues on its own after the next launch.

The carry stops when a scene's records refer to a fact the new memory of the previous scene does not have. This happens almost every time the memory of an early scene is generated again: the model words the records differently, the new records get new labels, and the carry usually stops at the very next scene. Records that stay word for word the same in the new memory (the same text and the same quote from the prose) keep their labels even after the prose changes, so the carry does not stop on them. The run summary then shows a warning naming the scene, and its panel shows **The memory was not carried over** with **Create a new memory** and **Rebuild memory**. The new memory of that scene is built on the new memory of the previous one, and the carry continues, but it may stop again at the next scene. **Rebuild memory** has a model create the memory of this scene and of all later scenes in one run; like other model runs, it shows the number of calls and asks for your consent. The carry also stops before a scene that needs a memory merge: confirm the merge, and the carry continues from the scene after it.

If the carry was paused, ended with an error, or the application was closed while it was being cancelled, the panel of a scene it has not reached shows **The memory carry stopped** with **Resume carry** and **Cancel carry**. Resuming costs nothing. After a cancel, model runs for these scenes are available again, but their memory stays built on the old memory of the previous scene.

The scenes after the one where the carry failed wait too: their memory still relies on the old one. Their panel names the scene where the carry stopped and offers **Create a new memory** or **Rebuild memory** for it.

If you changed the prose but the facts stayed the same, press **Keep the earlier memory** in the panel below the text ([scene status](workspace.md#scene-status-valid-or-unchecked)). The next scene then does not ask for confirmation because of this prose change. A chat that works with Obscura can do the same with your consent (see [Chat clients (MCP)](mcp.md)): it compares the prose with the memory and keeps the memory instead of building a new one.

## What the model receives

Before building memory Obscura says in one line what exactly the Archivist's model receives, for example: "The model "provider / model" receives: the prose of 3 scenes (≈ 4200 words), character names and the memory of earlier scenes, the paths of the scene places." The line lists only the parts that really go into the request: the prose (how many scenes and roughly how many words), character names and the memory of earlier scenes, the paths of the scene [locations](#locations), series bible facts. You see it in the **Build memory** dialog and in the tooltip of the main button on the **Prose** tab. For a local provider the line adds: "Obscura sends the text only to an address on this computer; where the model server passes it next depends on that server."

## Building the book memory

When a book already has prose but no memory yet (for example after a [manuscript import](manuscript-import.md)), the memory of all scenes is built with one run. The **Build memory (scenes: N)** item in the **☰ Story actions** menu is visible when the book has scenes without valid memory and every scene from the first such scene to the end of the book has prose; N is the number of these scenes. In a book you are still writing the item is not shown: update a scene's memory in the workspace. Memory is not valid when there is none, when it was marked stale by a change it depends on (for example, the scene's prose), or when the scene's participants changed after it. Memory the scene panel shows as stale only because of a link check or changed inputs is not counted by this item. For such a scene the workspace has **Rebuild memory**: the run covers it and every later scene to the end of the book (scenes where nothing changed are not paid for again). **Update memory** builds the memory of that scene only. In the free version the item is not shown for a book with parts or a series book: there it is read-only.

The item opens a preview, and nothing starts until you press **Build**. The preview shows:

- how many scenes and Archivist calls there will be, from which scene, and which model;
- **Cost: up to $X (upper bound)** for a cloud model with a known price. For a local model it simply says "Cost unknown": it is not paid by a price list. For a cloud model without a price it says "Cost unknown" with the reason. This does not block the run. Each scene is priced at the largest request and the longest answer the Archivist role allows, so the real price is usually much lower. If the model's price changed after the preview, Obscura starts nothing and shows a new preview;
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
