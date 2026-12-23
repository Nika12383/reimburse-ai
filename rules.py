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

    # Determine status using rule precedence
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