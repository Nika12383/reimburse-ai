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