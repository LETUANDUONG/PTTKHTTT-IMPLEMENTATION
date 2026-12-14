import unittest
from decimal import Decimal
from unittest.mock import patch

import app as app_module
from src.application.search import RankingService, normalize
from src.domain.models import Product, SearchRequest


class SearchTests(unittest.TestCase):
    def test_vietnamese_d_stroke_matches_ascii_query(self):
        product = Product(1, "P1", "Desk supplies", "Đồ dùng bàn", "MOSA",
                          "do-ban", "blue", Decimal("10000"), 3, "", "", "")
        result = RankingService().rank([product], SearchRequest("text", "do dung ban"))
        self.assertEqual([1], [item["product_id"] for item in result])
        self.assertEqual("do dung ban", normalize("Đồ dùng bàn"))

    def test_unsupported_mode_is_client_error(self):
        with patch.object(app_module.reservation_lifecycle, "expire_due") as expire:
            response = app_module.app.test_client().post("/api/search/unknown", json={"query": "pen"})
        self.assertEqual(400, response.status_code)
        expire.assert_not_called()

    def test_non_object_or_non_text_query_is_rejected(self):
        with patch.object(app_module.reservation_lifecycle, "expire_due"):
            client = app_module.app.test_client()
            for payload in [["pen"], {"query": ["pen"]}, {"query": None}]:
                with self.subTest(payload=payload):
                    self.assertEqual(400, client.post("/api/search/text", json=payload).status_code)


if __name__ == "__main__":
    unittest.main()
