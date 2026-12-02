"""Administrator commands, run on the server:

    python -m app.admin reset-password someone@example.com

sets a new temporary password for the account, signs it out everywhere and prints the password, to pass on by phone or
WhatsApp (for when no e-mail service is set up). The user should change it under Profile and settings.

    python -m app.admin feedback [count]

prints the newest messages people sent with "Send feedback" (default 50), with their name and e-mail to reply.
For the live site, run it on your computer with DATABASE_URL set to the database's address.

    python -m app.admin backup [file]
    python -m app.admin restore file

backup saves every table (accounts, plans, versions, comments, messages, and uploaded files kept in the database) to
one compressed file, by default backups/planco-<date>.json.gz; it holds people's data, so keep it private. restore puts
a backup into an EMPTY database (for example a new Neon branch) and refuses one that already has accounts.
"""
from __future__ import annotations

import base64
import datetime as dt
import gzip
import json
import secrets
import sys
from pathlib import Path

from sqlalchemy import Integer, delete, select, text

from app.auth import hash_password
from app.storage.db import Base, Database, Feedback, Token, User


def reset_password(db: Database, email: str) -> str:
    with db.Session() as s:
        user = s.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            raise SystemExit(f"No account with the email {email}.")
        temp = secrets.token_urlsafe(9)
        user.password_hash = hash_password(temp)
        s.execute(delete(Token).where(Token.user_id == user.id))
        s.commit()
        return temp


def feedback(db: Database, count: int = 50) -> list[str]:
    with db.Session() as s:
        rows = s.execute(select(Feedback, User).join(User, User.id == Feedback.user_id, isouter=True)
                         .order_by(Feedback.id.desc()).limit(count)).all()
    return [f"{f.created_at:%Y-%m-%d %H:%M}  {u.name if u else f.name or '?'} <{u.email if u else f.email or 'account deleted'}>  [{f.page or '-'}]\n    {f.text}"
            for f, u in rows]


def _enc(v):
    if isinstance(v, bytes):
        return {"$b64": base64.b64encode(v).decode()}
    if isinstance(v, dt.datetime):
        return {"$dt": v.isoformat()}
    raise TypeError(type(v))


def _dec(d: dict):
    if d.keys() == {"$b64"}:
        return base64.b64decode(d["$b64"])
    return dt.datetime.fromisoformat(d["$dt"]) if d.keys() == {"$dt"} else d


def backup(db: Database, path: Path) -> dict[str, int]:
    # shortcut: holds the whole database in memory, fine for a free-tier database; stream per table past a few GB
    with db.engine.connect() as conn:
        data = {t.name: [dict(r._mapping) for r in conn.execute(select(t))] for t in Base.metadata.sorted_tables}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(data, default=_enc).encode()))
    return {k: len(v) for k, v in data.items()}


def restore(db: Database, path: Path) -> dict[str, int]:
    data = json.loads(gzip.decompress(path.read_bytes()), object_hook=_dec)
    with db.engine.begin() as conn:
        if conn.execute(select(User.id).limit(1)).first():
            raise SystemExit("This database already has accounts. Restore only into an empty one, e.g. a new Neon branch.")
        for t in Base.metadata.sorted_tables:
            if data.get(t.name):
                conn.execute(t.insert(), data[t.name])
                pk = list(t.primary_key.columns)
                if conn.dialect.name == "postgresql" and len(pk) == 1 and isinstance(pk[0].type, Integer):  # next new id after the restored ones
                    conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', '{pk[0].name}'), (SELECT max({pk[0].name}) FROM {t.name}))"))
    return {k: len(v) for k, v in data.items()}


def main(argv: list[str]) -> None:
    if argv[:1] == ["backup"] and len(argv) <= 2:
        path = Path(argv[1] if len(argv) == 2 else f"backups/planco-{dt.date.today()}.json.gz")
        counts = backup(Database(), path)
        print(f"Backup written: {path} ({path.stat().st_size // 1024} KB). Rows: {counts}")
        return
    if argv[:1] == ["restore"] and len(argv) == 2:
        print(f"Restored rows: {restore(Database(), Path(argv[1]))}")
        return
    if argv[:1] == ["feedback"] and len(argv) <= 2:
        lines = feedback(Database(), int(argv[1]) if len(argv) == 2 else 50)
        print("\n".join(lines) if lines else "No feedback yet.")
        return
    if len(argv) != 2 or argv[0] != "reset-password":
        raise SystemExit(__doc__)
    temp = reset_password(Database(), argv[1])
    print(f"Temporary password for {argv[1]}: {temp}\nThe account is signed out everywhere; ask the user to change it in Profile and settings.")


if __name__ == "__main__":
    main(sys.argv[1:])
