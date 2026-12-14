import os
import uuid
import time
from pathlib import Path

from flask import Flask, jsonify, render_template, request, session
from PIL import UnidentifiedImageError
from werkzeug.exceptions import HTTPException

from src.application.checkout import CheckoutService
from src.application.reservations import ReservationLifecycleService
from src.application.search import DominantColorImageEncoder, RankingService, SearchOrchestrator
from src.application.recommendations import RecommendationService
from src.domain.checkout import (
    CheckoutLineCommand,
    CheckoutNotFoundError,
    CheckoutValidationError,
    IdempotencyConflictError,
    InsufficientStockError,
    PaymentMethod,
    PlaceOrderCommand,
    PriceChangedError,
)
from src.domain.models import SearchRequest
from src.infrastructure.checkout_store import (
    OrderQueryRepository,
    SqlServerReservationMaintenance,
    SqlServerUnitOfWorkFactory,
)
from src.infrastructure.database import SqlServerConnectionFactory
from src.infrastructure.product_repository import ProductRepository


BASE_DIR = Path(__file__).resolve().parent
app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config["SECRET_KEY"] = os.getenv(
    "APP_SECRET_KEY",
    "development-only-change-this-secret-before-deployment",
)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

connection_factory = SqlServerConnectionFactory()
repository = ProductRepository(connection_factory)
orchestrator = SearchOrchestrator(repository, RankingService(), DominantColorImageEncoder())
checkout_service = CheckoutService(
    SqlServerUnitOfWorkFactory(connection_factory),
    currency=os.getenv("APP_CURRENCY", "VND"),
)
order_queries = OrderQueryRepository(connection_factory)
reservation_lifecycle = ReservationLifecycleService(
    SqlServerReservationMaintenance(connection_factory)
)
recommendation_service = RecommendationService()


@app.route("/api/session/preferences", methods=["GET", "POST"])
def session_preferences():
    if request.method == "POST":
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or type(payload.get("personalization")) is not bool:
            return jsonify({"error": "Lựa chọn cá nhân hóa phải là true hoặc false."}), 400
        session["personalization"] = payload["personalization"]
        # Every preference change starts a clean profile, including disable/delete.
        session.pop("recommendation_events", None)
        session.pop("recommendation_dismissed", None)
    return jsonify({"personalization": session.get("personalization", False),
                    "event_count": len(session.get("recommendation_events", []))})


@app.post("/api/session/events")
def session_event():
    payload = request.get_json(silent=True)
    if (not isinstance(payload, dict)
            or type(payload.get("product_id")) is not int
            or not isinstance(payload.get("kind"), str)
            or payload["kind"] not in {"view", "cart", "dismiss"}):
        return jsonify({"error": "Tương tác sản phẩm không hợp lệ."}), 400
    if not session.get("personalization", False):
        return jsonify({"recorded": False})
    pid, kind = payload["product_id"], payload["kind"]
    if pid not in {p.product_id for p in repository.list_active("")}:
        return jsonify({"error": "Sản phẩm không tồn tại."}), 404
    if kind == "dismiss":
        session["recommendation_dismissed"] = list(dict.fromkeys([*session.get("recommendation_dismissed", []), pid]))[-20:]
    else:
        now = int(time.time())
        events = [e for e in session.get("recommendation_events", []) if now-1800 <= e[2] <= now]
        session["recommendation_events"] = [*events, [pid, kind, now]][-20:]
    return jsonify({"recorded": True})


@app.get("/api/recommendations")
def recommendations():
    raw_context = request.args.get("product_id", "")
    try:
        context_id = int(raw_context) if raw_context else None
        if context_id is not None and context_id <= 0:
            raise ValueError
    except ValueError:
        return jsonify({"error": "Mã sản phẩm không hợp lệ."}), 400
    allowed = session.get("personalization", False)
    now = int(time.time())
    events = [e for e in session.get("recommendation_events", []) if now-1800 <= e[2] <= now] if allowed else []
    dismissed = session.get("recommendation_dismissed", []) if allowed else []
    results, strategy = recommendation_service.recommend(repository.list_active(""), context_id, events, dismissed)
    return jsonify({"request_id": str(uuid.uuid4()), "personalization": allowed,
                    "strategy": strategy, "results": results, "count": len(results)})


def guest_customer_id() -> str:
    customer_id = session.get("customer_id")
    if not customer_id:
        customer_id = str(uuid.uuid4())
        session["customer_id"] = customer_id
    return customer_id


@app.after_request
def disable_api_cache(response):
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


@app.get("/")
def home():
    return render_template("index.html", currency=os.getenv("APP_CURRENCY", "VND"))


@app.get("/favicon.ico")
def favicon():
    return "", 204


@app.get("/api/health")
def health():
    with connection_factory.connect() as connection:
        connection.cursor().execute("SELECT 1").fetchval()
    return jsonify({"status": "ok", "database": "connected"})


@app.get("/api/home")
def home_data():
    reservation_lifecycle.expire_due()
    result = orchestrator.search(SearchRequest(mode="text", limit=100))
    return jsonify(
        {
            "categories": repository.categories(),
            "products": result["results"],
            "currency": os.getenv("APP_CURRENCY", "VND"),
        }
    )


