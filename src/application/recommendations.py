"""Content similarity with an optional, bounded current-session profile.

No model downloads, customer accounts, or cross-session behavioral database.
Scores are cosine similarity, not purchase probabilities.
"""
import math
import time
from collections import Counter

from src.application.search import normalize


class RecommendationService:
    def recommend(self, products, context_id=None, events=(), dismissed=(), limit=6, budget_ms=500):
        started = time.perf_counter()
        catalog = {p.product_id: p for p in products}
        excluded = set(dismissed) | ({context_id} if context_id else set())
        candidates = [p for p in products if p.stock > 0 and p.price >= 0 and p.product_id not in excluded]
        candidates.sort(key=lambda p: (-p.stock, p.price, p.product_id))

        def fallback(reason):
            return [p.to_dict(0, [reason]) for p in candidates[:limit]]

        if not candidates:
            return [], "empty"
        documents = {}
        for p in products:
            # Repeat discriminative fields; descriptions contribute once.
            documents[p.product_id] = Counter(normalize(" ".join(filter(None, [
                p.name_vi, p.name, p.category, p.category, p.brand,
                p.color, p.color, p.description_vi, p.description,
            ]))).split())
        df = Counter(token for doc in documents.values() for token in doc)
        vectors = {}
        for pid, doc in documents.items():
            vector = {t: (1 + math.log(n)) * (math.log((1 + len(documents)) / (1 + df[t])) + 1)
                      for t, n in doc.items()}
            length = math.sqrt(sum(v*v for v in vector.values())) or 1
            vectors[pid] = {t: v / length for t, v in vector.items()}

        profile = Counter()
        if context_id in vectors:
            profile.update({t: 3*v for t, v in vectors[context_id].items()})
        for pid, kind, _timestamp in events:
            if pid in vectors:
                weight = 2 if kind == "cart" else 1
                profile.update({t: weight*v for t, v in vectors[pid].items()})
        length = math.sqrt(sum(v*v for v in profile.values()))
        if not length:
            return fallback("Sản phẩm còn hàng trong catalog"), "catalog"

        ranked = []
        for product in candidates:
            if (time.perf_counter() - started) * 1000 > budget_ms:
                return fallback("Gợi ý dự phòng từ catalog còn hàng"), "timeout_fallback"
            score = sum(v * profile.get(t, 0) for t, v in vectors[product.product_id].items()) / length
            if score > 0:
                reason = "Tương tự sản phẩm đang xem" if context_id in catalog else "Phù hợp tương tác trong phiên này"
                ranked.append(product.to_dict(score, [reason]))
        ranked.sort(key=lambda p: (-p["score"], -p["stock"], p["product_id"]))
        return (ranked[:limit], "session" if events else "context") if ranked else (fallback("Sản phẩm còn hàng trong catalog"), "catalog")
