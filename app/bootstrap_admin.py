"""Replace the default seed admin password from an operator shell."""

import getpass
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from app.auth import DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_PASSWORD, hash_password, verify_password


def bootstrap(db: Path, email: str, password: str) -> None:
    if not 12 <= len(password) <= 128 or password == DEFAULT_ADMIN_PASSWORD:
        raise ValueError("Choose a non-default password of 12 to 128 characters.")
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=rw", uri=True)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, password_hash FROM users WHERE email = ? AND role = 'admin'",
            (email.strip().lower(),),
        ).fetchone()
        if not row or not verify_password(DEFAULT_ADMIN_PASSWORD, row[1]):
            raise ValueError("No matching admin with the default password; nothing changed.")
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), row[0]))


if __name__ == "__main__":
    try:
        bootstrap(
            Path(os.environ.get("POPO_AISSTREAM_DB_PATH") or "data/ais_observations.sqlite"),
            os.environ.get("POPO_ADMIN_EMAIL") or DEFAULT_ADMIN_EMAIL,
            getpass.getpass("New seed admin password: "),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
