-- WAITLIST-001: one row per address; a repeated sign-up changes nothing (ON CONFLICT DO NOTHING).
-- variant: the planned price the visitor saw (#408), NULL for sign-ups without the price test.
CREATE TABLE IF NOT EXISTS waitlist (
  email TEXT PRIMARY KEY,
  lang TEXT NOT NULL CHECK (lang IN ('uk','en')),
  privacy_edition TEXT NOT NULL,
  created_at TEXT NOT NULL,
  variant TEXT CHECK (variant IN ('low','high'))
);
-- #408: sign-ups per link label, price variant and page language; no addresses, no dates.
CREATE TABLE IF NOT EXISTS signup_counts (
  source TEXT NOT NULL,
  variant TEXT NOT NULL CHECK (variant IN ('low','high','none')),
  lang TEXT NOT NULL CHECK (lang IN ('uk','en')),
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (source, variant, lang)
);
-- WAITLIST-001-S22: opens of the site per UTC day, step, link label and page language; no visitor data.
CREATE TABLE IF NOT EXISTS visit_counts (
  day TEXT NOT NULL,
  step TEXT NOT NULL CHECK (step IN ('home','paid','form')),
  source TEXT NOT NULL,
  lang TEXT NOT NULL CHECK (lang IN ('uk','en')),
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, step, source, lang)
) WITHOUT ROWID;
-- WAITLIST-001-S23: sent forms per result, link label and page language; no dates, so an entry cannot be matched.
CREATE TABLE IF NOT EXISTS submit_counts (
  state TEXT NOT NULL CHECK (state IN ('ok','invalid','captcha','error')),
  source TEXT NOT NULL,
  lang TEXT NOT NULL CHECK (lang IN ('uk','en')),
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (state, source, lang)
) WITHOUT ROWID;
