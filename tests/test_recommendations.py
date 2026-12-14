import time
import unittest
from decimal import Decimal
from unittest.mock import patch

import app as app_module
from src.application.recommendations import RecommendationService
from src.domain.models import Product


def product(pid, name, color="blue", stock=5, price="10000"):
    return Product(pid, f"P{pid}", name, name, "MOSA", name.split()[0], color,
                   Decimal(price), stock, "", "", "")


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.products = [product(1, "gel pen"), product(2, "gel pen fine"),
                         product(3, "notebook paper", "red"), product(4, "gel pen", stock=0),
                         product(5, "gel pen", price="-1")]
        self.service = RecommendationService()

    def test_context_similarity_and_hard_eligibility(self):
        result, strategy = self.service.recommend(self.products, context_id=1)
        self.assertEqual(2, result[0]["product_id"])
        self.assertFalse({1, 4, 5} & {p["product_id"] for p in result})
        self.assertEqual("context", strategy)

    def test_dismissal_and_bounded_fallback(self):
        result, strategy = self.service.recommend(self.products, dismissed=[2], limit=2)
        self.assertLessEqual(len(result), 2)
        self.assertNotIn(2, [p["product_id"] for p in result])
        self.assertEqual("catalog", strategy)

    def test_expired_budget_uses_eligible_fallback(self):
        result, strategy = self.service.recommend(self.products, context_id=1, budget_ms=-1)
        self.assertEqual("timeout_fallback", strategy)
        self.assertFalse({1, 4, 5} & {p["product_id"] for p in result})

    def test_consent_isolation_opt_out_and_reenable(self):
        first, other = app_module.app.test_client(), app_module.app.test_client()
        with patch.object(app_module.repository, "list_active", return_value=self.products):
            self.assertFalse(first.post("/api/session/events", json={"product_id": 1, "kind": "view"}).get_json()["recorded"])
            first.post("/api/session/preferences", json={"personalization": True})
            first.post("/api/session/events", json={"product_id": 1, "kind": "view"})
            self.assertEqual("session", first.get("/api/recommendations").get_json()["strategy"])
            self.assertFalse(other.get("/api/recommendations").get_json()["personalization"])
            first.post("/api/session/preferences", json={"personalization": False})
            with first.session_transaction() as session:
                self.assertNotIn("recommendation_events", session)
                self.assertNotIn("recommendation_dismissed", session)
            first.post("/api/session/preferences", json={"personalization": True})
            self.assertEqual("catalog", first.get("/api/recommendations").get_json()["strategy"])

    def test_history_retention_and_future_signal_exclusion(self):
        client = app_module.app.test_client()
        with client.session_transaction() as session:
            session["personalization"] = True
            session["recommendation_events"] = [[1, "view", int(time.time()) - 1900], [1, "view", int(time.time()) + 100]]
        with patch.object(app_module.repository, "list_active", return_value=self.products):
            self.assertEqual("catalog", client.get("/api/recommendations").get_json()["strategy"])
            for _ in range(25):
                client.post("/api/session/events", json={"product_id": 1, "kind": "cart"})
        with client.session_transaction() as session:
            self.assertEqual(20, len(session["recommendation_events"]))

    def test_invalid_event_and_preference_types(self):
        client = app_module.app.test_client()
        self.assertEqual(400, client.post("/api/session/events", json={"product_id": True, "kind": "view"}).status_code)
        self.assertEqual(400, client.post("/api/session/preferences", json={"personalization": "yes"}).status_code)
        self.assertEqual(400, client.get("/api/recommendations?product_id=bad").status_code)


if __name__ == "__main__":
    unittest.main()
