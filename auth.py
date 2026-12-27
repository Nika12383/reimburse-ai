from contextlib import closing
from getpass import getpass

from pwdlib import PasswordHash
from database import get_connection


password_hasher = PasswordHash.recommended()
dummy_hash = password_hasher.hash("unused-dummy-password")


def set_password(email, password):
    if not 4 <= len(password) <= 128:
        raise ValueError(
            "Password must contain between 12 and 128 characters."
        )

    hashed_password = password_hasher.hash(password)

    with closing(get_connection()) as connection, connection:
        cursor = connection.execute(
            """
            UPDATE users
            SET password_hash = ?
            WHERE email = ?
            """,
            (hashed_password, email.strip())
        )

        if cursor.rowcount == 0:
            raise ValueError("User does not exist.")


def authenticate_user(email, password):
    if len(password) > 128:
        return None

    with closing(get_connection()) as connection:
        user = connection.execute(
            """
            SELECT id, name, email, password_hash
            FROM users
            WHERE email = ?
            """,
            (email.strip(),)
        ).fetchone()

    if user is None or not user["password_hash"]:
        password_hasher.verify(password, dummy_hash)
        return None

    if not password_hasher.verify(
        password,
        user["password_hash"]
    ):
        return None

    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"]
    }


def get_user(user_id):
    with closing(get_connection()) as connection:
        user = connection.execute(
            """
            SELECT id, name, email
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

    return dict(user) if user is not None else None


if __name__ == "__main__":
    email = input("Enter user email: ")

    password = getpass("Enter new password: ")
    confirmation = getpass("Confirm password: ")

    if password != confirmation:
        raise SystemExit("Passwords do not match.")

    set_password(email, password)

    print("Password configured successfully.")