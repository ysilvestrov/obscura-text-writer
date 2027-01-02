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
