from datetime import date
import math


REQUIRED_FIELDS = [
    "claimant_name",
    "amount",
    "currency",
    "expense_date",
    "submission_date",
    "category",
    "purpose"
]

ELIGIBLE_CATEGORIES = [
    "food",
    "supplies",
    "printing",
    "transportation"
]

SPENDING_LIMIT = 200
SUBMISSION_DEADLINE = 30


def review_request(request):
    missing_information = []
    judgment_issues = []

    # R01: Required information

    for field in REQUIRED_FIELDS:
        value = request.get(field)

        if value is None or (
            isinstance(value, str) and not value.strip()
        ):
            missing_information.append({
                "rule_id": "R01",
                "message": f"Missing required field: {field}"
            })

        elif field != "amount" and not isinstance(value, str):
            judgment_issues.append({
                "rule_id": "R01",
                "message": f"Invalid data type for field: {field}"
            })

    # R02: Itemized receipt

    if request.get("receipt_type") != "itemized":
        missing_information.append({
            "rule_id": "R02",
            "message": "An itemized receipt is required."
        })

    # R03: Eligible categories

    category = request.get("category")

    if category and category not in ELIGIBLE_CATEGORIES:
        judgment_issues.append({
            "rule_id": "R03",
            "message": "Expense category requires human review."
        })

    # R04: Spending limit

    amount = request.get("amount")
    currency = request.get("currency")

    if amount is not None:
        if (
            type(amount) not in (int, float)
            or not math.isfinite(amount)
            or amount <= 0
        ):
            judgment_issues.append({
                "rule_id": "R01",
                "message": "Invalid expense amount."
            })

        elif currency == "CAD" and amount > SPENDING_LIMIT:
            judgment_issues.append({
                "rule_id": "R04",
                "message": "Expense exceeds the $200 spending limit."
            })

    if currency and currency != "CAD":
        judgment_issues.append({
            "rule_id": "R01",
            "message": "Expense amount must be provided in CAD."
        })

    # R05: Submission deadline

    expense_date = request.get("expense_date")
    submission_date = request.get("submission_date")

    if expense_date and submission_date:
        try:
            expense = date.fromisoformat(expense_date)
            submission = date.fromisoformat(submission_date)

            days = (submission - expense).days

            if days < 0:
                judgment_issues.append({
                    "rule_id": "R05",
                    "message": "Submission predates the expense."
                })

            elif days > SUBMISSION_DEADLINE:
                judgment_issues.append({
                    "rule_id": "R05",
                    "message": "Request was submitted after 30 days."
                })

        except (ValueError, TypeError):
            judgment_issues.append({
                "rule_id": "R01",
                "message": "Invalid date format."
            })

    # Determine status using rule precedence.

    if missing_information:
        status = "Needs information or documents"

    elif judgment_issues:
        status = "Needs human judgment"

    else:
        status = "Ready for human review"

    return {
        "request_id": request.get("request_id"),
        "status": status,
        "issues": missing_information + judgment_issues
    }


def review_request_with_receipt(request, receipt):
    checked_request = request.copy()

    document_type = (
        receipt.get("document_type")
        if receipt is not None
        else None
    )

    # Determine receipt type from the uploaded document,
    # rather than the claimant's description.

    receipt_types = {
        "itemized_receipt": "itemized",
        "card_slip": "card_slip",
        "bank_statement": "other",
        "invoice": "other",
        "other": "other"
    }

    checked_request["receipt_type"] = receipt_types.get(
        document_type
    )

    # An itemized receipt must contain purchased items.

    if (
        document_type == "itemized_receipt"
        and not receipt.get("items")
    ):
        checked_request["receipt_type"] = "other"

    # Apply existing reimbursement policies.

    result = review_request(checked_request)

    if receipt is None:
        return result

    discrepancy_issues = []

    # R06: Cross-validation of claim and supporting document.

    if document_type not in (
        "itemized_receipt",
        "card_slip",
        "invoice"
    ):
        discrepancy_issues.append({
            "rule_id": "R06",
            "message": (
                "The supporting document requires human verification."
            )
        })

    else:
        comparisons = [
            ("amount", "total", "Expense amount"),
            ("currency", "currency", "Currency"),
            ("expense_date", "date", "Expense date")
        ]

        for claim_field, receipt_field, label in comparisons:
            claim_value = request.get(claim_field)
            receipt_value = receipt.get(receipt_field)

            if claim_value is None:
                continue

            # An ambiguous receipt date is evidence of either possible
            # calendar date, not independent confirmation of one of them.
            if claim_field == "expense_date" and receipt_value is None:
                candidates = receipt.get("date_candidates") or []
                if len(candidates) > 1:
                    possible = ", ".join(candidates)
                    if claim_value in candidates:
                        message = (
                            f"Expense date is compatible with the claim "
                            f"({claim_value}), but the receipt date is ambiguous "
                            f"({possible}). Confirm the correct date during human review."
                        )
                    else:
                        message = (
                            f"Expense date mismatch: claim states {claim_value}, "
                            f"but the receipt could mean {possible}."
                        )
                    discrepancy_issues.append({"rule_id": "R06", "message": message})
                    continue

            if receipt_value is None:
                discrepancy_issues.append({
                    "rule_id": "R06",
                    "message": (
                        f"{label} could not be verified "
                        "from the supporting document."
                    )
                })

            elif claim_value != receipt_value:
                discrepancy_issues.append({
                    "rule_id": "R06",
                    "message": (
                        f"{label} mismatch: "
                        f"claim states {claim_value}, "
                        f"document states {receipt_value}."
                    )
                })

    result["issues"].extend(discrepancy_issues)

    if (
        discrepancy_issues
        and result["status"] == "Ready for human review"
    ):
        result["status"] = "Needs human judgment"

    return result