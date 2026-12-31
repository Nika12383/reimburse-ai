"""
Run from the Reimburse AI project root with:

    python demo_portal.py

Local, disposable presentation data.
No production records are copied.

Seeded claims use synthetic benchmark labels and the real
rules and follow-up generator.

New submissions go through the application's normal AI pipeline.
"""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import secrets
import shutil


ROOT = Path(__file__).resolve().parent


# --------------------------------------------------
# Demo user accounts
# --------------------------------------------------

PEOPLE = {
    "sarah": "Sarah Patel",
    "alex": "Alex Smith",
    "maya": "Maya Chen",
    "noah": "Noah Brooks",
    "leila": "Leila Hassan",
    "ethan": "Ethan Park",
}


# --------------------------------------------------
# Demo clubs and memberships
# --------------------------------------------------

CLUBS = [
    (
        "Waterloo Computing Club",
        "sarah",
        ["alex", "maya", "noah", "leila"]
    ),
    (
        "Robotics Society",
        "maya",
        ["sarah", "ethan", "alex"]
    ),
    (
        "Campus Arts Collective",
        "leila",
        ["noah", "sarah", "ethan"]
    ),
]


# --------------------------------------------------
# Demo reimbursement claims
# --------------------------------------------------

# Each entry contains:
#
# 1. Club index
# 2. Member
# 3. Synthetic receipt number
# 4. Expense category
# 5. Expense purpose
# 6. Claimed amount override
# 7. Simulated final decision
#
# An amount override allows us to demonstrate
# discrepancies between the claim and the receipt.

CASES = [
    (
        0,
        "alex",
        1,
        "food",
        "pizza for the Python study night",
        None,
        "approved"
    ),
    (
        0,
        "noah",
        2,
        "supplies",
        "whiteboard supplies for peer tutoring",
        68.10,
        "rejected"
    ),
    (
        1,
        "sarah",
        4,
        "transportation",
        "a shuttle pass to the robotics showcase",
        None,
        "approved"
    ),
    (
        2,
        "ethan",
        6,
        "supplies",
        "sketch pads and brushes for an art workshop",
        None,
        None
    ),
    (
        0,
        "leila",
        3,
        "printing",
        "printing and binding hackathon guides",
        None,
        "approved"
    ),
    (
        2,
        "sarah",
        None,
        "printing",
        "exhibition posters",
        24.50,
        None
    ),
    (
        1,
        "ethan",
        8,
        "supplies",
        "safety goggles and materials for prototyping",
        None,
        None
    ),
    (
        0,
        "alex",
        None,
        "supplies",
        "name tags for the mentoring night",
        18.25,
        None
    ),
    (
        1,
        "alex",
        None,
        "supplies",
        "cable ties for the workshop",
        12.00,
        None
    ),
    (
        2,
        "noah",
        9,
        "food",
        "refreshments for the gallery opening",
        None,
        "approved"
    ),
    (
        0,
        "noah",
        5,
        "food",
        "coffee and muffins for visiting speakers",
        None,
        None
    ),
    (
        0,
        "maya",
        7,
        "food",
        "lunch for the workshop volunteers",
        56.68,
        None
    ),
]


# --------------------------------------------------
# Generate fictional email addresses
# --------------------------------------------------

def email(key):
    return key + "@example.test"


# --------------------------------------------------
# Populate the temporary database
# --------------------------------------------------

