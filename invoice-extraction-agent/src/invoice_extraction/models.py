"""Invoice schema. Money is integer cents, copied as printed (never computed by the model)."""
from pydantic import BaseModel, Field

Cents = Field(None, description="cents, as printed")


class Line(BaseModel):
    description: str | None = None
    quantity: float | None = None
    unit_price: int | None = Cents
    amount: int | None = Cents


class Invoice(BaseModel):
    invoice_number: str | None = None
    vendor: str | None = None
    invoice_date: str | None = Field(None, description="YYYY-MM-DD")
    due_date: str | None = Field(None, description="YYYY-MM-DD")
    currency: str | None = Field(None, description="3-letter code")
    line_items: list[Line] = []
    subtotal: int | None = Cents
    tax: int | None = Cents
    shipping: int | None = Cents
    discount: int | None = Field(None, description="cents, positive number")
    total: int | None = Cents


def _strip(o):
    """Drop 'title' noise from the JSON schema to save tokens."""
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items() if k != "title"}
    return [_strip(v) for v in o] if isinstance(o, list) else o


TOOL = {
    "name": "record_invoice",
    "description": "Record the invoice fields.",
    "input_schema": _strip(Invoice.model_json_schema()),
}
