from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.warehouse import Inventory, InventoryTransaction


class InventoryError(Exception):
    """Base class for inventory transaction errors."""


class InsufficientInventoryError(InventoryError):
    """Raised when an operation would make stock negative."""


class IdempotencyConflictError(InventoryError):
    """Raised when an idempotency key is reused with different operation data."""


class InventoryConflictError(InventoryError):
    """Raised when an offline operation was based on an old inventory version."""


def apply_inventory_change(
    session: Session,
    *,
    warehouse_id: UUID,
    product_id: UUID,
    location_id: UUID,
    user_id: UUID | None,
    quantity_delta: Decimal,
    transaction_type: str,
    reason: str,
    idempotency_key: UUID | None = None,
    expected_version: int | None = None,
) -> InventoryTransaction:
    """Atomically update the balance and append its immutable transaction record.

    This function joins an existing SQLAlchemy transaction with a savepoint, or
    creates and commits its own transaction when called with a clean Session.
    PostgreSQL uses an upsert plus SELECT FOR UPDATE to serialize updates to a
    product/location balance. SQLite uses the same uniqueness rule and an
    atomic transaction for local development and tests.
    """
    if quantity_delta == 0:
        raise ValueError("quantity_delta must be non-zero")
    if quantity_delta.quantize(Decimal("0.001")) != quantity_delta:
        raise ValueError("quantity_delta supports at most 3 decimal places")
    if transaction_type not in {
        "receipt", "issue", "adjustment", "return", "transfer_in", "transfer_out"
    }:
        raise ValueError("Unsupported transaction_type")
    if transaction_type in {"receipt", "return", "transfer_in"} and quantity_delta < 0:
        raise ValueError(f"{transaction_type} must have a positive quantity_delta")
    if transaction_type in {"issue", "transfer_out"} and quantity_delta > 0:
        raise ValueError(f"{transaction_type} must have a negative quantity_delta")
    if not reason.strip():
        raise ValueError("reason is required")
    reason = reason.strip()

    transaction_context = session.begin_nested() if session.in_transaction() else session.begin()
    with transaction_context:
        dialect_name = session.get_bind().dialect.name
        values = {
            "warehouse_id": warehouse_id,
            "product_id": product_id,
            "location_id": location_id,
            "quantity": Decimal("0"),
            "version": 1,
            "status": "active",
        }
        if dialect_name == "postgresql":
            insert_statement = pg_insert(Inventory).values(**values)
            insert_statement = insert_statement.on_conflict_do_nothing(
                index_elements=["product_id", "location_id"]
            )
            session.execute(insert_statement)
        elif dialect_name == "sqlite":
            insert_statement = sqlite_insert(Inventory).values(**values)
            insert_statement = insert_statement.on_conflict_do_nothing(
                index_elements=["product_id", "location_id"]
            )
            session.execute(insert_statement)
        else:
            raise NotImplementedError(f"Inventory upsert is not implemented for {dialect_name}")

        inventory = session.scalar(
            select(Inventory)
            .where(
                Inventory.warehouse_id == warehouse_id,
                Inventory.product_id == product_id,
                Inventory.location_id == location_id,
            )
            .with_for_update()
        )
        if inventory is None:
            raise RuntimeError("Inventory row was not created")

        if idempotency_key is not None:
            existing = session.scalar(
                select(InventoryTransaction).where(
                    InventoryTransaction.idempotency_key == idempotency_key
                )
            )
            if existing is not None:
                same_operation = (
                    existing.inventory_id == inventory.id
                    and existing.quantity_delta == quantity_delta
                    and existing.transaction_type == transaction_type
                    and existing.reason == reason
                )
                if not same_operation:
                    raise IdempotencyConflictError(
                        "idempotency_key was already used for a different inventory operation"
                    )
                return existing

        if expected_version is not None and inventory.version != expected_version:
            raise InventoryConflictError(
                f"Inventory version conflict: expected={expected_version}, actual={inventory.version}"
            )

        next_quantity = inventory.quantity + quantity_delta
        if next_quantity < 0:
            raise InsufficientInventoryError(
                f"Insufficient inventory: current={inventory.quantity}, requested={quantity_delta}"
            )

        inventory.quantity = next_quantity
        inventory.version += 1
        transaction = InventoryTransaction(
            inventory_id=inventory.id,
            user_id=user_id,
            idempotency_key=idempotency_key,
            transaction_type=transaction_type,
            quantity_delta=quantity_delta,
            quantity_after=next_quantity,
            reason=reason,
        )
        session.add(transaction)
        session.flush()
        return transaction
