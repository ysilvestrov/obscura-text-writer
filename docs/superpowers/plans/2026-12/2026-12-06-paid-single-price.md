# План: одна ціна на paid, канал Store, анкета (#408, перегляд)

Специфікація: `docs/superpowers/specs/2026-12/2026-12-06-paid-single-price-design.md`. Виконання — inline (усі задачі малі, `detent-pr-slicing`).

## PR 1 — сайт і Worker (терміново, до першого поста)

1. `build_site.py`: `price` замість `price_test` (рядок ціни, `price_test` зупиняє збірку), поле `source` завжди, `waitlist.js`, `survey` у `#waitlist-ok`; видалити `price-test.js` і його тест; CSS `.price`. Тести S17–S19 (pytest + Node).
2. `site.json`: `price` $19 / $39. `wrangler.toml`: `SOURCES` += `store_app,store_trial`, `PRIVACY_EDITION` 2026-12-06; тест Node на мітки Store.
3. «Приватність» uk/en (нова редакція, анкета Google Forms), `check_site.py --rehash privacy`.
4. SPEC.MD (WAITLIST-001, DOCS-SITE), traceability (−S14, −S15, +S17…S19, +S21), `manual.md#waitlist-single-price`, `docs/waitlist.md`.
5. Гейт, rebase на `main`, cross-review, PR з покроковою інструкцією власника.

## PR 2 — мітки Store-застосунку (після PR 1)

1. `build_edition.waitlist_with_source`, поле `waitlist_trial_url` у `/api/app-info`.
2. `long-prose-trial.js::usedNotice` і `bridge.py::edition_hint` беруть `waitlist_trial_url` при використаній пробі.
3. `store-build.yml`, `docs/packaging.md`: `--waitlist-url …/paid.html?utm_source=store_app`.
4. SPEC (S20), traceability, тести; «Closes #408».
