from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from types import TracebackType
from typing import Protocol

from src.domain.checkout import CheckoutProduct, ExistingOrder


class CheckoutStore(Protocol):
    def find_request(self, customer_id: str, request_id: str) -> ExistingOrder | None: ...

    def upsert_customer(self, customer_id: str, name: str, contact: str) -> None: ...

    def get_product(self, product_id: int) -> CheckoutProduct | None: ...

    def create_order(
        self,
        *,
        order_id: str,
        customer_id: str,
        request_id: str,
        request_fingerprint: str,
        status: str,
        payment_status: str,
        payment_method: str,
        shipping_address: str,
        total_amount: Decimal,
        currency: str,
        created_at: datetime,
    ) -> None: ...

    def save_line(
        self,
        *,
        order_id: str,
        product: CheckoutProduct,
        quantity: int,
        unit_price: Decimal,
        currency: str,
    ) -> None: ...

    def reserve(
        self,
        *,
        order_id: str,
        product_id: int,
        quantity: int,
        expires_at: datetime,
    ) -> None: ...

    def audit(
        self,
        *,
        actor_id: str,
        action: str,
        target_type: str,
        target_id: str,
        outcome: str,
    ) -> None: ...


class UnitOfWork(Protocol):
    store: CheckoutStore

    def __enter__(self) -> "UnitOfWork": ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None: ...


class UnitOfWorkFactory(Protocol):
    def __call__(self) -> UnitOfWork: ...


class ReservationMaintenancePort(Protocol):
    def expire_pending(self, now: datetime) -> int: ...
