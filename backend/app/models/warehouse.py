from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base
from app.models.auth import TimestampMixin


class Warehouse(TimestampMixin, Base):
    __tablename__ = "warehouses"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="valid_status"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    owner_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("auth.users.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")


class WarehouseMember(Base):
    __tablename__ = "warehouse_members"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    warehouse_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.warehouses.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("auth.users.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    role_module: Mapped[str] = mapped_column(String(30), nullable=False, default="warehouse", server_default="warehouse")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    __table_args__ = (
        UniqueConstraint("warehouse_id", "user_id", name="uq_warehouse_members_warehouse_user"),
        CheckConstraint("status IN ('active', 'invited', 'suspended')", name="valid_status"),
        CheckConstraint("role_module = 'warehouse'", name="warehouse_role_module"),
        ForeignKeyConstraint(
            ["role_id", "role_module"],
            ["auth.roles.id", "auth.roles.module"],
            ondelete="RESTRICT",
            name="fk_warehouse_members_role_module",
        ),
        Index("ix_warehouse_members_user_status", "user_id", "status"),
        {"schema": "warehouse"},
    )

    def __init__(self, **kwargs):
        kwargs.setdefault("role_module", "warehouse")
        kwargs.setdefault("status", "active")
        super().__init__(**kwargs)


class Location(TimestampMixin, Base):
    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "code", name="uq_locations_warehouse_code"),
        UniqueConstraint("warehouse_id", "id", name="uq_locations_warehouse_id"),
        ForeignKeyConstraint(
            ["warehouse_id", "parent_location_id"],
            ["warehouse.locations.warehouse_id", "warehouse.locations.id"],
            ondelete="RESTRICT",
            name="fk_locations_parent_same_warehouse",
        ),
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="valid_status"),
        Index("ix_locations_warehouse_status", "warehouse_id", "status"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    warehouse_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.warehouses.id", ondelete="CASCADE"), nullable=False
    )
    parent_location_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")


class Category(TimestampMixin, Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "name", name="uq_categories_warehouse_name"),
        UniqueConstraint("warehouse_id", "id", name="uq_categories_warehouse_id"),
        ForeignKeyConstraint(
            ["warehouse_id", "parent_id"],
            ["warehouse.categories.warehouse_id", "warehouse.categories.id"],
            ondelete="RESTRICT",
            name="fk_categories_parent_same_warehouse",
        ),
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="valid_status"),
        Index("ix_categories_warehouse_parent", "warehouse_id", "parent_id"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    warehouse_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.warehouses.id", ondelete="CASCADE"), nullable=False
    )
    parent_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")


class Supplier(TimestampMixin, Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "supplier_code", name="uq_suppliers_warehouse_code"),
        UniqueConstraint("warehouse_id", "id", name="uq_suppliers_warehouse_id"),
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="valid_status"),
        Index("ix_suppliers_warehouse_status", "warehouse_id", "status"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    warehouse_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.warehouses.id", ondelete="CASCADE"), nullable=False
    )
    supplier_code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "sku", name="uq_products_warehouse_sku"),
        UniqueConstraint("warehouse_id", "barcode", name="uq_products_warehouse_barcode"),
        UniqueConstraint("warehouse_id", "id", name="uq_products_warehouse_id"),
        ForeignKeyConstraint(
            ["warehouse_id", "category_id"],
            ["warehouse.categories.warehouse_id", "warehouse.categories.id"],
            ondelete="RESTRICT",
            name="fk_products_category_same_warehouse",
        ),
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="valid_status"),
        CheckConstraint("unit_cost IS NULL OR unit_cost >= 0", name="nonnegative_unit_cost"),
        Index("ix_products_warehouse_category_status", "warehouse_id", "category_id", "status"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    warehouse_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.warehouses.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    sku: Mapped[str] = mapped_column(String(100), nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(24), nullable=False, default="each", server_default="each")
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    low_stock_threshold: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default="0"
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")


class ProductSupplier(Base):
    __tablename__ = "product_suppliers"
    __table_args__ = (
        UniqueConstraint("product_id", "supplier_id", name="uq_product_suppliers_product_supplier"),
        ForeignKeyConstraint(
            ["warehouse_id", "product_id"],
            ["warehouse.products.warehouse_id", "warehouse.products.id"],
            ondelete="CASCADE",
            name="fk_product_suppliers_product_same_warehouse",
        ),
        ForeignKeyConstraint(
            ["warehouse_id", "supplier_id"],
            ["warehouse.suppliers.warehouse_id", "warehouse.suppliers.id"],
            ondelete="CASCADE",
            name="fk_product_suppliers_supplier_same_warehouse",
        ),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    warehouse_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.warehouses.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False
    )
    supplier_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False
    )
    supplier_sku: Mapped[str | None] = mapped_column(String(100))
    is_preferred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")


