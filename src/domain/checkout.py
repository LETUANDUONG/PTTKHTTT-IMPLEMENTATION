from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum


class OrderStatus(StrEnum):
    CONFIRMED = "CONFIRMED"
    PENDING_PAYMENT = "PENDING_PAYMENT"


class PaymentStatus(StrEnum):
    UNPAID = "UNPAID"
    PENDING = "PENDING"


class PaymentMethod(StrEnum):
    COD = "COD"
    PREPAID = "PREPAID"


class CheckoutError(Exception):
    """Base class for errors that can be safely translated at the API boundary."""


class CheckoutValidationError(CheckoutError):
    pass


class CheckoutNotFoundError(CheckoutError):
    pass


class PriceChangedError(CheckoutError):
    def __init__(self, product_id: int, current_price: Decimal) -> None:
        self.product_id = product_id
        self.current_price = current_price
        super().__init__("Giá sản phẩm đã thay đổi. Vui lòng xác nhận lại giỏ hàng.")


class InsufficientStockError(CheckoutError):
    def __init__(self, product_id: int) -> None:
        self.product_id = product_id
        super().__init__("Sản phẩm không còn đủ số lượng để đặt.")


class IdempotencyConflictError(CheckoutError):
    pass


def money(value: object) -> Decimal:
    """Return a non-negative currency amount rounded to two decimal places."""
    if isinstance(value, bool):
        raise CheckoutValidationError("Giá tiền không hợp lệ.")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise CheckoutValidationError("Giá tiền không hợp lệ.") from error
    if not amount.is_finite() or amount < 0:
        raise CheckoutValidationError("Giá tiền không hợp lệ.")
    return amount.quantize(Decimal("0.01"))


def positive_quantity(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise CheckoutValidationError("Số lượng phải là số nguyên dương.")
    if value > 99:
        raise CheckoutValidationError("Mỗi sản phẩm được đặt tối đa 99 đơn vị.")
    return value


@dataclass(frozen=True)
class CheckoutLineCommand:
    product_id: int
    quantity: int
    confirmed_unit_price: Decimal

    @classmethod
    def from_values(
        cls,
        product_id: object,
        quantity: object,
        confirmed_unit_price: object,
    ) -> "CheckoutLineCommand":
        if isinstance(product_id, bool) or not isinstance(product_id, int) or product_id <= 0:
            raise CheckoutValidationError("Mã sản phẩm không hợp lệ.")
        return cls(
            product_id=product_id,
            quantity=positive_quantity(quantity),
            confirmed_unit_price=money(confirmed_unit_price),
        )


@dataclass(frozen=True)
class PlaceOrderCommand:
    customer_id: str
    customer_name: str
    contact: str
    shipping_address: str
    payment_method: PaymentMethod
    request_id: str
    lines: tuple[CheckoutLineCommand, ...]


@dataclass(frozen=True)
class CheckoutProduct:
    product_id: int
    product_code: str
    name: str
    current_price: Decimal
    active: bool
    available: int


@dataclass(frozen=True)
class ExistingOrder:
    order_id: str
    request_fingerprint: str
    status: str
    payment_status: str
    total_amount: Decimal
    currency: str
    created_at: datetime


@dataclass(frozen=True)
class CheckoutResult:
    order_id: str
    status: str
    payment_status: str
    total_amount: Decimal
    currency: str
    created_at: datetime
    replayed: bool = False

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "status": self.status,
            "payment_status": self.payment_status,
            "total_amount": float(self.total_amount),
            "currency": self.currency,
            "created_at": self.created_at.isoformat(),
            "replayed": self.replayed,
        }
