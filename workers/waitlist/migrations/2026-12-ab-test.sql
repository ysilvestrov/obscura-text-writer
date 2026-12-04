-- #408: A/B-тест ціни. Разово: повторний запуск падає на ALTER (duplicate column), нічого не змінивши.
ALTER TABLE waitlist ADD COLUMN variant TEXT CHECK (variant IN ('low','high'));
CREATE TABLE IF NOT EXISTS signup_counts (
  source TEXT NOT NULL,
  variant TEXT NOT NULL CHECK (variant IN ('low','high','none')),
  lang TEXT NOT NULL CHECK (lang IN ('uk','en')),
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (source, variant, lang)
);
