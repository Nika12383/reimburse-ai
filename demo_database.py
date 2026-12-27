import json

from database import init_db
from repository import (
    create_user,
    create_club,
    add_member,
    get_user_clubs,
    create_claim,
    get_member_claims
)


init_db()


# Create two fictional users.

admin_id = create_user(
    "Sarah Admin",
    "sarah@example.com"
)

member_id = create_user(
    "Alex Smith",
    "alex@example.com"
)

print("Admin ID:", admin_id)
print("Member ID:", member_id)


# Create a club.

club_id = create_club(
    "Demo AI Club",
    admin_id
)

print("Club ID:", club_id)


# Add Alex to the club.

add_member(member_id, club_id)


# Retrieve Alex's club memberships.

print("\nMember's clubs:")

print(json.dumps(
    get_user_clubs(member_id),
    indent=4
))


# Submit a reimbursement claim.

claim_id = create_claim(
    member_id,
    club_id,
    "I spent 62.15 CAD on pizza for a club workshop."
)

print("\nClaim ID:", claim_id)


# Retrieve the member's claims.

print("\nMember's claims:")

print(json.dumps(
    get_member_claims(member_id, club_id),
    indent=4
))