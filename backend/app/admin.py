"""Administrator commands, run on the server:

    python -m app.admin reset-password someone@example.com

sets a new temporary password for the account, signs it out everywhere and prints the password, to pass on by phone or
WhatsApp (for when no e-mail service is set up). The user should change it under Profile and settings.
"""
from __future__ import annotations

import secrets
import sys

from sqlalchemy import delete, select

from app.auth import hash_password
from app.storage.db import Database, Token, User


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


def main(argv: list[str]) -> None:
    if len(argv) != 2 or argv[0] != "reset-password":
        raise SystemExit(__doc__)
    temp = reset_password(Database(), argv[1])
    print(f"Temporary password for {argv[1]}: {temp}\nThe account is signed out everywhere; ask the user to change it in Profile and settings.")


if __name__ == "__main__":
    main(sys.argv[1:])
