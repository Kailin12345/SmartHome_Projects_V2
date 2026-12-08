from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class SyncOperationRequest(BaseModel):
    operation_id: UUID
    device_id: str = Field(min_length=1, max_length=160)
    client_created_at: datetime
    warehouse_id: UUID
    product_id: UUID
    location_id: UUID
    transaction_type: str
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    reason: str = Field(min_length=1, max_length=255)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("transaction_type")
    @classmethod
    def valid_transaction_type(cls, value: str) -> str:
        if value not in {"receipt", "issue", "adjustment"}:
            raise ValueError("Unsupported transaction type")
        return value


class SyncBatchRequest(BaseModel):
    operations: list[SyncOperationRequest] = Field(min_length=1, max_length=100)


class SyncOperationResult(BaseModel):
    operation_id: UUID
    status: str
    transaction_id: UUID | None = None
    detail: str | None = None


class SyncBatchResponse(BaseModel):
    results: list[SyncOperationResult]
