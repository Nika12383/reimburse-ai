import pytest
from rules import review_request_with_receipt


@pytest.fixture
def claim():
    return {
        "request_id": "REQ-001",
        "claimant_name": "Alex Smith",
        "amount": 62.15,
        "currency": "CAD",
        "expense_date": "2026-12-20",
        "submission_date": "2026-12-21",
        "category": "food",
        "purpose": "Pizza for a club workshop",
        "receipt_type": "itemized"
    }


@pytest.fixture
def receipt():
    return {
        "document_type": "itemized_receipt",
        "merchant": "CAMPUS PIZZA",
        "date": "2026-12-20",
        "currency": "CAD",
        "subtotal": 55.00,
        "tax": 7.15,
        "total": 62.15,
        "items": [
            {
                "description": "Pepperoni Pizza",
                "quantity": 1,
                "amount": 30.00
            },
            {
                "description": "Cheese Pizza",
                "quantity": 1,
                "amount": 25.00
            }
        ]
    }


def test_matching_receipt(claim, receipt):
    result = review_request_with_receipt(claim, receipt)

    assert result["status"] == "Ready for human review"
    assert result["issues"] == []


@pytest.mark.parametrize(
    "field, incorrect_value",
    [
        ("total", 87.40),
        ("currency", "USD"),
        ("date", "2026-12-19")
    ]
)
def test_receipt_mismatch(claim, receipt, field, incorrect_value):
    receipt[field] = incorrect_value

    result = review_request_with_receipt(claim, receipt)

    assert result["status"] == "Needs human judgment"
    assert any(
        issue["rule_id"] == "R06"
        for issue in result["issues"]
    )


def test_missing_receipt(claim):
    result = review_request_with_receipt(claim, None)

    assert result["status"] == "Needs information or documents"
    assert any(
        issue["rule_id"] == "R02"
        for issue in result["issues"]
    )


def test_card_slip(claim, receipt):
    receipt["document_type"] = "card_slip"
    receipt["items"] = []

    result = review_request_with_receipt(claim, receipt)

    assert result["status"] == "Needs information or documents"
    assert any(
        issue["rule_id"] == "R02"
        for issue in result["issues"]
    )


def test_missing_receipt_total(claim, receipt):
    receipt["total"] = None

    result = review_request_with_receipt(claim, receipt)

    assert result["status"] == "Needs human judgment"
    assert any(
        issue["rule_id"] == "R06"
        for issue in result["issues"]
    )


def test_receipt_without_items(claim, receipt):
    receipt["items"] = []

    result = review_request_with_receipt(claim, receipt)

    assert result["status"] == "Needs information or documents"
    assert any(
        issue["rule_id"] == "R02"
        for issue in result["issues"]
    )

@pytest.mark.parametrize("claim_date, compatible", [
    ("2026-04-05", True),
    ("2026-05-04", True),
    ("2026-05-06", False),
])
def test_ambiguous_date_cross_validation(claim, receipt, claim_date, compatible):
    claim["expense_date"] = claim_date
    claim["submission_date"] = "2026-05-07" if claim_date != "2026-04-05" else "2026-04-06"
    receipt.update(date=None, date_text="04/05/2026",
                   date_candidates=["2026-04-05", "2026-05-04"])
    result = review_request_with_receipt(claim, receipt)
    assert result["status"] == "Needs human judgment"
    messages = [issue["message"] for issue in result["issues"]]
    assert any("Expense date is compatible" in msg for msg in messages) == compatible
    assert any("Expense date mismatch" in msg for msg in messages) != compatible


def test_compatible_date_does_not_hide_amount_mismatch(claim, receipt):
    claim["expense_date"] = "2026-05-04"
    claim["submission_date"] = "2026-05-05"
    receipt.update(date=None, total=99.99, date_candidates=["2026-04-05", "2026-05-04"])
    result = review_request_with_receipt(claim, receipt)
    assert result["status"] == "Needs human judgment"
    assert any("Expense amount mismatch" in item["message"] for item in result["issues"])


def test_ambiguous_date_does_not_override_missing_claim_date(claim, receipt):
    claim["expense_date"] = None
    receipt.update(date=None, date_candidates=["2026-04-05", "2026-05-04"])
    result = review_request_with_receipt(claim, receipt)
    assert result["status"] == "Needs information or documents"
    assert any("Missing required field: expense_date" in item["message"] for item in result["issues"])


def test_missing_or_invalid_receipt_date_still_requires_review(claim, receipt):
    receipt.update(date=None, date_candidates=[])
    result = review_request_with_receipt(claim, receipt)
    assert result["status"] == "Needs human judgment"
    assert any("Expense date could not be verified" in item["message"] for item in result["issues"])
