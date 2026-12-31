from receipt import ReceiptEvidence, convert_evidence, parse_date, parse_money, possible_receipt_dates
from schemas import ReceiptData
import pytest


def evidence(**updates):
    fields = dict(document_type="itemized_receipt", merchant_text="Test Store",
                  date_text="2026-12-20", currency_text="CAD", transaction_count=None,
                  subtotal=None, tax=None, total=None, items=[])
    fields.update(updates)
    return ReceiptEvidence.model_validate(fields)


def test_cropped_subtotal_is_not_total():
    result = convert_evidence(evidence(subtotal={"label":"Subtotal","value":"30.00"},
                                      total={"label":"Subtotal","value":"30.00"}))
    assert result["subtotal"] == 30
    assert result["tax"] is None and result["total"] is None


def test_printed_zero_and_total_are_valid():
    result = convert_evidence(evidence(tax={"label":"GST 0%","value":"0.00"},
                                      total={"label":"Grand Total","value":"CAD 30.00"}))
    assert result["tax"] == 0 and result["total"] == 30


def test_non_total_labels_rejected():
    for label in ("Subtotal","Cash Received","Change","Discount","Tip","Closing Balance"):
        assert convert_evidence(evidence(total={"label":label,"value":"30.00"}))["total"] is None


def test_bank_multiple_not_a_purchase():
    result = convert_evidence(evidence(document_type="bank_statement", transaction_count=3,
                            merchant_text="bank", total={"label":"Debit","value":"20.00"}))
    assert result["total"] is None and result["merchant"] is None and result["date"] is None


def test_single_bank_debit():
    result = convert_evidence(evidence(document_type="bank_statement", transaction_count=1,
                              total={"label":"Debit (CAD)","value":"54.20"}))
    assert result["total"] == 54.2 and result["items"] == []
    assert result["subtotal"] is None and result["tax"] is None


def test_card_slip_does_not_have_items():
    result = convert_evidence(evidence(document_type="card_slip",
                       items=[{"description":"No item details","quantity_text":None,"amount_text":None}]))
    assert result["items"] == []


def test_ambiguous_and_invalid_date():
    assert parse_date("12/01/2019", date_order="AUTO") is None
    assert parse_date("31/02/2019", date_order="AUTO") is None
    assert parse_date("25/12/2018", date_order="AUTO") == "2018-12-25"


def test_money_no_arithmetic_or_rates():
    assert parse_money("13%") is None
    assert parse_money("12.50 + 1.50") is None
    assert parse_money("RM 1,234.56") == 1234.56
    assert parse_money("24,20 EUR") == 24.20


def test_ambiguous_currency():
    assert convert_evidence(evidence(currency_text="$"))["currency"] is None


def test_explicit_date_convention_overrides_environment(monkeypatch):
    monkeypatch.setenv("REIMBURSE_DATE_ORDER", "DMY")
    assert parse_date("05/04/2026") == "2026-04-05"
    assert parse_date("05/04/2026", "AUTO") is None
    assert parse_date("05/04/2026", "MDY") == "2026-05-04"
    assert parse_date("2026-04-05", "AUTO") == "2026-04-05"


@pytest.mark.parametrize("raw, expected", [
    ("05/04/2026", ["2026-04-05", "2026-05-04"]),
    ("04-05-2026", ["2026-04-05", "2026-05-04"]),
    ("Date: 05/04/2026 12:35 PM", ["2026-04-05", "2026-05-04"]),
    ("2026-05-04", ["2026-05-04"]),
    ("December 20, 2026", ["2026-12-20"]),
    ("20/12/2026", ["2026-12-20"]),
    ("12/20/2026", ["2026-12-20"]),
    ("05/05/2026", ["2026-05-05"]),
    ("29/02/2024", ["2024-02-29"]),
    ("29/02/2026", []),
    ("31/02/2026", []),
    ("05/04/26", []),
    (None, []),
])
def test_possible_receipt_dates(raw, expected):
    assert possible_receipt_dates(raw) == expected


def test_application_date_evidence_keeps_benchmark_schema():
    raw = evidence(date_text="04/05/2026")
    legacy = convert_evidence(raw, date_order="DMY")
    assert legacy["date"] == "2026-05-04"
    ReceiptData.model_validate(legacy)
    result = convert_evidence(raw, date_order="AUTO", include_date_evidence=True)
    assert result["date"] is None
    assert result["date_text"] == "04/05/2026"
    assert result["date_candidates"] == ["2026-04-05", "2026-05-04"]


def test_multiple_bank_transactions_do_not_supply_date_candidates():
    result = convert_evidence(
        evidence(document_type="bank_statement", transaction_count=2, date_text="04/05/2026"),
        date_order="AUTO", include_date_evidence=True
    )
    assert result["date_text"] is None and result["date_candidates"] == []


def test_conflicting_equal_priority_totals_abstain():
    raw = evidence(total={"label": "Total", "value": "10.00"},
                   total_candidates=[{"label": "Total", "value": "11.00"}])
    assert convert_evidence(raw)["total"] is None


def test_final_amount_has_priority_over_intermediate_total():
    raw = evidence(total={"label": "Total", "value": "10.01"},
                   total_candidates=[{"label": "Rounded Total", "value": "10.00"}])
    assert convert_evidence(raw)["total"] == 10.0
