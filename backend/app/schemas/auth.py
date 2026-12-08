from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RegisterRequest(BaseModel):
    email: str = Field(max_length=320)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        value = value.strip().lower()
        if value.count("@") != 1 or "." not in value.rsplit("@", 1)[-1]:
            raise ValueError("A valid email address is required")
        return value


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20)


class ForgotPasswordRequest(BaseModel):
    email: str


class InventoryChangeRequest(BaseModel):
    product_id: UUID
    location_id: UUID
    transaction_type: str
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    reason: str = Field(min_length=1, max_length=255)


class ProductCreateRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    barcode: str | None = Field(default=None, max_length=80)
    unit: str = Field(default="each", min_length=1, max_length=24)
    description: str | None = None
    category_id: UUID | None = None
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)
    low_stock_threshold: Decimal = Field(default=0, ge=0, max_digits=14, decimal_places=3)


class ProductUpdateRequest(BaseModel):
    sku: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    barcode: str | None = Field(default=None, max_length=80)
    unit: str | None = Field(default=None, min_length=1, max_length=24)
    description: str | None = None
    category_id: UUID | None = None
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)
    low_stock_threshold: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    status: str | None = None


class WarehouseCreateRequest(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=160)


class WarehouseUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    status: str | None = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    display_name: str
    status: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse
