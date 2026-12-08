from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.auth import Role, User
from app.models.warehouse import Category, Location, Product, SyncLog, Warehouse, WarehouseMember


def _warehouse_setup(db: Session, email: str):
    user = db.scalar(select(User).where(User.email == email))
    warehouse = Warehouse(code=f"SYNC-{uuid4().hex[:8]}", name="Offline Sync Warehouse")
    role = Role(module="warehouse", name=f"SyncStaff-{uuid4().hex[:8]}")
    db.add_all([warehouse, role]); db.flush()
    db.add(WarehouseMember(warehouse_id=warehouse.id, user_id=user.id, role_id=role.id))
    category = Category(warehouse_id=warehouse.id, name=f"Sync-{uuid4().hex[:8]}")
    location = Location(warehouse_id=warehouse.id, code=f"S-{uuid4().hex[:6]}", name="Offline shelf")
    db.add_all([category, location]); db.flush()
    product = Product(warehouse_id=warehouse.id, category_id=category.id, sku=f"SYNC-{uuid4().hex[:8]}", name="Offline product")
    db.add(product); db.commit()
    return warehouse, product, location


def _operation(warehouse, product, location, operation_id=None, **overrides):
    payload = {
        "operation_id": str(operation_id or uuid4()),
        "device_id": "device-test-001",
        "client_created_at": datetime.now(UTC).isoformat(),
        "warehouse_id": str(warehouse.id),
        "product_id": str(product.id),
        "location_id": str(location.id),
        "transaction_type": "receipt",
        "quantity": "5.000",
        "reason": "Offline receipt",
    }
    payload.update(overrides)
    return payload


def test_sync_applies_duplicate_and_payload_conflict(client, db_session: Session):
    registration = client.post("/api/v1/auth/register", json={"email": "sync@example.test", "display_name": "Sync User", "password": "correct-horse-battery-9"})
    token = registration.json()["access_token"]
    warehouse, product, location = _warehouse_setup(db_session, "sync@example.test")
    headers = {"Authorization": f"Bearer {token}"}
    operation_id = uuid4()
    payload = _operation(warehouse, product, location, operation_id)

    first = client.post("/api/v1/warehouse/sync", headers=headers, json={"operations": [payload]})
    assert first.status_code == 200
    assert first.json()["results"][0]["status"] == "applied"
    duplicate = client.post("/api/v1/warehouse/sync", headers=headers, json={"operations": [payload]})
    assert duplicate.json()["results"][0]["status"] == "duplicate"
    conflict = client.post("/api/v1/warehouse/sync", headers=headers, json={"operations": [_operation(warehouse, product, location, operation_id, quantity="9.000")]})
    assert conflict.json()["results"][0]["status"] == "conflict"
    assert db_session.scalar(select(SyncLog).where(SyncLog.operation_id == operation_id)).status == "applied"


def test_sync_rejects_insufficient_stock_and_stale_version(client, db_session: Session):
    registration = client.post("/api/v1/auth/register", json={"email": "sync-conflict@example.test", "display_name": "Sync Conflict", "password": "correct-horse-battery-9"})
    token = registration.json()["access_token"]
    warehouse, product, location = _warehouse_setup(db_session, "sync-conflict@example.test")
    headers = {"Authorization": f"Bearer {token}"}
    receipt = _operation(warehouse, product, location)
    assert client.post("/api/v1/warehouse/sync", headers=headers, json={"operations": [receipt]}).json()["results"][0]["status"] == "applied"
    stale = _operation(warehouse, product, location, expected_version=1)
    stale["operation_id"] = str(uuid4())
    assert client.post("/api/v1/warehouse/sync", headers=headers, json={"operations": [stale]}).json()["results"][0]["status"] == "conflict"
    rejected = _operation(warehouse, product, location, transaction_type="issue", quantity="99.000", expected_version=2)
    rejected["operation_id"] = str(uuid4())
    assert client.post("/api/v1/warehouse/sync", headers=headers, json={"operations": [rejected]}).json()["results"][0]["status"] == "rejected"
