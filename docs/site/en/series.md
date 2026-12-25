# Book series

A series joins several books. The next book starts where the previous one ended: the heroes’ memory and the character cards pass into it as a **snapshot**. It is a copy taken at one moment, not a live link: after that the book lives its own life.

Series are available in the paid build of Obscura and when running from source, like [parts and arcs](book-structure.md). The Microsoft Store build has only one [trial series](paid.md#trial-in-the-microsoft-store-build): see [below](#in-a-build-without-series).

## Adding a book to a series

Books of a series stay ordinary stories in the story list. There are three ways to add a book to a series.

**Outline preamble.** When you [import an outline](imports.md), lines before the first scene set the series:

```text
Series: Sea saga
Number: 2
Start: Year 2 after the first book, anchor 1

## Scene 1: Return
The captain returns to the harbour.
```

- `Series:` — the series title. If there is no such series, Obscura creates it and tells you so.
- `Number:` — the book’s number in the series by release.
- `Start:` — an optional line for the chronology axis (see [below](#chronology)).
- These lines do not go into the outline.
- If the number is already taken by another book of the series or the lines are not recognised, the outline is imported without the series, and Obscura explains why.

**Book settings.** On the story settings page, in the writing section, the **Series** panel has the fields “Series” (an existing series or “New series…”), “Number in the series” and “Start”. To leave the series, choose “— no series —”.

**The “New book in the series” button.** On the series screen it creates a book with the next free number and opens it.

## Series screen

The **Series** link is on the library page. On the series screen:

- on the left — the books by release: number, title, snapshot state, the “Open” button;
- on the right — the same books on the chronology axis, with the books off the axis below it;
- at the top — renaming the series, “New book in the series” and “Delete series”.

Only a series without books can be deleted, including books in the trash. A book in the trash stays in the series, keeps its number and is shown marked “in the trash”.

Under the title of a series book in the workspace you see the series title and number. The link leads to the series screen.

**In the library** the books of a series stand together in one group headed «Series «…»»: the world bible first, then the books by number. The series with the newest book comes first, and the books of no series close the list as «No series». Every book card shows «Series «…», book N». A book in the trash leaves the group. The group heading leads to the series screen.

## Snapshot of the previous book

The snapshot is taken by itself when a book enters a series with number 2 or higher and the previous book is already **finished**: its last scene has current memory (or the book-end merge of the arcs is usable).

- **Memory.** The first scenes of the book continue the memory of the end of the previous book. On the memory panel these entries are marked “Previous book of the series”.
- **Cards.** The book gets a copy of the previous book’s character cards with the same heroes. Details from the previous book are labelled “From book N, as of its beginning” and cannot be edited. Add your own details below them or press **Replace** beside a field: a field with the same name (“Relationships: …”, “Age: …”) replaces the old one in every request, and “Relationships: —” removes it. After you save, a replaced field is struck through. Under the card there is a list, **What has happened since**: the memory records of the earlier books about this hero, for reading only. “Other name” and “Knows” add to the old ones. Age does not change by itself: if years have passed, add the new one. If the book already has a card with the same name that is a different character, the snapshot is not taken by itself, and the book shows a warning. “Update from the previous book” then names those cards: rename them in the book and update again.
- **Locations.** The book gets a copy of the previous book’s [locations](memory.md#locations): nested and merged places and the setting they had after the last scene. In the new book this setting holds from the start. When a scene is set in a familiar place, Obscura picks for it what happened there in the previous book.
- **Same names.** A place with the same name as in the previous book is the same place. If its walls, floor or ceiling differ, a conflict appears on the Locations page. Give different places (two different “Elevators”) different names before the book enters the series.
- The previous book is the nearest book of the series with a smaller number that is not in the trash.

If the previous book is not finished yet, there is no snapshot, and the book shows “the previous book has no summary yet”.

## Warnings and updates

Finishing or editing the previous book **does not change** the next one by itself. The book and the series screen only show a warning:

- “⚠ book N has changed” — the memory of the end of the previous book, its cards or the previous book itself changed after the snapshot;
- “⚠ “Start” or the book numbers have changed since the snapshot” — this book’s requests still count time by the old chronology;
- “The snapshot has no calendar…” — the snapshot was taken before Obscura began to count the time between books; update it once;
- “the previous book is finished — possible inconsistency” — the book started without a snapshot, and the previous book is now finished.

Next to it is the **Update from the previous book** button. It is available for an up-to-date snapshot too: changes to the previous book’s locations give no warning, so update the snapshot yourself after them. Before acting, Obscura warns you:

- the briefs and drafts of this book’s first scenes will become stale and their prose unchecked, because the memory the book starts from has changed;
- new cards of the previous book are added;
- unaccepted drafts of later scenes become stale too if their places receive setting or memory from the previous book;
- details copied from the previous book follow its cards, and yours stay. If the cards change, the briefs and unaccepted drafts of the whole book become stale;
- cards copied by an older version of Obscura are split into the inherited part and your edits. Until then, a field you add does not replace the old one in them; the “Characters” page names such cards and has the same button.

For locations the update only adds. A detail you deleted or changed does not come back, and a new one appears next to the old ones: if the furniture was replaced in the previous book, delete the old detail yourself. Places merged in the previous book after the snapshot stay separate in this book if they were already copied: repeat the merge here. The message after the update says how many cards, details and conflicts were added and in how many scenes the setting changed. A place can hold up to 200 details; if not everything fits, Obscura names the place, and you can free some room and update the snapshot again.

If the book leaves the series, the copied locations stay, but the previous book’s memory loses its link to them. Returning restores the link, and the details you deleted earlier appear again.

## Which books a book starts from

By default a book starts from the memory of the nearest previous book. If that does not fit, open the book settings, the **Series** panel, the group **Starts from the memory of**. It has two options: **Automatic** (it shows which book that is now) and **Chosen books** with a list of the books with a smaller number.

- **A crossover.** Books 1 and 2 have different heroes who meet in book 3. Tick both for book 3: it gets the memory, character cards and locations of both.
- **An independent book.** Select “Chosen books” and tick nothing. The book takes no memory, cards or locations of other books and does not ask for an update. You can choose this right when you add the book to the series.

If the chosen books contradict each other, the value of the one later on the [chronology axis](#chronology) holds, or, when any of them is off the axis, of the one with the greater number. The card of a shared character and the setting of a shared place are picked the same way. An update never changes your own details in a card. The [world bible](#world-bible) is always added.

Changing the choice rewrites nothing by itself. The book shows “⚠ the sources have changed”, and **Update from the previous book** takes the new snapshot. For a book that became independent this button removes the snapshot. The prequel’s “past” and “future” marks and the record of the location details you deleted go with it; the copied cards and locations stay, so delete the ones you do not need.

If a chosen book is in the trash, left the series or got a greater number, the book names it and cannot be updated. Bring that book back or clear its tick.

The “New book in the series” button and imports always add a book with “Automatic”. To keep an independent book from taking a snapshot, create it separately and add it to the series in its settings.

## Chronology

The `Start` line places the book on the chronology axis. The book without `Start` is the origin of the axis; usually it is the first book. The other books hold a time mark without the hour (year, month, day with a sign) from the anchor book, followed by the anchor number:

- `Year 2, Day 5, anchor 1` — two years and five days after the start of book 1;
- `Year -10, anchor 1` — ten years before it;
- `Year -1, anchor 3` — a year before the start of book 3.

The anchor is a book of the series with a smaller number that is already on the axis itself. A second book without `Start`, an anchor with a larger number or an anchor off the axis puts the book off the axis: the book works, but the time between it and the other books is unknown.

From this axis the models learn how long ago the events of earlier books happened. The request of every scene has a “Series calendar” block: when, relative to the scene, each book the memory comes from began and ended. Every record of an earlier book has a mark such as “[book 1, ~2 yr 4 mo ago]”. The block asks to name a period only when the scene needs it and not to invent another.

The protagonist comes into a new book in the clothes, with the things and in the place of the end of the previous one. If at least a day has passed since then, their first scene gets the note “DAY CHANGED: ~1 yr 10 mo have passed since the end of book 1”: the Plotter, the Scribe and a chat see that this state may no longer hold, and the Archivist does not carry over what the prose does not confirm. There is no note when the book continues the previous one on the same day or when the end of that book is unknown: its last scene must have a `Start:` line.

- **Where the time comes from.** From the `Start` of the books and the `Start:` lines in the scene plans. A book begins with its first scene that is not a flashback, whatever mark that scene has.
- **Precision.** The periods are approximate: a month has the average length, and “month 3” counts as three months.
- **When the time is unknown.** A scene without a mark, a mark Obscura does not recognise (“week 2”, for example), a mark without a year when the book’s first scene has one, or a book off the axis gives “time unknown”.
- **When it changes.** The time is kept in the snapshot. After you change `Start`, a book number or the scene marks of an earlier book, update the snapshot; changed scene marks give no warning.
- **Prequel.** In the section of the future, every record says how long until it happens.
- **Literary editor.** When the book has a snapshot, the editor reads the records of the earlier books in every review and can notice that a scene contradicts an event, a fact or a period from them. The start dialog says whether the records fit in the request. If you update the snapshot while a review waits in the queue, it stops and asks for your consent again before it goes on.
- **What is not there.** Events of the book itself have no such mark. The prose is not checked against the calendar separately: only the model can notice a contradiction, and not every one.

## Prequels

A prequel is a book that stands on the axis earlier than some book with a smaller number, for example book 2 with `Start: Year -10, anchor 1`. It is marked “Prequel”.

A prequel does not get the memory of earlier books as events that have already happened: its characters have not yet lived through what will happen to them later. These records go to the Scribe's requests as a separate section, “The future you must not contradict”, so the prequel's text does not contradict later books. A prequel snapshot taken before this version keeps the earlier memory as the past and shows the warning “review the facts of later books”.

You decide which facts of later books have already happened before the prequel. In the prequel's settings, on the series panel, press “Review the facts of later books”. The records are grouped by kind (facts, character states, open threads, timeline), each with the book it comes from. Mark a record “Past” if it has already happened: it then becomes the prequel's memory. “Future” keeps it in the section that must not be contradicted. “Save marks” asks for confirmation, because the memory and briefs of the prequel's first scenes become stale.

A prequel gets the locations as they are in the later book, so review any setting that did not exist yet.

The ages in the copied cards are also those of the later book. Add each character's age at the time of the prequel. Without it, the [age check](content-rating.md#character-age) may stop a scene with sexual content.

A book after a prequel starts from the memory of the main book — the nearest earlier book that is not a prequel — and of the prequels between them. If a prequel changed something the main book has (a character's clothes, say), the main book's value is kept; between two prequels, the one later in the chronology wins. A new prequel between the source book and the book gives a warning, and “Update from the previous book” takes it into the snapshot. On the series screen such a book has a “Sources: …” line and a collapsed “Conflicts settled automatically” block: which prequel values were dropped and whose book's value stayed.

## World bible

A world bible is a separate work of the series with the facts every book shares: how the world works, places, rules. You write it like an ordinary book: outline, brief, draft, prose, memory. You can also create a scene and write its prose by hand straight away. A bible has no book heroes and no hero states: all its memory is facts, up to 10 per scene.

- **Creating one.** On the series screen click **New world bible**, or tick **World bible** on the series panel of the work's settings: the «Number in series» and «Start» fields disappear. In an outline preamble write `Number: bible` instead of a number (without a `Start:` line).
- **One per series.** A second bible is refused, also while the first one is in the trash. A preamble with `Number: bible` for a series that already has a bible imports the outline without a series and explains why.
- **Where the facts go.** Once the bible is finished (its last scene has current memory), its facts go into the snapshot of every book of the series, book 1 included. Bible facts always come from the current bible: a changed fact replaces the old copy when a book refreshes its snapshot.
- **On the series screen** the bible stands in its own block above the books, without a number and off the chronology axis. Under the bible's title in the workspace you see «Series «…», world bible».
- **In a prequel** bible facts are always the past: in the «Review facts of later books» dialog they are marked «from the world bible — always the past» and have no switch.
- To turn the bible back into an ordinary book, untick the mark and give it a number.

## Export

If the series fields of the [publication card](publication.md) are empty, the EPUB gets the series title and the book number as the series and the position in it.

## Chat clients

Through [MCP](mcp.md) a chat sees the series, the number, whether the work is the world bible, `Start`, the chosen source books, the snapshot state, whether the book is a prequel and how many conflicts were settled automatically in `get_story`; a prequel scene's context has a `future` field. A chat can add a book to a series or make a work the world bible with an outline preamble in `import_plan_and_characters`. Other series actions are available only in the app.

## In a build without series

In the Microsoft Store build series changes are available only in the trial series. A series book created in another build can be opened for reading and export.

While the trial is free, the Series page lists every series, but only the trial series opens. **Create the trial series** creates a new one, and every series with at most two books has **Make this the trial series**. After the choice the list shows only the trial series. If the trial went to a standalone book, there is no Series page.

The trial series holds two books and one world bible. Once it has two books, the **New book** button is disabled. In the book settings the series list holds only “No series” and the trial series. If a book leaves the trial series, the application warns: the book keeps its parts and arcs, but its place in the trial series is not freed.
