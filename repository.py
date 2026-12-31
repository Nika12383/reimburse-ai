import json
from contextlib import closing
from database import get_connection


# User and club management

def create_user(name, email):
    with closing(get_connection()) as connection, connection:
        cursor = connection.execute(
            """
            INSERT INTO users (name, email)
            VALUES (?, ?)
            """,
            (name, email)
        )

        return cursor.lastrowid


def create_club(name, admin_id):
    with closing(get_connection()) as connection, connection:
        cursor = connection.execute(
            """
            INSERT INTO clubs (name)
            VALUES (?)
            """,
            (name,)
        )

        club_id = cursor.lastrowid

        connection.execute(
            """
            INSERT INTO memberships (user_id, club_id, role)
            VALUES (?, ?, ?)
            """,
            (admin_id, club_id, "admin")
        )

        return club_id


def add_member(user_id, club_id):
    with closing(get_connection()) as connection, connection:
        connection.execute(
            """
            INSERT INTO memberships (user_id, club_id, role)
            VALUES (?, ?, ?)
            """,
            (user_id, club_id, "member")
        )


def get_user_clubs(user_id):
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT clubs.id, clubs.name, memberships.role
            FROM memberships
            JOIN clubs ON memberships.club_id = clubs.id
            WHERE memberships.user_id = ?
            """,
            (user_id,)
        ).fetchall()

        return [dict(row) for row in rows]


def get_club_membership(user_id, club_id):
    with closing(get_connection()) as connection:
        row = connection.execute(
            """
            SELECT clubs.id, clubs.name, memberships.role
            FROM memberships
            JOIN clubs ON memberships.club_id = clubs.id
            WHERE memberships.user_id = ?
              AND memberships.club_id = ?
            """,
            (user_id, club_id)
        ).fetchone()

        return dict(row) if row is not None else None


# Claim management

def create_claim(user_id, club_id, description):
    with closing(get_connection()) as connection, connection:
        cursor = connection.execute(
            """
            INSERT INTO claims (user_id, club_id, description)
            VALUES (?, ?, ?)
            """,
            (user_id, club_id, description)
        )

        return cursor.lastrowid


def create_claim_once(user_id, club_id, description, submission_key):
    """Return (claim_id, created). A replay cannot create another claim."""
    with closing(get_connection()) as connection, connection:
        cursor = connection.execute(
            """
            INSERT INTO claims (user_id, club_id, description, submission_key)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (user_id, club_id, submission_key) DO NOTHING
            """,
            (user_id, club_id, description, submission_key)
        )

        if cursor.rowcount == 1:
            return cursor.lastrowid, True

        row = connection.execute(
            """
            SELECT id FROM claims
            WHERE user_id = ? AND club_id = ? AND submission_key = ?
            """,
            (user_id, club_id, submission_key)
        ).fetchone()

        return row["id"], False


def get_member_claims(user_id, club_id):
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT *
            FROM claims
            WHERE user_id = ? AND club_id = ?
            ORDER BY id DESC
            """,
            (user_id, club_id)
        ).fetchall()

        return [dict(row) for row in rows]


def get_claim(claim_id):
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT * FROM claims WHERE id = ?",
            (claim_id,)
        ).fetchone()

        return dict(row) if row is not None else None


