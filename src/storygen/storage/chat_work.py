"""CHARACTER-EXTRACT-S17–S19: the rows of the chat search session and the chat memory limit in app_settings, without a
migration. Payloads are JSON written by `application.chat_extract` and `application.chat_memory`."""


def read_payload(repo, key: str) -> str | None:
    with repo.db.connection() as db:
        return read_payload_in_transaction(db, key)


def read_payload_in_transaction(db, key: str) -> str | None:
    row = db.execute('SELECT payload FROM app_settings WHERE key=?', (key,)).fetchone()
    return row[0] if row else None


def write_payload_in_transaction(db, key: str, payload: str) -> None:
    db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', (key, payload))
