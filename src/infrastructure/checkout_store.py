from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from types import TracebackType
from uuid import UUID

from src.domain.checkout import (
    CheckoutProduct,
    ExistingOrder,
    InsufficientStockError,
)
from src.infrastructure.database import SqlServerConnectionFactory


class SqlServerCheckoutStore:
    def __init__(self, connection) -> None:
        self.connection = connection

    def find_request(self, customer_id: str, request_id: str) -> ExistingOrder | None:
        row = self.connection.cursor().execute(
            """
            SELECT OrderId, RequestFingerprint, Status, PaymentStatus,
                   TotalAmount, Currency, CreatedAt
            FROM dbo.Orders WITH (UPDLOCK, HOLDLOCK)
            WHERE CustomerId = CONVERT(uniqueidentifier, ?) AND RequestId = ?
            """,
            customer_id,
            request_id,
        ).fetchone()
        if row is None:
            return None
        return ExistingOrder(
            order_id=str(UUID(str(row.OrderId))),
            request_fingerprint=row.RequestFingerprint,
            status=row.Status,
            payment_status=row.PaymentStatus,
            total_amount=Decimal(row.TotalAmount),
            currency=row.Currency,
            created_at=row.CreatedAt,
        )

    def upsert_customer(self, customer_id: str, name: str, contact: str) -> None:
        self.connection.cursor().execute(
            """
            UPDATE dbo.Customers WITH (UPDLOCK, SERIALIZABLE)
               SET Name = ?, Contact = ?, UpdatedAt = SYSUTCDATETIME()
             WHERE CustomerId = CONVERT(uniqueidentifier, ?);
            IF @@ROWCOUNT = 0
                INSERT INTO dbo.Customers (CustomerId, Name, Contact)
                VALUES (CONVERT(uniqueidentifier, ?), ?, ?);
            """,
            name,
            contact,
            customer_id,
            customer_id,
            name,
            contact,
        )

    def get_product(self, product_id: int) -> CheckoutProduct | None:
        row = self.connection.cursor().execute(
            """
            SELECT p.ProductId, p.ProductCode, COALESCE(p.NameVi, p.Name) AS ProductName,
                   p.Price, p.IsActive, i.OnHand - i.Reserved AS Available
            FROM dbo.Products AS p
            INNER JOIN dbo.InventoryBalances AS i WITH (UPDLOCK, ROWLOCK)
                    ON i.ProductId = p.ProductId
            WHERE p.ProductId = ?
            """,
            product_id,
        ).fetchone()
        if row is None:
            return None
        return CheckoutProduct(
            product_id=row.ProductId,
            product_code=row.ProductCode,
            name=row.ProductName,
            current_price=Decimal(row.Price),
            active=bool(row.IsActive),
            available=int(row.Available),
        )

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
    ) -> None:
        self.connection.cursor().execute(
            """
            INSERT INTO dbo.Orders
                (OrderId, CustomerId, RequestId, RequestFingerprint, Status,
                 PaymentStatus, PaymentMethod, ShippingAddress, TotalAmount,
                 Currency, CreatedAt, UpdatedAt)
            VALUES
                (CONVERT(uniqueidentifier, ?), CONVERT(uniqueidentifier, ?), ?, ?, ?,
                 ?, ?, ?, ?, ?, ?, ?)
            """,
            order_id,
            customer_id,
            request_id,
            request_fingerprint,
            status,
            payment_status,
            payment_method,
            shipping_address,
            total_amount,
            currency,
            created_at.replace(tzinfo=None),
            created_at.replace(tzinfo=None),
        )

    def save_line(
        self,
        *,
        order_id: str,
        product: CheckoutProduct,
        quantity: int,
        unit_price: Decimal,
        currency: str,
    ) -> None:
        self.connection.cursor().execute(
            """
            INSERT INTO dbo.OrderLines
                (OrderId, ProductId, ProductCode, ProductName, Quantity, UnitPrice, Currency)
            VALUES (CONVERT(uniqueidentifier, ?), ?, ?, ?, ?, ?, ?)
            """,
            order_id,
            product.product_id,
            product.product_code,
            product.name,
            quantity,
            unit_price,
            currency,
        )

    def reserve(
        self,
        *,
        order_id: str,
        product_id: int,
        quantity: int,
        expires_at: datetime,
    ) -> None:
        cursor = self.connection.cursor()
        cursor.execute(
            """
            UPDATE dbo.InventoryBalances WITH (ROWLOCK)
               SET Reserved = Reserved + ?, Version = Version + 1,
                   UpdatedAt = SYSUTCDATETIME()
             WHERE ProductId = ? AND OnHand - Reserved >= ?
            """,
            quantity,
            product_id,
            quantity,
        )
        if cursor.rowcount != 1:
            raise InsufficientStockError(product_id)
        cursor.execute(
            """
            INSERT INTO dbo.StockReservations
                (ReservationId, OrderId, ProductId, Quantity, Status, ExpiresAt)
            VALUES (NEWID(), CONVERT(uniqueidentifier, ?), ?, ?, N'ACTIVE', ?)
            """,
            order_id,
            product_id,
            quantity,
            expires_at.replace(tzinfo=None),
        )

    def audit(
        self,
        *,
        actor_id: str,
        action: str,
        target_type: str,
        target_id: str,
        outcome: str,
    ) -> None:
        self.connection.cursor().execute(
            """
            INSERT INTO dbo.AuditLogs
                (ActorId, ActionName, TargetType, TargetId, Outcome)
            VALUES (CONVERT(uniqueidentifier, ?), ?, ?, ?, ?)
            """,
            actor_id,
            action,
            target_type,
            target_id,
            outcome,
        )


