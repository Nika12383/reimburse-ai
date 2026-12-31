import sqlite3
from pathlib import Path


DB_PATH = Path(__file__).resolve().parent / "data" / "reimburse.db"


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DB_PATH)

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")

    return connection


def init_db():
    connection = get_connection()

    try:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS clubs (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS memberships (
                user_id INTEGER NOT NULL,
                club_id INTEGER NOT NULL,

                role TEXT NOT NULL CHECK (
                    role IN ('member', 'admin')
                ),

                PRIMARY KEY (user_id, club_id),

                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (club_id) REFERENCES clubs(id)
            );

            CREATE TABLE IF NOT EXISTS claims (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                club_id INTEGER NOT NULL,

                description TEXT NOT NULL,

                status TEXT NOT NULL DEFAULT 'submitted'
                    CHECK (
                        status IN (
                            'submitted',
                            'needs_information',
                            'pending_review',
                            'approved',
                            'rejected'
                        )
                    ),

                submitted_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id, club_id)
                    REFERENCES memberships(user_id, club_id)
            );

            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY,
                claim_id INTEGER NOT NULL,
                file_path TEXT NOT NULL,
                document_type TEXT,
                extracted_data TEXT,

                uploaded_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (claim_id) REFERENCES claims(id)
            );

            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY,
                claim_id INTEGER NOT NULL,
                review_result TEXT NOT NULL,
                draft_followup TEXT,

                created_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (claim_id) REFERENCES claims(id)
            );
        """)

        # Migration: add password authentication
        # to previously created databases.

        columns = connection.execute(
            "PRAGMA table_info(users)"
        ).fetchall()

        column_names = [
            column["name"] for column in columns
        ]

        if "password_hash" not in column_names:
            connection.execute(
                """
                ALTER TABLE users
                ADD COLUMN password_hash TEXT
                """
            )

        # Migration: keep the original database and existing claims.
        claim_columns = {
            column["name"]
            for column in connection.execute("PRAGMA table_info(claims)")
        }

        if "submission_key" not in claim_columns:
            connection.execute(
                "ALTER TABLE claims ADD COLUMN submission_key TEXT"
            )

        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS unique_claim_submission
            ON claims (user_id, club_id, submission_key)
        """)

        connection.commit()

    finally:
        connection.close()


if __name__ == "__main__":
    init_db()

    print("Database initialized successfully.")

    connection = get_connection()

    try:
        tables = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            ORDER BY name
            """
        ).fetchall()

        print("\nDatabase tables:")

        for table in tables:
            print(table["name"])

    finally:
        connection.close()