USE [__MOSA_DATABASE__];
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
SET XACT_ABORT ON;
GO

IF OBJECT_ID(N'dbo.Customers', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Customers
    (
        CustomerId uniqueidentifier NOT NULL,
        Name nvarchar(120) NOT NULL,
        Contact nvarchar(120) NOT NULL,
        CreatedAt datetime2(0) NOT NULL CONSTRAINT DF_Customers_CreatedAt DEFAULT (sysutcdatetime()),
        UpdatedAt datetime2(0) NOT NULL CONSTRAINT DF_Customers_UpdatedAt DEFAULT (sysutcdatetime()),
        CONSTRAINT PK_Customers PRIMARY KEY (CustomerId)
    );
END;
GO

IF OBJECT_ID(N'dbo.InventoryBalances', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.InventoryBalances
    (
        ProductId int NOT NULL,
        OnHand int NOT NULL,
        Reserved int NOT NULL CONSTRAINT DF_InventoryBalances_Reserved DEFAULT (0),
        Version int NOT NULL CONSTRAINT DF_InventoryBalances_Version DEFAULT (0),
        UpdatedAt datetime2(0) NOT NULL CONSTRAINT DF_InventoryBalances_UpdatedAt DEFAULT (sysutcdatetime()),
        CONSTRAINT PK_InventoryBalances PRIMARY KEY (ProductId),
        CONSTRAINT FK_InventoryBalances_Products FOREIGN KEY (ProductId) REFERENCES dbo.Products(ProductId),
        CONSTRAINT CK_InventoryBalances_OnHand CHECK (OnHand >= 0),
        CONSTRAINT CK_InventoryBalances_Reserved CHECK (Reserved >= 0 AND Reserved <= OnHand),
        CONSTRAINT CK_InventoryBalances_Version CHECK (Version >= 0)
    );
END;
GO

INSERT INTO dbo.InventoryBalances (ProductId, OnHand, Reserved, Version)
SELECT p.ProductId, p.Stock, 0, 0
FROM dbo.Products AS p
WHERE NOT EXISTS
(
    SELECT 1 FROM dbo.InventoryBalances AS i WHERE i.ProductId = p.ProductId
);
GO

IF OBJECT_ID(N'dbo.Orders', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Orders
    (
        OrderId uniqueidentifier NOT NULL,
        CustomerId uniqueidentifier NOT NULL,
        RequestId varchar(64) NOT NULL,
        RequestFingerprint char(64) NOT NULL,
        Status varchar(30) NOT NULL,
        PaymentStatus varchar(30) NOT NULL,
        PaymentMethod varchar(20) NOT NULL,
        ShippingAddress nvarchar(500) NOT NULL,
        TotalAmount decimal(18,2) NOT NULL,
        Currency char(3) NOT NULL,
        CreatedAt datetime2(0) NOT NULL,
        UpdatedAt datetime2(0) NOT NULL,
        CONSTRAINT PK_Orders PRIMARY KEY (OrderId),
        CONSTRAINT FK_Orders_Customers FOREIGN KEY (CustomerId) REFERENCES dbo.Customers(CustomerId),
        CONSTRAINT UQ_Orders_Customer_Request UNIQUE (CustomerId, RequestId),
        CONSTRAINT CK_Orders_Fingerprint CHECK (LEN(RequestFingerprint) = 64),
        CONSTRAINT CK_Orders_Status CHECK (Status IN ('CONFIRMED', 'PENDING_PAYMENT', 'CANCELLED', 'EXPIRED', 'HANDED_OVER', 'DELIVERED', 'REVIEW')),
        CONSTRAINT CK_Orders_PaymentStatus CHECK (PaymentStatus IN ('UNPAID', 'PENDING', 'PAID', 'FAILED', 'REVIEW')),
        CONSTRAINT CK_Orders_PaymentMethod CHECK (PaymentMethod IN ('COD', 'PREPAID')),
        CONSTRAINT CK_Orders_Total CHECK (TotalAmount >= 0)
    );
END;
GO

IF OBJECT_ID(N'dbo.OrderLines', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.OrderLines
    (
        OrderLineId bigint IDENTITY(1,1) NOT NULL,
        OrderId uniqueidentifier NOT NULL,
        ProductId int NOT NULL,
        ProductCode varchar(20) NOT NULL,
        ProductName nvarchar(200) NOT NULL,
        Quantity int NOT NULL,
        UnitPrice decimal(18,2) NOT NULL,
        Currency char(3) NOT NULL,
        LineTotal AS (CONVERT(decimal(18,2), Quantity * UnitPrice)) PERSISTED,
        CONSTRAINT PK_OrderLines PRIMARY KEY (OrderLineId),
        CONSTRAINT FK_OrderLines_Orders FOREIGN KEY (OrderId) REFERENCES dbo.Orders(OrderId),
        CONSTRAINT FK_OrderLines_Products FOREIGN KEY (ProductId) REFERENCES dbo.Products(ProductId),
        CONSTRAINT UQ_OrderLines_Order_Product UNIQUE (OrderId, ProductId),
        CONSTRAINT CK_OrderLines_Quantity CHECK (Quantity > 0),
        CONSTRAINT CK_OrderLines_UnitPrice CHECK (UnitPrice >= 0)
    );
END;
GO

IF OBJECT_ID(N'dbo.StockReservations', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.StockReservations
    (
        ReservationId uniqueidentifier NOT NULL,
        OrderId uniqueidentifier NOT NULL,
        ProductId int NOT NULL,
        Quantity int NOT NULL,
        Status varchar(20) NOT NULL,
        ExpiresAt datetime2(0) NOT NULL,
        CreatedAt datetime2(0) NOT NULL CONSTRAINT DF_StockReservations_CreatedAt DEFAULT (sysutcdatetime()),
        UpdatedAt datetime2(0) NOT NULL CONSTRAINT DF_StockReservations_UpdatedAt DEFAULT (sysutcdatetime()),
        CONSTRAINT PK_StockReservations PRIMARY KEY (ReservationId),
        CONSTRAINT FK_StockReservations_Orders FOREIGN KEY (OrderId) REFERENCES dbo.Orders(OrderId),
        CONSTRAINT FK_StockReservations_Products FOREIGN KEY (ProductId) REFERENCES dbo.Products(ProductId),
        CONSTRAINT UQ_StockReservations_Order_Product UNIQUE (OrderId, ProductId),
        CONSTRAINT CK_StockReservations_Quantity CHECK (Quantity > 0),
        CONSTRAINT CK_StockReservations_Status CHECK (Status IN ('ACTIVE', 'CONSUMED', 'RELEASED', 'EXPIRED'))
    );
END;
GO

IF NOT EXISTS
(
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.StockReservations')
      AND name = N'IX_StockReservations_Expiry'
)
BEGIN
    CREATE INDEX IX_StockReservations_Expiry
        ON dbo.StockReservations(Status, ExpiresAt)
        INCLUDE (OrderId, ProductId, Quantity);
END;
GO

IF OBJECT_ID(N'dbo.AuditLogs', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.AuditLogs
    (
        AuditLogId bigint IDENTITY(1,1) NOT NULL,
        ActorId uniqueidentifier NULL,
        ActionName varchar(80) NOT NULL,
        TargetType varchar(50) NOT NULL,
        TargetId varchar(100) NOT NULL,
        Outcome varchar(30) NOT NULL,
        OccurredAt datetime2(0) NOT NULL CONSTRAINT DF_AuditLogs_OccurredAt DEFAULT (sysutcdatetime()),
        CONSTRAINT PK_AuditLogs PRIMARY KEY (AuditLogId)
    );
END;
GO

IF NOT EXISTS
(
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.AuditLogs')
      AND name = N'IX_AuditLogs_Target'
)
BEGIN
    CREATE INDEX IX_AuditLogs_Target
        ON dbo.AuditLogs(TargetType, TargetId, OccurredAt DESC);
END;
GO