class SqlServerUnitOfWork:
    def __init__(self, connection_factory: SqlServerConnectionFactory) -> None:
        self.connection_factory = connection_factory
        self.connection = None
        self.store = None

    def __enter__(self) -> "SqlServerUnitOfWork":
        self.connection = self.connection_factory.open()
        self.connection.autocommit = False
        self.store = SqlServerCheckoutStore(self.connection)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        if self.connection is None:
            return False
        try:
            if exc_type is None:
                self.connection.commit()
            else:
                self.connection.rollback()
        finally:
            self.connection.close()
        return False


class SqlServerUnitOfWorkFactory:
    def __init__(self, connection_factory: SqlServerConnectionFactory) -> None:
        self.connection_factory = connection_factory

    def __call__(self) -> SqlServerUnitOfWork:
        return SqlServerUnitOfWork(self.connection_factory)


class OrderQueryRepository:
    def __init__(self, connection_factory: SqlServerConnectionFactory) -> None:
        self.connection_factory = connection_factory

    def get_for_customer(self, order_id: str, customer_id: str) -> dict | None:
        with self.connection_factory.connect() as connection:
            order = connection.cursor().execute(
                """
                SELECT OrderId, Status, PaymentStatus, PaymentMethod, ShippingAddress,
                       TotalAmount, Currency, CreatedAt
                FROM dbo.Orders
                WHERE OrderId = CONVERT(uniqueidentifier, ?)
                  AND CustomerId = CONVERT(uniqueidentifier, ?)
                """,
                order_id,
                customer_id,
            ).fetchone()
            if order is None:
                return None
            rows = connection.cursor().execute(
                """
                SELECT ProductId, ProductCode, ProductName, Quantity, UnitPrice, LineTotal
                FROM dbo.OrderLines
                WHERE OrderId = CONVERT(uniqueidentifier, ?)
                ORDER BY OrderLineId
                """,
                order_id,
            ).fetchall()
        return {
            "order_id": str(UUID(str(order.OrderId))),
            "status": order.Status,
            "payment_status": order.PaymentStatus,
            "payment_method": order.PaymentMethod,
            "shipping_address": order.ShippingAddress,
            "total_amount": float(order.TotalAmount),
            "currency": order.Currency,
            "created_at": order.CreatedAt.isoformat(),
            "lines": [
                {
                    "product_id": row.ProductId,
                    "product_code": row.ProductCode,
                    "product_name": row.ProductName,
                    "quantity": row.Quantity,
                    "unit_price": float(row.UnitPrice),
                    "line_total": float(row.LineTotal),
                }
                for row in rows
            ],
        }


class SqlServerReservationMaintenance:
    def __init__(self, connection_factory: SqlServerConnectionFactory) -> None:
        self.connection_factory = connection_factory

    def expire_pending(self, now: datetime) -> int:
        sql = """
            SET NOCOUNT ON;
            SET XACT_ABORT ON;
            DECLARE @Expired TABLE
            (
                OrderId uniqueidentifier NOT NULL,
                ProductId int NOT NULL,
                Quantity int NOT NULL
            );

            UPDATE reservation WITH (UPDLOCK, READPAST, ROWLOCK)
               SET Status = 'EXPIRED', UpdatedAt = SYSUTCDATETIME()
              OUTPUT inserted.OrderId, inserted.ProductId, inserted.Quantity
                INTO @Expired(OrderId, ProductId, Quantity)
              FROM dbo.StockReservations AS reservation
              INNER JOIN dbo.Orders AS orders ON orders.OrderId = reservation.OrderId
             WHERE reservation.Status = 'ACTIVE'
               AND reservation.ExpiresAt <= ?
               AND orders.Status = 'PENDING_PAYMENT';

            WITH Released AS
            (
                SELECT ProductId, SUM(Quantity) AS Quantity
                FROM @Expired
                GROUP BY ProductId
            )
            UPDATE inventory
               SET Reserved = inventory.Reserved - released.Quantity,
                   Version = inventory.Version + 1,
                   UpdatedAt = SYSUTCDATETIME()
              FROM dbo.InventoryBalances AS inventory
              INNER JOIN Released AS released ON released.ProductId = inventory.ProductId
             WHERE inventory.Reserved >= released.Quantity;

            UPDATE orders
               SET Status = 'EXPIRED', PaymentStatus = 'FAILED',
                   UpdatedAt = SYSUTCDATETIME()
              FROM dbo.Orders AS orders
             WHERE orders.Status = 'PENDING_PAYMENT'
               AND EXISTS (SELECT 1 FROM @Expired AS expired WHERE expired.OrderId = orders.OrderId);

            INSERT INTO dbo.AuditLogs
                (ActorId, ActionName, TargetType, TargetId, Outcome)
            SELECT NULL, 'EXPIRE_RESERVATION', 'ORDER', CONVERT(varchar(36), OrderId), 'SUCCESS'
            FROM (SELECT DISTINCT OrderId FROM @Expired) AS expired_orders;

            SELECT COUNT(DISTINCT OrderId) FROM @Expired;
        """
        with self.connection_factory.connect() as connection:
            try:
                count = connection.cursor().execute(
                    sql,
                    now.replace(tzinfo=None),
                ).fetchval()
                connection.commit()
                return int(count or 0)
            except Exception:
                connection.rollback()
                raise
