"""The library address and the publication states in app_settings (`library`, `library:<story_id>`), without a migration.
Payloads are JSON written by `library`."""


def read_payload(repo, key: str) -> str | None:
    with repo.db.connection() as db:
        row = db.execute('SELECT payload FROM app_settings WHERE key=?', (key,)).fetchone()
    return row[0] if row else None


def write_payload(repo, key: str, payload: str) -> None:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', (key, payload))


def delete_payload(repo, key: str) -> None:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM app_settings WHERE key=?', (key,))