class ProductImage(Base):
    __tablename__ = "product_images"
    __table_args__ = (
        UniqueConstraint("product_id", "sort_order", name="uq_product_images_product_sort"),
        CheckConstraint("sort_order >= 0", name="nonnegative_sort_order"),
        CheckConstraint("status IN ('active', 'archived')", name="valid_status"),
        Index("ix_product_images_product_status", "product_id", "status"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.products.id", ondelete="CASCADE"), nullable=False
    )
    image_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    alt_text: Mapped[str | None] = mapped_column(String(255))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ProductNfcTag(Base):
    __tablename__ = "product_nfc_tags"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled', 'lost')", name="valid_status"),
        Index("ix_product_nfc_tags_product_status", "product_id", "status"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.products.id", ondelete="CASCADE"), nullable=False
    )
    uid_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    fingerprint_key_version: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class WarehouseNfcTag(Base):
    __tablename__ = "warehouse_nfc_tags"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled', 'lost')", name="valid_status"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    warehouse_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.warehouses.id", ondelete="CASCADE"), nullable=False
    )
    uid_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    fingerprint_key_version: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class LocationNfcTag(Base):
    __tablename__ = "location_nfc_tags"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled', 'lost')", name="valid_status"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    location_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.locations.id", ondelete="CASCADE"), nullable=False
    )
    uid_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    fingerprint_key_version: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class Inventory(TimestampMixin, Base):
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint("product_id", "location_id", name="uq_inventory_product_location"),
        ForeignKeyConstraint(
            ["warehouse_id", "product_id"],
            ["warehouse.products.warehouse_id", "warehouse.products.id"],
            ondelete="RESTRICT",
            name="fk_inventory_product_same_warehouse",
        ),
        ForeignKeyConstraint(
            ["warehouse_id", "location_id"],
            ["warehouse.locations.warehouse_id", "warehouse.locations.id"],
            ondelete="RESTRICT",
            name="fk_inventory_location_same_warehouse",
        ),
        CheckConstraint("quantity >= 0", name="nonnegative_quantity"),
        CheckConstraint("status IN ('active', 'inactive')", name="valid_status"),
        Index("ix_inventory_location_status", "location_id", "status"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    warehouse_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False
    )
    location_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default="0"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"
    __table_args__ = (
        CheckConstraint("quantity_delta != 0", name="nonzero_quantity_delta"),
        CheckConstraint("quantity_after >= 0", name="nonnegative_quantity_after"),
        CheckConstraint(
            "transaction_type IN ('receipt', 'issue', 'adjustment', 'return', 'transfer_in', 'transfer_out')",
            name="valid_transaction_type",
        ),
        CheckConstraint(
            "transaction_type = 'adjustment' OR "
            "(transaction_type IN ('receipt', 'return', 'transfer_in') AND quantity_delta > 0) OR "
            "(transaction_type IN ('issue', 'transfer_out') AND quantity_delta < 0)",
            name="transaction_direction_matches_type",
        ),
        Index("ix_inventory_transactions_inventory_created", "inventory_id", "created_at"),
        Index("ix_inventory_transactions_user_created", "user_id", "created_at"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    inventory_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse.inventory.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("auth.users.id", ondelete="SET NULL")
    )
    idempotency_key: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), unique=True)
    transaction_type: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_after: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SyncLog(Base):
    __tablename__ = "sync_logs"
    __table_args__ = (
        CheckConstraint("module = 'warehouse'", name="warehouse_sync_module"),
        CheckConstraint("status IN ('received', 'applied', 'duplicate', 'conflict', 'rejected')", name="valid_status"),
        UniqueConstraint("user_id", "operation_id", name="uq_sync_logs_user_operation"),
        Index("ix_sync_logs_module_status_created", "module", "status", "created_at"),
        {"schema": "warehouse"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("auth.users.id", ondelete="SET NULL")
    )
    operation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    device_id: Mapped[str] = mapped_column(String(160), nullable=False, default="unknown", server_default="unknown")
    client_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    module: Mapped[str] = mapped_column(String(24), nullable=False)
    operation_type: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="received", server_default="received")
    payload_hash: Mapped[str | None] = mapped_column(String(128))
    error_code: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
