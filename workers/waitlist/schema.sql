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
