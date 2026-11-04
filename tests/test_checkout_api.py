from __future__ import annotations

import unittest
import sys
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

sys.modules.setdefault(
    "pyodbc",
    SimpleNamespace(connect=lambda *args, **kwargs: None, Error=Exception),
)

import app as app_module
from src.domain.checkout import CheckoutResult


class FakeCheckoutService:
    def __init__(self) -> None:
        self.commands = []

    def place_order(self, command):
        self.commands.append(command)
        return CheckoutResult(
            order_id="11111111-1111-1111-1111-111111111111",
            status="CONFIRMED",
            payment_status="UNPAID",
            total_amount=command.lines[0].confirmed_unit_price * command.lines[0].quantity,
            currency="VND",
            created_at=datetime(2026, 11, 4, 10, 0, tzinfo=UTC),
        )


class FakeReservationLifecycle:
    def __init__(self) -> None:
        self.calls = 0

    def expire_due(self):
        self.calls += 1
        return 0


class CheckoutApiTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = app_module.app.test_client()
        self.service = FakeCheckoutService()
        self.patcher = patch.object(app_module, "checkout_service", self.service)
        self.reservation_patcher = patch.object(
            app_module,
            "reservation_lifecycle",
            FakeReservationLifecycle(),
        )
        self.patcher.start()
        self.reservation_patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.reservation_patcher.stop()

    @staticmethod
    def payload(request_id="request-api-01"):
        return {
            "request_id": request_id,
            "customer_name": "Lê Tuấn Dương",
            "contact": "duong@example.com",
            "shipping_address": "Số 1 Trần Phú, Hà Nội",
            "payment_method": "COD",
            "lines": [
                {"product_id": 1, "quantity": 2, "confirmed_unit_price": 6000}
            ],
        }

    def test_checkout_route_creates_signed_guest_identity(self):
        first = self.client.post("/api/checkout", json=self.payload())
        second = self.client.post("/api/checkout", json=self.payload("request-api-02"))

        self.assertEqual(201, first.status_code)
        self.assertEqual("CONFIRMED", first.get_json()["status"])
        self.assertEqual(
            self.service.commands[0].customer_id,
            self.service.commands[1].customer_id,
        )

    def test_checkout_route_rejects_invalid_payment_method(self):
        payload = self.payload()
        payload["payment_method"] = "cash-from-browser"

        response = self.client.post("/api/checkout", json=payload)

        self.assertEqual(400, response.status_code)
        self.assertEqual("VALIDATION_ERROR", response.get_json()["code"])

    def test_checkout_route_rejects_boolean_quantity(self):
        payload = self.payload()
        payload["lines"][0]["quantity"] = True

        response = self.client.post("/api/checkout", json=payload)

        self.assertEqual(400, response.status_code)
        self.assertEqual("VALIDATION_ERROR", response.get_json()["code"])


if __name__ == "__main__":
    unittest.main()
