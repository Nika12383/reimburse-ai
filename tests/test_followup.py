from followup import generate_followup


READY = {
    "status": "Ready for human review",
    "issues": []
}

FLAGGED = {
    "status": "Needs information or documents",
    "issues": [
        {"rule_id": "R02", "message": "An itemized receipt is required."}
    ]
}


def test_clean_review_draft():
    draft = generate_followup(READY, "Alex Smith")
    assert "Dear Alex Smith," in draft
    assert "automated checks found no issues" in draft
    assert "awaiting review by the treasurer" in draft


def test_names_from_different_member_accounts():
    for name in ("Emma Wilson", "Sam Chen", "  Marie  Tremblay  "):
        draft = generate_followup(FLAGGED, name)
        assert f"Dear {' '.join(name.split())}," in draft
        assert "Dear Alex Smith," not in draft


def test_missing_document_draft():
    draft = generate_followup(FLAGGED, "Emma Wilson")
    assert "An itemized receipt is required." in draft
    assert "Please provide any requested information or documents." in draft


def test_all_issues_preserved_in_order():
    issues = [
        {"rule_id": "R01", "message": "Expense amount must be provided in CAD."},
        {"rule_id": "R05", "message": "Request was submitted after 30 days."},
        {"rule_id": "R06", "message": "Expense amount mismatch: claim states 87.40, document states 62.15."}
    ]
    result = {"status": "Needs human judgment", "issues": issues}
    draft = generate_followup(result, "Sam Chen")
    positions = [draft.index(issue["message"]) for issue in issues]
    assert positions == sorted(positions)
    assert "No payment decision has been made." in draft
    assert draft == generate_followup(result, "Sam Chen")


def test_generic_name():
    for name in (None, "", "   "):
        assert "Dear Club Member," in generate_followup(FLAGGED, name)


def test_unknown_result_is_not_called_ready():
    draft = generate_followup({"status": "Needs human judgment", "issues": []})
    assert "awaiting further review" in draft
    assert "found no issues" not in draft


def test_extraction_failure_has_safe_draft():
    result = {
        "status": "Needs human judgment",
        "error_type": "ConnectionError",
        "issues": [{
            "rule_id": None,
            "message": "Unable to reliably extract request information. A treasurer must review the original claim."
        }]
    }
    draft = generate_followup(result, "Sam Chen")
    assert result["issues"][0]["message"] in draft
    assert "ConnectionError" not in draft
    assert "No payment decision has been made." in draft
