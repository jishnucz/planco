"""Administrator commands, run on the server:

    python -m app.admin reset-password someone@example.com

sets a new temporary password for the account, signs it out everywhere and prints the password, to pass on by phone or
WhatsApp (for when no e-mail service is set up). The user should change it under Profile and settings.

    python -m app.admin feedback [count]

prints the newest messages people sent with "Send feedback" (default 50), with their name and e-mail to reply.
For the live site, run it on your computer with DATABASE_URL set to the database's address.
"""
from __future__ import annotations

import secrets
import sys

from sqlalchemy import delete, select

from app.auth import hash_password
from app.storage.db import Database, Feedback, Token, User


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


def main(argv: list[str]) -> None:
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
