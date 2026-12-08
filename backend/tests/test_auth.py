from sqlalchemy import select
from sqlalchemy.orm import Session
from uuid import uuid4

from app.api.v1.auth import _verify_password
from app.models.auth import RefreshSession, Role, User, UserRole
from app.models.warehouse import Location, Product, Warehouse, WarehouseMember


def register(client, email="staff@example.test"):
    return client.post("/api/v1/auth/register", json={
        "email": email, "display_name": "Test Staff", "password": "correct-horse-battery-9"
    })


def test_registration_hashes_password_and_returns_tokens(client, db_session: Session):
    response = register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert body["user"]["email"] == "staff@example.test"
    user = db_session.scalar(select(User).where(User.email == "staff@example.test"))
    assert user is not None
    assert user.password_hash != "correct-horse-battery-9"
    assert _verify_password("correct-horse-battery-9", user.password_hash)
    assert not _verify_password("wrong-password", user.password_hash)
    assert db_session.scalar(select(RefreshSession).where(RefreshSession.user_id == user.id)) is not None


def test_login_me_refresh_rotation_and_logout(client):
    assert register(client).status_code == 201
    login = client.post("/api/v1/auth/login", json={
        "email": "STAFF@example.test", "password": "correct-horse-battery-9"
    })
    assert login.status_code == 200
    first = login.json()
    headers = {"Authorization": f"Bearer {first['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=headers).json()["email"] == "staff@example.test"

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert rotated.status_code == 200
    assert rotated.json()["refresh_token"] != first["refresh_token"]
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code == 401

    assert client.post("/api/v1/auth/logout", json={"refresh_token": rotated.json()["refresh_token"]}).status_code == 204
    assert client.post("/api/v1/auth/refresh", json={
        "refresh_token": rotated.json()["refresh_token"]
    }).status_code == 401


def test_bad_credentials_and_bad_access_token_are_rejected(client):
    assert register(client).status_code == 201
    assert client.post("/api/v1/auth/login", json={
        "email": "staff@example.test", "password": "not-the-password"
    }).status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer forged"}).status_code == 401


def test_auth_is_unavailable_without_environment_signing_secret(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.delenv("JWT_SECRET_KEY")
    get_settings.cache_clear()
    response = register(client)
    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication signing secret is not configured"


def test_warehouse_products_are_isolated_and_auth_required(client, db_session: Session):
    response = register(client)
    token = response.json()["access_token"]
    user = db_session.scalar(select(User).where(User.email == "staff@example.test"))
    warehouse = Warehouse(code="WH-A", name="Warehouse A")
    other = Warehouse(code="WH-B", name="Warehouse B")
    role = Role(module="warehouse", name="Staff")
    db_session.add_all([warehouse, other, role])
    db_session.flush()
    db_session.add(WarehouseMember(warehouse_id=warehouse.id, user_id=user.id, role_id=role.id))
    location = Location(warehouse_id=warehouse.id, code="A-01", name="Shelf A")
    db_session.add(location)
    db_session.add_all([
        Product(warehouse_id=warehouse.id, sku="A-1", name="Visible product"),
        Product(warehouse_id=other.id, sku="B-1", name="Secret product"),
    ])
    db_session.commit()
    headers = {"Authorization": f"Bearer {token}"}
    assert len(client.get("/api/v1/auth/warehouses", headers=headers).json()) == 1
    result = client.get(f"/api/v1/auth/warehouses/{warehouse.id}/products", headers=headers)
    assert result.status_code == 200
    assert [p["sku"] for p in result.json()] == ["A-1"]
    assert client.get(f"/api/v1/auth/warehouses/{other.id}/products", headers=headers).status_code == 404
    assert client.get(f"/api/v1/auth/warehouses/{warehouse.id}/products").status_code == 401
    assert client.post(
        f"/api/v1/auth/warehouses/{warehouse.id}/products", headers=headers,
        json={"sku": "NO", "name": "Staff must not create"},
    ).status_code == 403
    receipt = client.post(f"/api/v1/auth/warehouses/{warehouse.id}/inventory/transactions", headers=headers, json={
        "product_id": str(db_session.scalar(select(Product.id).where(Product.sku == "A-1"))),
        "location_id": str(location.id), "transaction_type": "receipt", "quantity": "5.000", "reason": "Delivery"
    })
    assert receipt.status_code == 201
    issue = client.post(f"/api/v1/auth/warehouses/{warehouse.id}/inventory/transactions", headers=headers, json={
        "product_id": str(db_session.scalar(select(Product.id).where(Product.sku == "A-1"))),
        "location_id": str(location.id), "transaction_type": "issue", "quantity": "2.000", "reason": "Order"
    })
    assert issue.status_code == 201
    assert issue.json()["quantity_after"] == "3.000"
    cross_warehouse_issue = client.post(
        f"/api/v1/auth/warehouses/{warehouse.id}/inventory/transactions", headers=headers, json={
            "product_id": str(db_session.scalar(select(Product.id).where(Product.sku == "B-1"))),
            "location_id": str(location.id), "transaction_type": "receipt", "quantity": "1.000", "reason": "Invalid"
        }
    )
    assert cross_warehouse_issue.status_code == 404


def test_cross_module_role_does_not_grant_warehouse_access(client, db_session: Session):
    token = register(client, "cross-module@example.test").json()["access_token"]
    user = db_session.scalar(select(User).where(User.email == "cross-module@example.test"))
    warehouse = Warehouse(code="WH-CROSS", name="Cross-module")
    non_warehouse_role = Role(module="smart_home", name="Home Admin")
    db_session.add_all([warehouse, non_warehouse_role])
    db_session.flush()
    db_session.add(WarehouseMember(warehouse_id=warehouse.id, user_id=user.id, role_id=non_warehouse_role.id))
    db_session.commit()
    response = client.get(
        f"/api/v1/auth/warehouses/{warehouse.id}/products",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 404


def test_admin_and_manager_user_scope_authorization(client, db_session: Session):
    assert register(client, "manager@example.test").status_code == 201
    manager = db_session.scalar(select(User).where(User.email == "manager@example.test"))
    warehouse = Warehouse(code="WH-M", name="Manager warehouse")
    manager_role = Role(module="warehouse", name="Manager")
    staff_role = Role(module="warehouse", name="Staff")
    db_session.add_all([warehouse, manager_role, staff_role])
    db_session.flush()
    db_session.add(WarehouseMember(warehouse_id=warehouse.id, user_id=manager.id, role_id=manager_role.id))
    target = User(auth_subject="local:target@example.test", email="target@example.test", display_name="Target", status="active")
    db_session.add(target)
    db_session.commit()
    access = client.post("/api/v1/auth/login", json={
        "email": "manager@example.test", "password": "correct-horse-battery-9"
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {access}"}
    created_product = client.post(
        f"/api/v1/auth/warehouses/{warehouse.id}/products", headers=headers,
        json={"sku": "M-1", "name": "Manager-created product"},
    )
    assert created_product.status_code == 201
    updated_product = client.patch(
        f"/api/v1/auth/warehouses/{warehouse.id}/products/{created_product.json()['id']}",
        headers=headers, json={"name": "Updated by manager"},
    )
    assert updated_product.status_code == 200
    assert updated_product.json()["name"] == "Updated by manager"
    assigned = client.put(
        f"/api/v1/auth/warehouses/{warehouse.id}/members/{target.id}?role_name=Staff", headers=headers
    )
    assert assigned.status_code == 204
    forbidden = client.put(
        f"/api/v1/auth/warehouses/{warehouse.id}/members/{target.id}?role_name=Manager", headers=headers
    )
    assert forbidden.status_code == 403


def test_admin_can_manage_users_and_assign_platform_roles(client, db_session: Session):
    assert register(client, "admin@example.test").status_code == 201
    new_user_registration = register(client, "newuser@example.test")
    assert new_user_registration.status_code == 201
    admin = db_session.scalar(select(User).where(User.email == "admin@example.test"))
    new_user = db_session.scalar(select(User).where(User.email == "newuser@example.test"))
    admin_role = Role(module="platform", name="Admin", is_system=True)
    db_session.add(admin_role)
    db_session.flush()
    db_session.add(UserRole(user_id=admin.id, role_id=admin_role.id, role_module="platform"))
    db_session.commit()
    token = client.post("/api/v1/auth/login", json={
        "email": "admin@example.test", "password": "correct-horse-battery-9"
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    new_user_headers = {"Authorization": f"Bearer {new_user_registration.json()['access_token']}"}
    assert client.get("/api/v1/auth/users", headers=headers).status_code == 200
    warehouse_result = client.post(
        "/api/v1/auth/warehouses", headers=headers, json={"code": "WH-ADMIN", "name": "Admin Warehouse"}
    )
    assert warehouse_result.status_code == 201
    assert len(client.get("/api/v1/auth/warehouses", headers=headers).json()) == 1
    assert client.put(f"/api/v1/auth/users/{new_user.id}/roles/Manager", headers=headers).status_code == 204
    assert client.patch(
        f"/api/v1/auth/users/{new_user.id}/status?new_status=suspended", headers=headers
    ).status_code == 200
    assert client.get("/api/v1/auth/me", headers=new_user_headers).status_code == 401


def test_forgot_password_does_not_claim_email_was_sent(client):
    response = client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.test"})
    assert response.status_code == 202
    assert response.json() == {"status": "email_not_configured", "email_sent": False}


def test_inventory_idempotency_header_prevents_duplicate_transactions(client, db_session: Session):
    token = register(client, "idempotent@example.test").json()["access_token"]
    user = db_session.scalar(select(User).where(User.email == "idempotent@example.test"))
    warehouse = Warehouse(code="WH-IDEMPOTENT", name="Idempotent Warehouse")
    role = Role(module="warehouse", name="Staff")
    db_session.add_all([warehouse, role]); db_session.flush()
    db_session.add(WarehouseMember(warehouse_id=warehouse.id, user_id=user.id, role_id=role.id))
    location = Location(warehouse_id=warehouse.id, code="ID-01", name="Idempotent shelf")
    product = Product(warehouse_id=warehouse.id, sku="IDEMPOTENT-1", name="Idempotent product")
    db_session.add_all([location, product]); db_session.commit()
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())}
    body = {"product_id": str(product.id), "location_id": str(location.id), "transaction_type": "receipt", "quantity": "2.000", "reason": "Retry-safe receipt"}
    first = client.post(f"/api/v1/auth/warehouses/{warehouse.id}/inventory/transactions", headers=headers, json=body)
    second = client.post(f"/api/v1/auth/warehouses/{warehouse.id}/inventory/transactions", headers=headers, json=body)
    assert first.status_code == second.status_code == 201
    assert first.json()["transaction_id"] == second.json()["transaction_id"]


def test_nfc_tags_support_product_warehouse_location_lookup_and_unbind(client, db_session: Session):
    token = register(client, "nfc@example.test").json()["access_token"]
    user = db_session.scalar(select(User).where(User.email == "nfc@example.test"))
    warehouse = Warehouse(code="WH-NFC", name="NFC Warehouse")
    role = Role(module="warehouse", name="Manager")
    db_session.add_all([warehouse, role]); db_session.flush()
    db_session.add(WarehouseMember(warehouse_id=warehouse.id, user_id=user.id, role_id=role.id))
    location = Location(warehouse_id=warehouse.id, code="NFC-01", name="NFC Shelf")
    product = Product(warehouse_id=warehouse.id, sku="NFC-1", name="NFC Product", description="Spec")
    db_session.add_all([location, product]); db_session.commit()
    headers = {"Authorization": f"Bearer {token}"}
    base = f"/api/v1/warehouse/warehouses/{warehouse.id}/nfc-tags"
    for uid, target_type, target_id in [("TAG-P", "product", product.id), ("TAG-W", "warehouse", warehouse.id), ("TAG-L", "location", location.id)]:
        response = client.post(base, headers=headers, json={"uid": uid, "target_type": target_type, "target_id": str(target_id)})
        assert response.status_code == 201
    duplicate = client.post(base, headers=headers, json={"uid": "TAG-P", "target_type": "warehouse", "target_id": str(warehouse.id)})
    assert duplicate.status_code == 409
    lookup = client.get(f"{base}/lookup", headers=headers, params={"uid": "TAG-P"})
    assert lookup.status_code == 200
    assert lookup.json()["data"] == {"name": "NFC Product", "sku": "NFC-1", "description": "Spec", "stock": "0"}
    tags = client.get(base, headers=headers).json()
    assert {tag["target_type"] for tag in tags} == {"product", "warehouse", "location"}
    assert client.delete(f"{base}/{next(tag['id'] for tag in tags if tag['target_type'] == 'product')}", headers=headers).status_code == 204
    assert client.post(base, headers=headers, json={"uid": "TAG-P", "target_type": "product", "target_id": str(product.id)}).status_code == 201
