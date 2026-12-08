from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AutomationRule,
    Category,
    Device,
    DeviceEvent,
    DeviceSetting,
    HomeMember,
    HomeSite,
    Inventory,
    Product,
    ProductImage,
    ProductNfcTag,
    ProductSupplier,
    Role,
    RolePermission,
    SensorReading,
    Supplier,
    SyncLog,
    User,
    UserRole,
    Warehouse,
    WarehouseMember,
    Location,
)


def build_warehouse_records(session: Session) -> tuple[User, Warehouse, Product, Location]:
    user = User(
        auth_subject="oidc|warehouse-test-user",
        email="warehouse@example.test",
        display_name="Warehouse Tester",
        status="active",
    )
    session.add(user)
    session.flush()

    warehouse = Warehouse(code="WH-TEST", name="Test Warehouse", owner_user_id=user.id)
    role = Role(module="warehouse", name="operator")
    session.add_all([warehouse, role])
    session.flush()

    session.add(WarehouseMember(warehouse_id=warehouse.id, user_id=user.id, role_id=role.id))
    category = Category(warehouse_id=warehouse.id, name="Sensors")
    location = Location(warehouse_id=warehouse.id, code="A-01", name="Aisle A / Shelf 01")
    supplier = Supplier(warehouse_id=warehouse.id, supplier_code="SUP-01", name="Test Supplier")
    session.add_all([category, location, supplier])
    session.flush()

    product = Product(
        warehouse_id=warehouse.id,
        category_id=category.id,
        sku="SENSOR-001",
        name="Temperature Sensor",
    )
    session.add(product)
    session.flush()
    session.add_all(
        [
            ProductSupplier(
                warehouse_id=warehouse.id,
                product_id=product.id,
                supplier_id=supplier.id,
                supplier_sku="SUP-SENSOR-1",
                is_preferred=True,
            ),
            ProductImage(product_id=product.id, image_url="https://example.test/sensor.png"),
            ProductNfcTag(
                product_id=product.id,
                uid_fingerprint="hmac-sha256:test-nfc-tag",
                fingerprint_key_version="v1",
            ),
        ]
    )
    session.flush()
    return user, warehouse, product, location


def test_warehouse_and_smart_home_tables_accept_related_data(db_session: Session) -> None:
    user, warehouse, product, location = build_warehouse_records(db_session)
    platform_role = Role(module="platform", name="admin")
    smart_home_role = Role(module="smart_home", name="member")
    site = HomeSite(owner_user_id=user.id, name="Test Home")
    db_session.add_all([platform_role, smart_home_role, site])
    db_session.flush()
    db_session.add_all(
        [
            UserRole(user_id=user.id, role_id=platform_role.id),
            RolePermission(role_id=smart_home_role.id, permission_key="home.device.read"),
            HomeMember(site_id=site.id, user_id=user.id, role_id=smart_home_role.id),
        ]
    )
    db_session.flush()

    device = Device(
        site_id=site.id,
        hardware_id="esp8266-test-001",
        name="Living Room Sensor",
        device_type="sensor",
    )
    db_session.add(device)
    db_session.flush()
    db_session.add_all(
        [
            DeviceSetting(device_id=device.id, setting_key="sample_period", setting_value={"seconds": 30}),
            SensorReading(
                device_id=device.id,
                sensor_key="temperature",
                value=Decimal("22.500000"),
                unit="C",
                recorded_at=datetime.now(UTC),
            ),
            AutomationRule(
                site_id=site.id,
                created_by_user_id=user.id,
                name="Notify on high temperature",
                trigger_definition={"sensor": "temperature", "operator": ">", "value": 30},
                actions_definition=[{"type": "notify"}],
            ),
            DeviceEvent(device_id=device.id, event_type="boot", payload={"firmware": "test"}),
            SyncLog(
                user_id=user.id,
                operation_id=uuid4(),
                module="warehouse",
                operation_type="stock.adjust",
                status="received",
            ),
        ]
    )
    db_session.flush()

    assert db_session.scalar(select(func.count()).select_from(Product)) == 1
    assert db_session.scalar(select(func.count()).select_from(Device)) == 1
    assert db_session.scalar(select(func.count()).select_from(Inventory)) == 0
    assert warehouse.id is not None and product.id is not None and location.id is not None


