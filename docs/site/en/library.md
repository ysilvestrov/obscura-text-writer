# Obscura library

The Obscura library is a separate site where readers find your story, read it in the browser or download EPUB and PDF. A story gets there with a button on the **Card and publication** page; Obscura builds the book from the same card as the [export](publication.md#export).

## Publishing token

Only someone with the publishing token can publish. The owner of the library server gives you the token: on the server it is the `PUBLISH_TOKEN` value in the `runtime.env` file. Ask the owner for it and pass it only over a secure channel.

1. Open **☰ Story actions → Card and publication** and scroll to the **Obscura library** block.
2. Expand **Connection**.
3. Paste the token into the **Publishing token** field and press **Save token**.

The token is kept in the Windows credential store, like provider keys, and is never shown anywhere again: the line above the field only says where it comes from. If the `OBSCURA_LIBRARY_TOKEN` environment variable is set, Obscura takes the token from it and does not use the saved one.

The same place has the **Library address** field. The default address is `https://obscurabooks.com`; change it only if the server owner gave you another one. Addresses `https://` without a path are accepted, and for a test on your own computer `http://127.0.0.1:<port>` or `http://localhost:<port>`. An empty field restores the default address.

## Publishing

The library takes the **saved** card, so press **Save card** first. Before publishing, Obscura checks the story and lists everything that is missing at once:

- the story has an [age rating](content-rating.md);
- there is a title (up to 300 characters), at least one author, a synopsis (up to 5000 characters) and a cover;
- the card language is a tag such as `uk` or `en-US`;
- the [AI involvement](publication.md#ai-involvement) is chosen;
- the story has scenes, and every scene has prose (unchecked or outdated prose is fine);
- the token is set.

Stories rated 16+ and 18+ also need checkboxes. For 16+ — **The title, cover and synopsis have no age restrictions**: every visitor of the site and search engines see them. For 18+ — also **The story is not devoted to erotica**: the library does not publish explicit erotica. After a successful publication Obscura remembers the checkboxes. Tick the first one again if the title, cover, synopsis or age rating changed, and the second one only if the rating changed.

Press **Publish in the library**. After success the block shows "Published <date>, updated <date>" and the **Open the book page** link. To replace the book on the site with a new version, press **Update in the library**: the book address stays the same.

If something goes wrong, the reason appears under the buttons: for example, "The library did not accept the token. Check the publishing token." or "Too many requests to the library. Try again in 30 s.". A failed attempt changes nothing: the previous version stays on the site.

## What readers see

- A catalog with search by title, synopsis, authors, text and series title, and filters by author, series, genre, age rating and AI involvement; separate pages for authors, genres and series.
- A book page with the cover, synopsis, rating and AI involvement labels (shown as "according to the author") and **Read**, EPUB and PDF buttons. The reader shows chapters and part titles.
- The site is public, and search engines index it. The title, cover and synopsis of any book are visible to everyone, link previews included. The text and files of 16+ and 18+ stories open only after an age confirmation on the site.
- The site interface is in Ukrainian only for now.

## Statistics

Expand **Statistics** in the **Obscura library** block. Obscura asks the library and shows how many times the book page and chapters were opened and the EPUB and PDF downloaded: totals, bars by day, chapters and sources. Choose **The whole library** to see all books together, and a period: 7, 30 or 90 days or all time. Days are counted in UTC.

- Openings are counted, not people: one person who opened a chapter three times makes three openings. Your own visits are here too. The library does not count known robots.
- A download means the site started to send the file; the library does not know whether it arrived in full.
- A source is the site the reader came from, or the label of your link. Many apps do not say where a visit comes from: such openings are shown as **No source**.
- "This library does not support statistics yet" means that the library server needs an update.

### Link for a post

Once the story is published, the same section has **Link for a post**. Choose a network (for example, `facebook`), name the post if you like (`christmas-2026`) and press **Copy**. Openings and downloads through a labelled link get their own row of sources: "facebook / christmas-2026". A label may have Latin letters, digits, a dot, a hyphen and an underscore; it starts with a letter or a digit and is up to 32 characters long for a network and 64 for a post name. The label is visible in the address, and a forwarded link keeps it.

## Removing from the library

Press **Remove from the library** and confirm. The story disappears from the site at once, and the block shows "Not published". Files people have already downloaded stay with them, and files of 0+ stories may still be served from a cache under the old link for a while.

You can also remove a story whose publication Obscura on this computer does not remember (for example, after restoring from a backup): the book address depends only on the story itself.
