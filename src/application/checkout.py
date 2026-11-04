from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from src.application.ports import UnitOfWorkFactory
from src.domain.checkout import (
    CheckoutLineCommand,
    CheckoutNotFoundError,
    CheckoutResult,
    CheckoutValidationError,
    IdempotencyConflictError,
    InsufficientStockError,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    PlaceOrderCommand,
    PriceChangedError,
)


class CheckoutService:
    REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        *,
        currency: str = "VND",
        reservation_minutes: int = 15,
        clock=lambda: datetime.now(UTC),
    ) -> None:
        self.unit_of_work_factory = unit_of_work_factory
        self.currency = currency.upper()
        self.reservation_minutes = reservation_minutes
        self.clock = clock

    def place_order(self, command: PlaceOrderCommand) -> CheckoutResult:
        command = self._validate_and_normalize(command)
        fingerprint = self._fingerprint(command)
        created_at = self.clock()
        order_id = str(uuid.uuid4())

        with self.unit_of_work_factory() as unit_of_work:
            store = unit_of_work.store
            existing = store.find_request(command.customer_id, command.request_id)
            if existing:
                if existing.request_fingerprint != fingerprint:
                    raise IdempotencyConflictError(
                        "Mã gửi lại đã được dùng cho một nội dung đơn hàng khác."
                    )
                return CheckoutResult(
                    order_id=existing.order_id,
                    status=existing.status,
                    payment_status=existing.payment_status,
                    total_amount=existing.total_amount,
                    currency=existing.currency,
                    created_at=existing.created_at,
                    replayed=True,
                )

            store.upsert_customer(
                command.customer_id,
                command.customer_name,
                command.contact,
            )

            products = []
            total = Decimal("0.00")
            for line in command.lines:
                product = store.get_product(line.product_id)
                if product is None or not product.active:
                    raise CheckoutNotFoundError("Sản phẩm không tồn tại hoặc đã ngừng bán.")
                if product.current_price != line.confirmed_unit_price:
                    raise PriceChangedError(product.product_id, product.current_price)
                if product.available < line.quantity:
                    raise InsufficientStockError(product.product_id)
                total += product.current_price * line.quantity
                products.append((product, line))

            if command.payment_method is PaymentMethod.COD:
                status = OrderStatus.CONFIRMED
                payment_status = PaymentStatus.UNPAID
            else:
                status = OrderStatus.PENDING_PAYMENT
                payment_status = PaymentStatus.PENDING

            store.create_order(
                order_id=order_id,
                customer_id=command.customer_id,
                request_id=command.request_id,
                request_fingerprint=fingerprint,
                status=status.value,
                payment_status=payment_status.value,
                payment_method=command.payment_method.value,
                shipping_address=command.shipping_address,
                total_amount=total,
                currency=self.currency,
                created_at=created_at,
            )
            expires_at = created_at + timedelta(minutes=self.reservation_minutes)
            for product, line in products:
                store.save_line(
                    order_id=order_id,
                    product=product,
                    quantity=line.quantity,
                    unit_price=product.current_price,
                    currency=self.currency,
                )
                store.reserve(
                    order_id=order_id,
                    product_id=product.product_id,
                    quantity=line.quantity,
                    expires_at=expires_at,
                )
            store.audit(
                actor_id=command.customer_id,
                action="PLACE_ORDER",
                target_type="ORDER",
                target_id=order_id,
                outcome="SUCCESS",
            )

        return CheckoutResult(
            order_id=order_id,
            status=status.value,
            payment_status=payment_status.value,
            total_amount=total,
            currency=self.currency,
            created_at=created_at,
        )

    def _validate_and_normalize(self, command: PlaceOrderCommand) -> PlaceOrderCommand:
        if not command.customer_id or len(command.customer_id) > 64:
            raise CheckoutValidationError("Phiên khách hàng không hợp lệ.")
        if not self.REQUEST_ID_PATTERN.fullmatch(command.request_id):
            raise CheckoutValidationError("Mã gửi lại không hợp lệ.")
        name = " ".join(command.customer_name.split())
        contact = " ".join(command.contact.split())
        address = " ".join(command.shipping_address.split())
        if not 2 <= len(name) <= 120:
            raise CheckoutValidationError("Họ tên phải có từ 2 đến 120 ký tự.")
        if not 5 <= len(contact) <= 120:
            raise CheckoutValidationError("Thông tin liên hệ phải có từ 5 đến 120 ký tự.")
        if not 8 <= len(address) <= 500:
            raise CheckoutValidationError("Địa chỉ giao hàng phải có từ 8 đến 500 ký tự.")
        if not command.lines:
            raise CheckoutValidationError("Giỏ hàng đang trống.")
        if len(command.lines) > 50:
            raise CheckoutValidationError("Giỏ hàng có quá nhiều sản phẩm.")

        quantities: dict[int, int] = {}
        prices: dict[int, Decimal] = {}
        for line in command.lines:
            normalized = CheckoutLineCommand.from_values(
                line.product_id,
                line.quantity,
                line.confirmed_unit_price,
            )
            if normalized.product_id in prices and prices[normalized.product_id] != normalized.confirmed_unit_price:
                raise CheckoutValidationError("Một sản phẩm có nhiều mức giá xác nhận khác nhau.")
            prices[normalized.product_id] = normalized.confirmed_unit_price
            quantities[normalized.product_id] = quantities.get(normalized.product_id, 0) + normalized.quantity
            if quantities[normalized.product_id] > 99:
                raise CheckoutValidationError("Mỗi sản phẩm được đặt tối đa 99 đơn vị.")

        lines = tuple(
            CheckoutLineCommand(product_id, quantities[product_id], prices[product_id])
            for product_id in sorted(quantities)
        )
        return replace(
            command,
            customer_name=name,
            contact=contact,
            shipping_address=address,
            lines=lines,
        )

    @staticmethod
    def _fingerprint(command: PlaceOrderCommand) -> str:
        payload = {
            "customer_id": command.customer_id,
            "customer_name": command.customer_name,
            "contact": command.contact,
            "shipping_address": command.shipping_address,
            "payment_method": command.payment_method.value,
            "lines": [
                {
                    "product_id": line.product_id,
                    "quantity": line.quantity,
                    "confirmed_unit_price": format(line.confirmed_unit_price, ".2f"),
                }
                for line in command.lines
            ],
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
