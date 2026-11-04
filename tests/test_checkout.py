from __future__ import annotations

import copy
import unittest
from datetime import UTC, datetime
from decimal import Decimal

from src.application.checkout import CheckoutService
from src.domain.checkout import (
    CheckoutLineCommand,
    CheckoutProduct,
    CheckoutValidationError,
    ExistingOrder,
    IdempotencyConflictError,
    InsufficientStockError,
    PaymentMethod,
    PlaceOrderCommand,
    PriceChangedError,
)


FIXED_NOW = datetime(2026, 11, 4, 10, 0, tzinfo=UTC)


class FakeCheckoutStore:
    def __init__(self) -> None:
        self.products = {
            1: CheckoutProduct(1, "P01", "Bút gel", Decimal("6000.00"), True, 10),
            2: CheckoutProduct(2, "P02", "Sổ A5", Decimal("45000.00"), True, 1),
        }
        self.requests: dict[tuple[str, str], ExistingOrder] = {}
        self.lines: list[dict] = []
        self.reservations: list[dict] = []
        self.audits: list[dict] = []
        self.customers: dict[str, tuple[str, str]] = {}

    def find_request(self, customer_id, request_id):
        return self.requests.get((customer_id, request_id))

    def upsert_customer(self, customer_id, name, contact):
        self.customers[customer_id] = (name, contact)

    def get_product(self, product_id):
        return self.products.get(product_id)

    def create_order(self, **values):
        self.requests[(values["customer_id"], values["request_id"])] = ExistingOrder(
            order_id=values["order_id"],
            request_fingerprint=values["request_fingerprint"],
            status=values["status"],
            payment_status=values["payment_status"],
            total_amount=values["total_amount"],
            currency=values["currency"],
            created_at=values["created_at"],
        )

    def save_line(self, **values):
        self.lines.append(values)

    def reserve(self, **values):
        product = self.products[values["product_id"]]
        if product.available < values["quantity"]:
            raise InsufficientStockError(product.product_id)
        self.products[product.product_id] = CheckoutProduct(
            product.product_id,
            product.product_code,
            product.name,
            product.current_price,
            product.active,
            product.available - values["quantity"],
        )
        self.reservations.append(values)

    def audit(self, **values):
        self.audits.append(values)


class FakeUnitOfWork:
    def __init__(self, store: FakeCheckoutStore) -> None:
        self.store = store
        self.snapshot = None
        self.committed = False
        self.rolled_back = False

    def __enter__(self):
        self.snapshot = copy.deepcopy(self.store.__dict__)
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is None:
            self.committed = True
        else:
            self.store.__dict__.clear()
            self.store.__dict__.update(self.snapshot)
            self.rolled_back = True
        return False


class FakeUnitOfWorkFactory:
    def __init__(self, store: FakeCheckoutStore) -> None:
        self.store = store
        self.instances: list[FakeUnitOfWork] = []

    def __call__(self):
        instance = FakeUnitOfWork(self.store)
        self.instances.append(instance)
        return instance


def command(
    *,
    request_id="request-0001",
    payment_method=PaymentMethod.COD,
    lines=None,
    address="Số 1 Trần Phú, Hà Nội",
):
    return PlaceOrderCommand(
        customer_id="00000000-0000-0000-0000-000000000001",
        customer_name="Lê Tuấn Dương",
        contact="duong@example.com",
        shipping_address=address,
        payment_method=payment_method,
        request_id=request_id,
        lines=tuple(lines or [CheckoutLineCommand(1, 2, Decimal("6000.00"))]),
    )


class CheckoutServiceTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeCheckoutStore()
        self.factory = FakeUnitOfWorkFactory(self.store)
        self.service = CheckoutService(self.factory, clock=lambda: FIXED_NOW)

    def test_cod_order_reserves_stock_and_snapshots_price(self):
        result = self.service.place_order(command())

        self.assertEqual("CONFIRMED", result.status)
        self.assertEqual("UNPAID", result.payment_status)
        self.assertEqual(Decimal("12000.00"), result.total_amount)
        self.assertEqual(8, self.store.products[1].available)
        self.assertEqual(1, len(self.store.lines))
        self.assertEqual(1, len(self.store.reservations))
        self.assertTrue(self.factory.instances[-1].committed)

    def test_duplicate_lines_are_aggregated_before_reservation(self):
        result = self.service.place_order(
            command(
                lines=[
                    CheckoutLineCommand(1, 1, Decimal("6000")),
                    CheckoutLineCommand(1, 2, Decimal("6000.00")),
                ]
            )
        )

        self.assertEqual(Decimal("18000.00"), result.total_amount)
        self.assertEqual(3, self.store.reservations[0]["quantity"])
        self.assertEqual(1, len(self.store.lines))

    def test_same_request_returns_same_order_without_reserving_twice(self):
        first = self.service.place_order(command())
        second = self.service.place_order(command())

        self.assertEqual(first.order_id, second.order_id)
        self.assertTrue(second.replayed)
        self.assertEqual(8, self.store.products[1].available)
        self.assertEqual(1, len(self.store.reservations))

    def test_same_request_with_different_content_is_rejected(self):
        self.service.place_order(command())

        with self.assertRaises(IdempotencyConflictError):
            self.service.place_order(command(address="Số 2 Trần Phú, Hà Nội"))

    def test_price_change_rolls_back_customer_and_order(self):
        with self.assertRaises(PriceChangedError):
            self.service.place_order(
                command(lines=[CheckoutLineCommand(1, 1, Decimal("5000.00"))])
            )

        self.assertEqual({}, self.store.customers)
        self.assertEqual({}, self.store.requests)
        self.assertTrue(self.factory.instances[-1].rolled_back)

    def test_one_insufficient_line_rolls_back_all_reservations(self):
        with self.assertRaises(InsufficientStockError):
            self.service.place_order(
                command(
                    lines=[
                        CheckoutLineCommand(1, 2, Decimal("6000.00")),
                        CheckoutLineCommand(2, 2, Decimal("45000.00")),
                    ]
                )
            )

        self.assertEqual(10, self.store.products[1].available)
        self.assertEqual([], self.store.reservations)
        self.assertEqual({}, self.store.requests)

    def test_prepaid_order_stays_pending(self):
        result = self.service.place_order(command(payment_method=PaymentMethod.PREPAID))

        self.assertEqual("PENDING_PAYMENT", result.status)
        self.assertEqual("PENDING", result.payment_status)

    def test_boolean_quantity_is_rejected(self):
        with self.assertRaises(CheckoutValidationError):
            CheckoutLineCommand.from_values(1, True, "6000")


if __name__ == "__main__":
    unittest.main()
