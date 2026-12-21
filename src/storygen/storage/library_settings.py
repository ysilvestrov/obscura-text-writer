"""The library address and the publication states in app_settings (`library`, `library:<story_id>`), without a migration.
Payloads are JSON written by `library`."""


def read_payload(repo, key: str) -> str | None:
    with repo.db.connection() as db:
        row = db.execute('SELECT payload FROM app_settings WHERE key=?', (key,)).fetchone()
    return row[0] if row else None


def story_payloads(repo) -> dict[str, str]:
    """Raw publication records by story id (`library:<story_id>`), in one query."""
    with repo.db.connection() as db:
        rows = db.execute("SELECT key, payload FROM app_settings WHERE key LIKE 'library:%'").fetchall()
    return {key.removeprefix('library:'): payload for key, payload in rows}


def write_payload(repo, key: str, payload: str) -> None:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', (key, payload))


def delete_payload(repo, key: str) -> None:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM app_settings WHERE key=?', (key,))