def test_inventory_ledger_updates_balance_atomically_and_deduplicates(
    db_session: Session,
) -> None:
    from app.services.inventory import (
        IdempotencyConflictError,
        InsufficientInventoryError,
        apply_inventory_change,
    )

    user, warehouse, product, location = build_warehouse_records(db_session)
    db_session.commit()
    receipt_key = uuid4()

    receipt = apply_inventory_change(
        db_session,
        warehouse_id=warehouse.id,
        product_id=product.id,
        location_id=location.id,
        user_id=user.id,
        quantity_delta=Decimal("10.000"),
        transaction_type="receipt",
        reason="Initial receipt",
        idempotency_key=receipt_key,
    )
    duplicate = apply_inventory_change(
        db_session,
        warehouse_id=warehouse.id,
        product_id=product.id,
        location_id=location.id,
        user_id=user.id,
        quantity_delta=Decimal("10.000"),
        transaction_type="receipt",
        reason="Initial receipt",
        idempotency_key=receipt_key,
    )
    assert duplicate.id == receipt.id

    issue = apply_inventory_change(
        db_session,
        warehouse_id=warehouse.id,
        product_id=product.id,
        location_id=location.id,
        user_id=user.id,
        quantity_delta=Decimal("-3.000"),
        transaction_type="issue",
        reason="Order fulfillment",
        idempotency_key=uuid4(),
    )
    assert issue.quantity_after == Decimal("7.000")

    with pytest.raises(InsufficientInventoryError):
        apply_inventory_change(
            db_session,
            warehouse_id=warehouse.id,
            product_id=product.id,
            location_id=location.id,
            user_id=user.id,
            quantity_delta=Decimal("-8.000"),
            transaction_type="issue",
            reason="Too large issue",
            idempotency_key=uuid4(),
        )

    with pytest.raises(IdempotencyConflictError):
        apply_inventory_change(
            db_session,
            warehouse_id=warehouse.id,
            product_id=product.id,
            location_id=location.id,
            user_id=user.id,
            quantity_delta=Decimal("-1.000"),
            transaction_type="issue",
            reason="Different operation using same key",
            idempotency_key=receipt_key,
        )

    inventory = db_session.scalar(
        select(Inventory).where(
            Inventory.warehouse_id == warehouse.id,
            Inventory.product_id == product.id,
            Inventory.location_id == location.id,
        )
    )
    assert inventory is not None
    assert inventory.quantity == Decimal("7.000")
    assert inventory.version == 3


def test_database_unique_constraints_reject_duplicate_sku(db_session: Session) -> None:
    _user, warehouse, product, _location = build_warehouse_records(db_session)
    duplicate = Product(warehouse_id=warehouse.id, sku=product.sku, name="Duplicate SKU")
    db_session.add(duplicate)

    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_warehouse_membership_declares_warehouse_role_module(db_session: Session) -> None:
    _owner, warehouse, _product, _location = build_warehouse_records(db_session)
    user = User(
        auth_subject="oidc|warehouse-role-default",
        email="role-default@example.test",
        display_name="Role Default Tester",
        status="active",
    )
    role = Role(module="warehouse", name="warehouse-staff")
    db_session.add_all([user, role])
    db_session.flush()
    member = WarehouseMember(warehouse_id=warehouse.id, user_id=user.id, role_id=role.id)
    assert member.role_module == "warehouse"


def test_inventory_foreign_keys_enforce_same_warehouse(db_session: Session) -> None:
    from app.models import Inventory

    _user, warehouse_a, _product_a, location_a = build_warehouse_records(db_session)
    warehouse_b = Warehouse(code="WH-OTHER", name="Other Warehouse")
    db_session.add(warehouse_b)
    db_session.flush()
    category_b = Category(warehouse_id=warehouse_b.id, name="Other Category")
    location_b = Location(warehouse_id=warehouse_b.id, code="B-01", name="Other shelf")
    db_session.add_all([category_b, location_b])
    db_session.flush()
    product_b = Product(
        warehouse_id=warehouse_b.id,
        category_id=category_b.id,
        sku="OTHER-001",
        name="Other product",
    )
    db_session.add(product_b)
    db_session.flush()
    cross_warehouse_inventory = Inventory(
        warehouse_id=warehouse_a.id,
        product_id=product_b.id,
        location_id=location_a.id,
        quantity=Decimal("1"),
    )
    db_session.add(cross_warehouse_inventory)

    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