def seed(folder, password):
    import database
    import repository as repo

    from auth import set_password
    from followup import generate_followup
    from rules import review_request_with_receipt

    # Prevent accidental modification of the real database.

    if (
        database.DB_PATH.resolve()
        != (folder / "demo.db").resolve()
        or database.DB_PATH.exists()
    ):
        raise RuntimeError(
            "Demo seeding requires a fresh, isolated database."
        )

    # Load synthetic receipt information.

    evaluation = ROOT / "evaluation"

    manifest = json.loads(
        (evaluation / "ground_truth.json").read_text(
            encoding="utf-8"
        )
    )

    if manifest.get("synthetic") is not True:
        raise ValueError(
            "Expected the project's synthetic receipt benchmark."
        )

    fixtures = {
        case["id"]: case["expected"]
        for case in manifest["cases"]
    }

    # Initialize the temporary database and uploads folder.

    database.init_db()

    (folder / "uploads").mkdir()

    # --------------------------------------------------
    # Create users
    # --------------------------------------------------

    users = {}

    for key, name in PEOPLE.items():

        users[key] = repo.create_user(
            name,
            email(key)
        )

        set_password(
            email(key),
            password
        )

    # --------------------------------------------------
    # Create clubs and memberships
    # --------------------------------------------------

    clubs = []

    for name, admin, members in CLUBS:

        club_id = repo.create_club(
            name,
            users[admin]
        )

        clubs.append(club_id)

        for member in members:

            repo.add_member(
                users[member],
                club_id
            )

    # --------------------------------------------------
    # Create reimbursement claims
    # --------------------------------------------------

    for i, (
        club,
        member,
        number,
        category,
        purpose,
        override,
        decision
    ) in enumerate(CASES):

        # Retrieve synthetic receipt information.

        fixture = (
            f"receipt_{number:03d}"
            if number else None
        )

        receipt = (
            fixtures[fixture]
            if fixture else None
        )

        # Use the receipt date when available.

        expense = (
            receipt["date"]
            if receipt else "2026-12-13"
        )

        # Use an overridden amount for mismatch examples.

        amount = (
            override
            if override is not None
            else receipt["total"]
        )

        # Create realistic submission timestamps.

        submitted = f"2026-12-{15 + i:02d}"

        timestamp = (
            f"{submitted} "
            f"{10 + i % 7:02d}:"
            f"{(i * 17 + 8) % 60:02d}:00"
        )

        description = (
            f"I spent {amount:.2f} CAD "
            f"on {purpose} on {expense}."
        )

        # Create the claim using the existing repository.

        claim_id = repo.create_claim(
            users[member],
            clubs[club],
            description
        )

        # Construct the structured reimbursement request.

        request = {
            "request_id": str(claim_id),
            "claimant_name": PEOPLE[member],
            "amount": amount,
            "currency": "CAD",
            "expense_date": expense,
            "submission_date": submitted,
            "category": category,
            "purpose": purpose,
            "receipt_type": (
                "itemized"
                if receipt else None
            )
        }

        # Run the real reimbursement policy engine.

        result = review_request_with_receipt(
            request,
            receipt
        )

        # Generate the personalized follow-up draft.

        draft = generate_followup(
            result,
            claimant_name=PEOPLE[member]
        )

        # Copy the supporting document into the
        # temporary uploads folder.

        relative = None

        if fixture:

            relative = f"uploads/{fixture}.png"

            shutil.copyfile(
                evaluation / "receipts" / (fixture + ".png"),
                folder / relative
            )

        # Save the review and supporting document.

        repo.save_claim_review(
            claim_id,
            request,
            receipt,
            result,
            draft,
            image_path=relative
        )

        # Update timestamps to reflect the fictional
        # submission history.

        with closing(
            database.get_connection()
        ) as db, db:

            db.execute(
                """
                UPDATE claims
                SET submitted_at = ?
                WHERE id = ?
                """,
                (timestamp, claim_id)
            )

            db.execute(
                """
                UPDATE documents
                SET uploaded_at = ?
                WHERE claim_id = ?
                """,
                (timestamp, claim_id)
            )

            db.execute(
                """
                UPDATE reviews
                SET created_at = ?
                WHERE claim_id = ?
                """,
                (timestamp, claim_id)
            )

        # Simulate historical human decisions using
        # the existing authorization and decision logic.

        if decision:

            treasurer = users[CLUBS[club][1]]

            if not repo.set_claim_decision(
                claim_id,
                clubs[club],
                treasurer,
                decision
            ):
                raise RuntimeError(
                    f"Demo decision failed for claim {claim_id}."
                )


# --------------------------------------------------
# Start the demo application
# --------------------------------------------------

def main():
    import database
    import uvicorn

    # Create an isolated temporary environment.

    with TemporaryDirectory(
        prefix="reimburse-demo-"
    ) as temp:

        folder = Path(temp).resolve()

        # Redirect database operations to the demo database.

        database.DB_PATH = folder / "demo.db"

        # Generate a temporary session secret.

        os.environ["REIMBURSE_SESSION_SECRET"] = (
            secrets.token_urlsafe(48)
        )

        # Generate a temporary password for demo accounts.

        password = secrets.token_urlsafe(15)

        # Populate the demo database.

        seed(folder, password)

        # Import the application only after redirecting
        # the database to the temporary location.

        import api
        import claim_service

        # Redirect document storage to the demo environment.

        api.BASE_DIR = folder

        claim_service.BASE_DIR = folder

        claim_service.UPLOAD_DIR = folder / "uploads"

        # Display demo credentials.

        print("\n" + "=" * 60)
        print("REIMBURSE AI - PRESENTATION MODE")
        print("=" * 60)

        print("\nWebsite:")
        print("http://127.0.0.1:8001/login")

        print("\nTemporary password for all demo accounts:")
        print(password)

        print("\nAvailable accounts:\n")

        for key, name in PEOPLE.items():

            print(
                f"  {email(key):25} {name}"
            )

        print("\nAvailable clubs:\n")

        for name, admin, members in CLUBS:

            print(f"  {name}")
            print(f"  Treasurer: {PEOPLE[admin]}")
            print(f"  Members: {len(members)}")
            print()

        print("Demo claims created:", len(CASES))

        print("\nUse a private browser window.")
        print("Press Ctrl+C to end the demo.")
        print("Demo changes are temporary.")
        print("Use fictional uploads only.")

        print("=" * 60 + "\n", flush=True)

        # Start the FastAPI application.

        uvicorn.run(
            api.app,
            host="127.0.0.1",
            port=8001
        )


if __name__ == "__main__":
    main()