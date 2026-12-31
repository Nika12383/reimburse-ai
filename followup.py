"""Create personalized review-status drafts without model inference."""


def generate_followup(result, claimant_name=None):
    name = (
        " ".join(claimant_name.split())
        if claimant_name else ""
    ) or "Club Member"

    status = result.get("status")
    issues = result.get("issues") or []

    if status == "Ready for human review" and not issues:
        body = (
            "Thank you for submitting your reimbursement claim. "
            "The automated checks found no issues. "
            "Your claim is awaiting review by the treasurer."
        )

    elif issues:
        findings = "\n".join(
            "- " + issue["message"] for issue in issues
        )

        if status == "Needs information or documents":
            action = (
                "Please provide any requested information or documents. "
                "The treasurer will review your claim."
            )
        else:
            action = (
                "The treasurer will review the findings and supporting documents. "
                "No payment decision has been made."
            )

        body = (
            "Your reimbursement claim requires further review. "
            "The automated checks identified the following findings:\n\n"
            f"{findings}\n\n"
            f"{action}"
        )

    else:
        # An incomplete or unfamiliar result must never be described
        # as a successful automated review.
        body = (
            "Your reimbursement claim is awaiting further review "
            "by the treasurer. No payment decision has been made."
        )

    return (
        "Subject: Reimbursement Claim Status Update\n\n"
        f"Dear {name},\n\n"
        f"{body}\n\n"
        "Sincerely,\n"
        "The Student Club Treasurer"
    )
