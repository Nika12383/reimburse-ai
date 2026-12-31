"""Candidate v2: improved normalization and optional image preprocessing."""
from datetime import datetime
from decimal import Decimal
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from pydantic import Field
import receipt_candidate_v1 as v1
from receipt_preprocessing import preprocess_receipt

MODEL = os.environ.get("REIMBURSE_VISION_MODEL", v1.MODEL)

# Keep the v1 evidence schema and add all visible total labels.
class ReceiptEvidence(v1.ReceiptEvidence):
    total_candidates: list[v1.MoneyEvidence] = Field(default_factory=list)


PROMPT = v1.PROMPT + """
Additional instructions:
- Copy the transaction date, not the time or receipt/reference number.
  Keep the printed order, separators, month names and year.
- Quantity belongs only in quantity_text; description must not repeat it.
  Do not remove numbers that are genuinely part of product names.
- For total_candidates, copy ALL visible plausible final-total labels and
  their printed amounts, including total, grand total, net or nett total,
  rounded total, amount payable and amount due.
- Preserve differences between amounts before rounding and final payable
  amounts. Never calculate missing totals, and never invent labels.
- Exclude subtotal, tax, rounding adjustment, discounts, change and cash
  received from total_candidates.
- If no final-total label and amount are visible, total=null and
  total_candidates=[].
- For a bank statement with multiple transactions, leave individual
  merchant, date, total and total_candidates empty (null or []).
"""

# Higher-priority labels explicitly identify the final payable amount.
FINAL_LABELS = {
    "net total", "nett total", "grand total", "final total",
    "rounded total", "total after rounding", "amount after rounding",
    "net payable", "nett payable", "net amount payable",
    "total payable", "amount payable", "total due", "amount due",
    "total amount due", "total amount payable"
}
GENERAL_LABELS = v1.TOTAL_LABELS - FINAL_LABELS
parse_money = v1.parse_money


def parse_date(text, date_order=None):
    if not text:
        return None

    if date_order is None:
        date_order = os.environ.get("REIMBURSE_DATE_ORDER", "AUTO")
    date_order = date_order.strip().upper()

    if date_order not in ("AUTO", "DMY", "MDY"):
        raise ValueError("Invalid REIMBURSE_DATE_ORDER")

    text = " ".join(text.strip().split())

    # Remove a printed date label or timestamp.
    text = re.sub(
        r"^(?:transaction date|purchase date|invoice date|date)\s*:\s*",
        "", text, flags=re.I
    )
    text = re.sub(
        r"(?:\s+|T)\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?$",
        "", text, flags=re.I
    ).strip()

    # Four-digit year first: unambiguous in all modes.
    match = re.fullmatch(
        r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})",
        text
    )

    if match:
        year, month, day = map(int, match.groups())
        try:
            return datetime(year, month, day).date().isoformat()
        except ValueError:
            return None

    # Numeric dates with year at the end.
    match = re.fullmatch(
        r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})",
        text
    )

    if match:
        first, second, year_text = match.groups()
        first, second = int(first), int(second)
        year = int(year_text)

        if len(year_text) == 2:
            # Short years require an explicit interpretation convention.
            if date_order == "AUTO":
                return None
            year = datetime.strptime(year_text, "%y").year

        if date_order == "DMY":
            day, month = first, second
        elif date_order == "MDY":
            month, day = first, second
        elif first > 12 or first == second:
            day, month = first, second
        elif second > 12:
            month, day = first, second
        else:
            # Both day/month interpretations are plausible.
            return None

        try:
            return datetime(year, month, day).date().isoformat()
        except ValueError:
            return None

    # Dates with printed month names.
    formats = (
        "%d %b %Y", "%d %B %Y",
        "%d %b, %Y", "%d %B, %Y",
        "%b %d %Y", "%B %d %Y",
        "%b %d, %Y", "%B %d, %Y",
        "%d-%b-%Y", "%d-%B-%Y",
        "%d/%b/%Y", "%d/%B/%Y"
    )

    if date_order != "AUTO":
        formats += tuple(
            fmt.replace("%Y", "%y") for fmt in formats
        )

    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass

    return None



