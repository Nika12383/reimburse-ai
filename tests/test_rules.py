from rules import review_request


def valid_request():
    return {
        "request_id": "TEST-001",
        "claimant_name": "Test User",
        "amount": 50.00,
        "currency": "CAD",
        "expense_date": "2026-12-01",
        "submission_date": "2026-12-05",
        "category": "food",
        "purpose": "Club workshop",
        "receipt_type": "itemized"
    }


def test_valid_request():
    result = review_request(valid_request())

    assert result["status"] == "Ready for human review"
    assert result["issues"] == []


def test_missing_receipt():
    request = valid_request()
    request["receipt_type"] = None

    result = review_request(request)

    assert result["status"] == "Needs information or documents"
    assert result["issues"][0]["rule_id"] == "R02"


def test_card_slip():
    request = valid_request()
    request["receipt_type"] = "card_slip"

    result = review_request(request)

    assert result["status"] == "Needs information or documents"


def test_over_spending_limit():
    request = valid_request()
    request["amount"] = 250

    result = review_request(request)

    assert result["status"] == "Needs human judgment"
    assert result["issues"][0]["rule_id"] == "R04"


def test_missing_date():
    request = valid_request()
    del request["expense_date"]

    result = review_request(request)

    assert result["status"] == "Needs information or documents"
    assert result["issues"][0]["rule_id"] == "R01"


def test_exact_spending_limit():
    request = valid_request()
    request["amount"] = 200

    result = review_request(request)

    assert result["status"] == "Ready for human review"


def test_ineligible_category():
    request = valid_request()
    request["category"] = "entertainment"

    result = review_request(request)

    assert result["status"] == "Needs human judgment"
    assert result["issues"][0]["rule_id"] == "R03"


def test_late_submission():
    request = valid_request()
    request["submission_date"] = "2027-01-05"

    result = review_request(request)

    assert result["status"] == "Needs human judgment"
    assert result["issues"][0]["rule_id"] == "R05"


def test_invalid_amount():
    request = valid_request()
    request["amount"] = -50

    result = review_request(request)

    assert result["status"] == "Needs human judgment"
    assert result["issues"][0]["rule_id"] == "R01"


def test_multiple_violations():
    request = valid_request()
    request["amount"] = 250
    request["receipt_type"] = "card_slip"

    result = review_request(request)

    assert result["status"] == "Needs information or documents"

    rule_ids = [issue["rule_id"] for issue in result["issues"]]

    assert "R02" in rule_ids
    assert "R04" in rule_ids

def test_invalid_claimant_name():
    request = valid_request()
    request["claimant_name"] = 12345

    result = review_request(request)

    assert result["status"] == "Needs human judgment"