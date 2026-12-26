from pydantic import BaseModel, ConfigDict, StringConstraints
from typing import Literal, Annotated


DateString = Annotated[
    str,
    StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
]


class ReimbursementRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    request_id: str | None
    claimant_name: str | None
    amount: float | None
    currency: str | None
    expense_date: DateString | None
    submission_date: DateString | None
    category: str | None
    purpose: str | None

    receipt_type: Literal[
        "itemized",
        "card_slip",
        "other",
        "none"
    ] | None


class ReceiptItem(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    description: str
    quantity: float | None
    amount: float | None


class ReceiptData(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    document_type: Literal[
        "itemized_receipt",
        "card_slip",
        "bank_statement",
        "invoice",
        "other"
    ] | None

    merchant: str | None
    date: DateString | None
    currency: str | None
    subtotal: float | None
    tax: float | None
    total: float | None

    items: list[ReceiptItem]