def possible_receipt_dates(text):
    """Return every valid interpretation of a full, four-digit-year date.

    Do not guess a century for two-digit years. Explicit ISO dates and
    month names have just one interpretation.
    """
    unambiguous = parse_date(text, date_order="AUTO")
    if unambiguous is not None:
        return [unambiguous]

    if not text:
        return []

    # Mirror the label/time cleanup performed by parse_date.
    cleaned = " ".join(text.strip().split())
    cleaned = re.sub(
        r"^(?:transaction date|purchase date|invoice date|date)\s*:\s*",
        "", cleaned, flags=re.I
    )
    cleaned = re.sub(
        r"(?:\s+|T)\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?$",
        "", cleaned, flags=re.I
    ).strip()

    if not re.fullmatch(r"\d{1,2}[-/.]\d{1,2}[-/.]\d{4}", cleaned):
        return []

    return sorted({
        value for order in ("MDY", "DMY")
        if (value := parse_date(cleaned, date_order=order)) is not None
    })

def normalize_description(description, quantity):
    if quantity is None:
        return description

    match = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s+(?:[x×]\s+)?(.+)",
        description, flags=re.I
    )
    if not match:
        return description

    prefix, name = match.groups()

    # Strip only a repeated quantity; avoid common product-size prefixes.
    if Decimal(prefix) != Decimal(str(quantity)):
        return description

    if re.match(
        r"^(?:in|inch|inches|cm|mm|m|oz|lb|kg|g|pack|layer)\b",
        name, flags=re.I
    ):
        return description

    return name.strip()


def choose_total(evidence):
    entries = list(evidence.total_candidates)
    if evidence.total is not None:
        entries.append(evidence.total)

    options = []

    for entry in entries:
        label = v1.label_key(entry.label.rstrip(":=").strip())
        amount = parse_money(entry.value)

        if amount is None:
            continue

        if evidence.document_type == "bank_statement":
            if evidence.transaction_count != 1 or label not in v1.BANK_LABELS:
                continue
            priority = 1

        elif label in FINAL_LABELS:
            priority = 3

        elif label in GENERAL_LABELS:
            priority = 2

        elif evidence.document_type == "card_slip" and label in v1.CARD_LABELS:
            priority = 1

        else:
            continue

        options.append((priority, amount))

    if not options:
        return None

    best_priority = max(priority for priority, _ in options)
    values = {amount for priority, amount in options if priority == best_priority}

    # Conflicting values with equal priority are ambiguous.
    return next(iter(values)) if len(values) == 1 else None


def convert_evidence(evidence, date_order=None, *, include_date_evidence=False):
    result = v1.convert_evidence(evidence)

    if evidence.document_type != "bank_statement" or evidence.transaction_count == 1:
        result["date"] = parse_date(evidence.date_text, date_order=date_order)

    result["total"] = choose_total(evidence)

    for item in result["items"]:
        item["description"] = normalize_description(
            item["description"], item["quantity"]
        )

    result = v1.ReceiptData.model_validate(result).model_dump()

    # Preserve the benchmark's existing output schema by default.
    # The application explicitly opts into extra date evidence.
    if include_date_evidence:
        usable = (
            evidence.document_type in ("itemized_receipt", "card_slip", "invoice")
            or (evidence.document_type == "bank_statement"
                and evidence.transaction_count == 1)
        )
        result["date_text"] = evidence.date_text if usable else None
        result["date_candidates"] = possible_receipt_dates(
            result["date_text"]
        )

    return result


def request_evidence(image_path, model=None):
    import ollama

    response = ollama.chat(
        model=model if model is not None else MODEL,
        messages=[
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": "Copy only visible, unambiguous evidence.",
                "images": [str(image_path)]
            }
        ],
        format=ReceiptEvidence.model_json_schema(),
        options={"temperature": 0}
    )
    return ReceiptEvidence.model_validate_json(response.message.content)


def extract_receipt(
    image_path, *, date_order=None, preprocess=None, model=None,
    include_date_evidence=False
):
    """Extract from a receipt; explicit settings override benchmark defaults."""
    if preprocess is None:
        preprocess = os.environ.get("REIMBURSE_PREPROCESS", "1") != "0"

    if not preprocess:
        evidence = request_evidence(image_path, model=model)
        return convert_evidence(
            evidence, date_order=date_order,
            include_date_evidence=include_date_evidence
        )

    with TemporaryDirectory() as directory:
        prepared = Path(directory) / "prepared.png"
        preprocess_receipt(image_path, prepared)
        evidence = request_evidence(prepared, model=model)
        return convert_evidence(
            evidence, date_order=date_order,
            include_date_evidence=include_date_evidence
        )
