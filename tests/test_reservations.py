import unittest
from datetime import UTC, datetime

from src.application.reservations import ReservationLifecycleService


class FakeMaintenance:
    def __init__(self):
        self.received = None

    def expire_pending(self, now):
        self.received = now
        return 3


class ReservationLifecycleTests(unittest.TestCase):
    def test_expiry_uses_application_clock_and_returns_affected_orders(self):
        now = datetime(2026, 11, 4, 11, 30, tzinfo=UTC)
        maintenance = FakeMaintenance()
        service = ReservationLifecycleService(maintenance, clock=lambda: now)

        count = service.expire_due()

        self.assertEqual(3, count)
        self.assertEqual(now, maintenance.received)


if __name__ == "__main__":
    unittest.main()