@app.post("/api/search/<mode>")
def search(mode: str):
    if mode not in SearchOrchestrator.VALID_MODES:
        return jsonify({"error": "Chế độ tìm kiếm không hợp lệ."}), 400
    reservation_lifecycle.expire_due()
    if mode == "image":
        upload = request.files.get("image")
        if not upload or not upload.filename:
            return jsonify({"error": "Vui lòng chọn một ảnh sản phẩm."}), 400
        if upload.mimetype not in {"image/jpeg", "image/png", "image/webp"}:
            return jsonify({"error": "Chỉ hỗ trợ JPG, PNG hoặc WebP."}), 400
        try:
            return jsonify(
                orchestrator.search_image(
                    upload.read(),
                    request.form.get("query", "").strip(),
                    request.form.get("category", "").strip(),
                )
            )
        except UnidentifiedImageError:
            return jsonify({"error": "Tệp tải lên không phải ảnh hợp lệ."}), 400

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Dữ liệu tìm kiếm phải là một đối tượng JSON."}), 400
    if not isinstance(payload.get("query"), str):
        return jsonify({"error": "Nội dung tìm kiếm phải là văn bản."}), 400
    query = payload["query"].strip()
    if not query:
        return jsonify({"error": "Vui lòng nhập nội dung tìm kiếm."}), 400
    return jsonify(
        orchestrator.search(
            SearchRequest(
                mode=mode,
                query=query,
                category=str(payload.get("category", "")).strip(),
            )
        )
    )


@app.post("/api/checkout")
def checkout():
    reservation_lifecycle.expire_due()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise CheckoutValidationError("Dữ liệu đặt hàng không hợp lệ.")
    raw_lines = payload.get("lines")
    if not isinstance(raw_lines, list):
        raise CheckoutValidationError("Danh sách sản phẩm không hợp lệ.")
    try:
        payment_method = PaymentMethod(str(payload.get("payment_method", "COD")).upper())
    except ValueError as error:
        raise CheckoutValidationError("Phương thức thanh toán không hợp lệ.") from error

    lines = []
    for item in raw_lines:
        if not isinstance(item, dict):
            raise CheckoutValidationError("Một dòng giỏ hàng không hợp lệ.")
        lines.append(
            CheckoutLineCommand.from_values(
                item.get("product_id"),
                item.get("quantity"),
                item.get("confirmed_unit_price"),
            )
        )

    result = checkout_service.place_order(
        PlaceOrderCommand(
            customer_id=guest_customer_id(),
            customer_name=str(payload.get("customer_name", "")),
            contact=str(payload.get("contact", "")),
            shipping_address=str(payload.get("shipping_address", "")),
            payment_method=payment_method,
            request_id=str(payload.get("request_id", "")),
            lines=tuple(lines),
        )
    )
    return jsonify(result.to_dict()), 200 if result.replayed else 201


@app.get("/api/orders/<order_id>")
def order_detail(order_id: str):
    try:
        normalized_id = str(uuid.UUID(order_id))
    except ValueError:
        return jsonify({"error": "Mã đơn hàng không hợp lệ."}), 400
    order = order_queries.get_for_customer(normalized_id, guest_customer_id())
    if order is None:
        return jsonify({"error": "Không tìm thấy đơn hàng trong phiên hiện tại."}), 404
    return jsonify(order)


@app.errorhandler(413)
def file_too_large(_error):
    return jsonify({"error": "Ảnh vượt quá giới hạn 8 MB."}), 413


@app.errorhandler(HTTPException)
def http_error(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": error.description}), error.code
    return error


@app.errorhandler(CheckoutValidationError)
def checkout_validation_error(error):
    return jsonify({"error": str(error), "code": "VALIDATION_ERROR"}), 400


@app.errorhandler(CheckoutNotFoundError)
def checkout_not_found(error):
    return jsonify({"error": str(error), "code": "PRODUCT_NOT_FOUND"}), 404


@app.errorhandler(PriceChangedError)
def checkout_price_changed(error):
    return jsonify(
        {
            "error": str(error),
            "code": "PRICE_CHANGED",
            "product_id": error.product_id,
            "current_price": float(error.current_price),
        }
    ), 409


@app.errorhandler(InsufficientStockError)
def checkout_insufficient_stock(error):
    return jsonify(
        {
            "error": str(error),
            "code": "INSUFFICIENT_STOCK",
            "product_id": error.product_id,
        }
    ), 409


@app.errorhandler(IdempotencyConflictError)
def checkout_idempotency_conflict(error):
    return jsonify({"error": str(error), "code": "IDEMPOTENCY_CONFLICT"}), 409


@app.errorhandler(Exception)
def unexpected_error(error):
    app.logger.exception(error)
    return jsonify({"error": "Không thể xử lý yêu cầu. Hãy kiểm tra kết nối SQL Server."}), 500


if __name__ == "__main__":
    app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5050")),
        debug=False,
    )