def get_club_claims(club_id):
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT
                claims.*,
                users.name AS member_name
            FROM claims
            JOIN users ON claims.user_id = users.id
            WHERE claims.club_id = ?
            ORDER BY claims.id DESC
            """,
            (club_id,)
        ).fetchall()

        return [dict(row) for row in rows]


# Automated review management


def save_original_document(claim_id, file_path):
    """Store the original evidence before calling AI."""
    with closing(get_connection()) as connection, connection:
        cursor = connection.execute(
            "INSERT INTO documents (claim_id, file_path) VALUES (?, ?)",
            (claim_id, file_path)
        )
        return cursor.lastrowid

def save_claim_review(
    claim_id,
    request,
    receipt,
    result,
    draft,
    image_path=None,
    document_id=None
):
    status_mapping = {
        "Ready for human review": "pending_review",
        "Needs human judgment": "pending_review",
        "Needs information or documents": "needs_information"
    }

    new_status = status_mapping[result["status"]]

    review_data = {
        "extracted_request": request,
        "review": result
    }

    with closing(get_connection()) as connection, connection:
        cursor = connection.execute(
            """
            UPDATE claims
            SET status = ?
            WHERE id = ?
              AND status NOT IN ('approved', 'rejected')
            """,
            (new_status, claim_id)
        )

        if cursor.rowcount != 1:
            raise ValueError(
                "Claim does not exist or has already been finalized."
            )

        if document_id is not None:
            document_type = receipt.get("document_type") if receipt else None

            updated = connection.execute(
                """
                UPDATE documents
                SET document_type = ?, extracted_data = ?
                WHERE id = ? AND claim_id = ?
                """,
                (document_type, json.dumps(receipt), document_id, claim_id)
            )

            if updated.rowcount != 1:
                raise ValueError("Document does not belong to this claim.")

        elif image_path is not None:
            document_type = (
                receipt.get("document_type")
                if receipt is not None else None
            )

            connection.execute(
                """
                INSERT INTO documents (
                    claim_id,
                    file_path,
                    document_type,
                    extracted_data
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    claim_id,
                    image_path,
                    document_type,
                    json.dumps(receipt)
                )
            )

        connection.execute(
            """
            INSERT INTO reviews (
                claim_id,
                review_result,
                draft_followup
            )
            VALUES (?, ?, ?)
            """,
            (
                claim_id,
                json.dumps(review_data),
                draft
            )
        )


def get_claim_reviews(claim_id):
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT *
            FROM reviews
            WHERE claim_id = ?
            ORDER BY id DESC
            """,
            (claim_id,)
        ).fetchall()

        reviews = []

        for row in rows:
            review = dict(row)

            review["review_result"] = json.loads(
                review["review_result"]
            )

            reviews.append(review)

        return reviews


# Supporting document management

def get_claim_documents(claim_id, club_id):
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT documents.*
            FROM documents
            JOIN claims ON documents.claim_id = claims.id
            WHERE documents.claim_id = ?
              AND claims.club_id = ?
            ORDER BY documents.id DESC
            """,
            (claim_id, club_id)
        ).fetchall()

        documents = []

        for row in rows:
            document = dict(row)

            if document["extracted_data"]:
                document["extracted_data"] = json.loads(
                    document["extracted_data"]
                )

            documents.append(document)

        return documents


def get_document_for_club(document_id, club_id):
    with closing(get_connection()) as connection:
        row = connection.execute(
            """
            SELECT documents.*
            FROM documents
            JOIN claims ON documents.claim_id = claims.id
            WHERE documents.id = ?
              AND claims.club_id = ?
            """,
            (document_id, club_id)
        ).fetchone()

        return dict(row) if row is not None else None


# Human decision management

def set_claim_decision(
    claim_id,
    club_id,
    admin_id,
    decision
):
    if decision not in ("approved", "rejected"):
        raise ValueError("Invalid claim decision.")

    with closing(get_connection()) as connection, connection:
        cursor = connection.execute(
            """
            UPDATE claims
            SET status = ?
            WHERE id = ?
              AND club_id = ?
              AND user_id != ?
              AND (
                  status = 'pending_review'
                  OR (
                      status = 'needs_information'
                      AND ? = 'rejected'
                  )
              )
              AND (
                  ? = 'rejected'
                  OR EXISTS (
                      SELECT 1 FROM documents
                      WHERE documents.claim_id = claims.id
                  )
              )
              AND EXISTS (
                  SELECT 1
                  FROM memberships
                  WHERE memberships.user_id = ?
                    AND memberships.club_id = claims.club_id
                    AND memberships.role = 'admin'
              )
            """,
            (
                decision,
                claim_id,
                club_id,
                admin_id,
                decision,
                decision,
                admin_id
            )
        )

        return cursor.rowcount == 1