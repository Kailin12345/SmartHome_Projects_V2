from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class WarehouseRequest(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=160)

    @field_validator("code", "name")
    @classmethod
    def trimmed(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("不可為空白")
        return value


class CategoryRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


class LocationRequest(BaseModel):
    code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=160)


class LocationPatch(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=80)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    status: str | None = None


class ProductRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    barcode: str | None = Field(default=None, max_length=80)
    category_id: UUID | None = None
    unit: str = Field(default="each", min_length=1, max_length=24)
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)
    low_stock_threshold: Decimal = Field(default=0, ge=0, max_digits=14, decimal_places=3)
    description: str | None = Field(default=None, max_length=2000)
    image_url: str | None = Field(default=None, max_length=2048)


class ProductPatch(BaseModel):
    sku: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    barcode: str | None = Field(default=None, max_length=80)
    category_id: UUID | None = None
    unit: str | None = Field(default=None, min_length=1, max_length=24)
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)
    low_stock_threshold: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    description: str | None = Field(default=None, max_length=2000)
    image_url: str | None = Field(default=None, max_length=2048)
    status: str | None = None


class StockMovementRequest(BaseModel):
    product_id: UUID
    location_id: UUID
    transaction_type: str
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    reason: str = Field(min_length=1, max_length=255)

    @field_validator("transaction_type")
    @classmethod
    def valid_type(cls, value: str) -> str:
        if value not in {"receipt", "issue", "adjustment"}:
            raise ValueError("異動類型必須是入庫、出庫或調整")
        return value


class NfcBindRequest(BaseModel):
    uid: str = Field(min_length=4, max_length=128)
    product_id: UUID | None = None
    target_type: str = Field(default="product", pattern="^(product|warehouse|location)$")
    target_id: UUID | None = None

    @field_validator("uid")
    @classmethod
    def normalize_uid(cls, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise ValueError("NFC UID 不可為空白")
        return value

    @field_validator("target_id", mode="before")
    @classmethod
    def target_required_for_non_product(cls, value: UUID | None, info):
        return value


class NfcStatusPatch(BaseModel):
    status: str


class DashboardResponse(BaseModel):
    warehouse_count: int
    product_count: int
    total_stock: Decimal
    today_receipts: Decimal
    today_issues: Decimal
    recent_movements: list[dict]

