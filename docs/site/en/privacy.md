# Privacy

Version of 02.01.2027. This page describes what data the author of the Obscura Text Writer project sees when you use the application or this site, join the paid version waitlist, or write to us. Send privacy questions and requests to [privacy@obscurawriter.com](mailto:privacy@obscurawriter.com).

## The application

- The application runs on your computer. Stories, settings, version history and logs are stored in a local data directory (`%USERPROFILE%\Obscura` by default). The project author neither receives nor sees them.
- Provider keys are stored in the Windows credential store or in your `.env` file. They are sent nowhere except to the provider the key belongs to.
- The application has no telemetry, analytics, advertising or automatic update checks. It sends no error reports to the project author.
- Text leaves your computer only when you run a stage with a cloud model. Then the part of the story the stage needs goes to the provider you chose (for example, OpenRouter, Venice, Anthropic or OpenAI), which processes it under its own terms and privacy policy. A local model sends the text nowhere. See [Models and budget](models.md) for details and [Fact check](fact-check.md#what-the-provider-receives) for what the fact check sends.
- If you installed the application from the Microsoft Store, Microsoft processes installation and purchase data under its privacy policy. The project author receives only aggregate store statistics from Microsoft, without your stories.

## This site

- The site has no accounts, cookies, advertising pixels or third-party analytics. Only two things are remembered in your browser (`localStorage`): a language you picked with the switcher, and that you turned the counter off, if you did.
- The site counts how many times a day the home page and the Paid version page were opened, and how many times visitors scrolled to the form there. The page language is added to the number, together with the label of the link you came by (for example, `utm_source=reddit`) or a mark that you came from another page of this site. We keep only totals, in a Cloudflare D1 database in the EU jurisdiction: no IP address, browser data or visitor identifier. Like any request, this one passes through Cloudflare's servers, which see the IP address. To leave your browser out of the count, open [this address](https://obscurawriter.com/en/paid.html?visits=off); `?visits=on` turns the counter back on.
- The only form is the waitlist on the [Paid version](paid.md) page. Cloudflare Turnstile runs there: it checks that a person is filling in the form and for that processes technical browser data under Cloudflare's privacy policy. Turnstile also receives the label of the link, so that its statistics show us which channels the page is opened from. What happens to your address is described below, in the [Waitlist](#waitlist) section.
- The same page shows one planned price, the same for every visitor. When you send the form, the site's own script adds the label of the link you came by (see below).
- The site is hosted on GitHub Pages. GitHub may log technical request data, including the IP address, for security and to run the service, under its privacy policy. Domain names are served by Cloudflare (DNS).
- Links to GitHub, model providers and other sites lead to services with their own privacy rules.

## Email

- When you write to [privacy@obscurawriter.com](mailto:privacy@obscurawriter.com) or [report@obscurawriter.com](mailto:report@obscurawriter.com), the project author receives your address, the message and its attachments. Mail is forwarded through Cloudflare Email Routing to the author's mailbox.
- This data is used only to answer and handle your message and is not shared with third parties unless the law requires it. Messages are kept as long as needed to handle them, or until you ask for deletion.
- Do not send provider keys. Attach parts of your stories only when the message cannot be handled without them.

## Waitlist

- When you sign up on the [Paid version](paid.md) page, we keep your email address, the page language, the date of signing up, and the date of the version of this page you agreed to. For entries made before the version of 06.12.2026, which of the two planned prices the page showed then is kept as well. The IP address goes only to Cloudflare Turnstile for the check and is not kept.
- If you came by a link with a label (for example, `utm_source=reddit` from a post or `utm_source=store_app` from the Obscura application), that label is added, together with the page language, only to overall counts: how many times the form was sent, with what result, and how many sign-ups there were. They hold neither the address nor the date. The label is not kept with your address. The IP address, browser data and advertising identifiers are not kept with the entry. While the numbers are small, the project author could in theory guess the channel of an entry by comparing its day with the number of opens that day. We do not do this.
- The purpose is one email about the paid version's release. The count by label is needed to understand which channels sign-ups come from. The basis is your consent, given with the checkbox in the form.
- Entries are stored in a Cloudflare D1 database in the EU jurisdiction. Cloudflare processes them on behalf of the project author.
- The address is kept until the release email, but no longer than 24 months from signing up: older entries are deleted automatically every day. After the email the list is deleted entirely.
- After signing up, the page may offer an optional price survey: four questions (at what price the application seems too cheap, a bargain, getting expensive and too expensive) and the language. It is a separate external service, Google Forms: Google receives and processes the answers under its privacy policy, and the project author sees only the answers themselves. The survey collects no email and needs no sign-in, and the link to it carries no data about your entry, so an answer is not tied to your address. Like any website, Google sees technical browser data under its own rules.
- The address is not confirmed by email. If someone else entered your address or you changed your mind, write to [privacy@obscurawriter.com](mailto:privacy@obscurawriter.com) and the entry will be deleted.

## Your rights

You can ask which of your messages and your waitlist entry are kept, and have them corrected or deleted, by writing to [privacy@obscurawriter.com](mailto:privacy@obscurawriter.com). The data in your data directory is yours: you manage it yourself, and the project author has no access to it.

The application is for adults only. See also [Terms, license and name](legal.md).

## Changes

A new version of this page is published on the site with its date. If what the application sends outside your computer changes, the update notes will say so.
