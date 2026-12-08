import base64
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.auth import RefreshSession, Role, User, UserRole
from app.models.warehouse import Inventory, InventoryTransaction, Location, Product, Warehouse, WarehouseMember
from app.services.inventory import InsufficientInventoryError, apply_inventory_change
from app.schemas.auth import (
    ForgotPasswordRequest,
    InventoryChangeRequest,
    LoginRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
    WarehouseCreateRequest,
    WarehouseUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
ACCESS_TTL_SECONDS = 15 * 60
REFRESH_TTL = timedelta(days=30)
PBKDF2_ROUNDS = 310_000


def _secret() -> bytes:
    value = get_settings().jwt_secret_key
    if len(value.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="Authentication signing secret is not configured")
    return value.encode("utf-8")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${_b64(salt)}${_b64(digest)}"


def _verify_password(password: str, encoded: str | None) -> bool:
    if not encoded:
        return False
    try:
        algorithm, rounds, salt, expected = encoded.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.urlsafe_b64decode(salt + "=="), int(rounds)
        )
        return hmac.compare_digest(actual, base64.urlsafe_b64decode(expected + "=="))
    except (ValueError, TypeError):
        return False


def _access_token(user: User) -> str:
    now = datetime.now(UTC)
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64(json.dumps({
        "sub": str(user.id), "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ACCESS_TTL_SECONDS)).timestamp()),
        "jti": secrets.token_urlsafe(12), "typ": "access",
    }, separators=(",", ":")).encode())
    signature = _b64(hmac.new(_secret(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"


def _new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def _token_response(db: Session, user: User) -> TokenResponse:
    refresh = _new_refresh_token()
    db.add(RefreshSession(
        user_id=user.id,
        token_hash=hashlib.sha256(refresh.encode()).hexdigest(),
        expires_at=datetime.now(UTC) + REFRESH_TTL,
    ))
    db.commit()
    db.refresh(user)
    return TokenResponse(
        access_token=_access_token(user), refresh_token=refresh,
        expires_in=ACCESS_TTL_SECONDS, user=user,
    )


def _decode_access(token: str) -> UUID:
    try:
        header, payload, signature = token.split(".")
        header_claims = json.loads(base64.urlsafe_b64decode(header + "=="))
        if header_claims != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError
        expected = _b64(hmac.new(_secret(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
        if claims.get("typ") != "access" or int(claims["exp"]) <= int(datetime.now(UTC).timestamp()):
            raise ValueError
        return UUID(claims["sub"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise HTTPException(status_code=401, detail="Invalid or expired access token", headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer access token required", headers={"WWW-Authenticate": "Bearer"})
    user_id = _decode_access(authorization[7:])
    user = db.get(User, user_id)
    if user is None or user.status != "active":
        raise HTTPException(status_code=401, detail="User is unavailable")
    return user


def require_admin(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    admin = db.scalar(select(Role.id).join(UserRole, UserRole.role_id == Role.id).where(
        UserRole.user_id == user.id, Role.module == "platform", Role.name == "Admin", Role.status == "active"
    ))
    if admin is None:
        raise HTTPException(status_code=403, detail="Admin role required")
    return user


def warehouse_role(db: Session, user: User, warehouse_id: UUID) -> str:
    platform_admin = db.scalar(select(Role.id).join(UserRole, UserRole.role_id == Role.id).where(
        UserRole.user_id == user.id, Role.module == "platform", Role.name == "Admin", Role.status == "active"
    ))
    if platform_admin:
        return "Admin"
    result = db.execute(
        select(Role.name).join(WarehouseMember, WarehouseMember.role_id == Role.id).where(
            WarehouseMember.user_id == user.id,
            WarehouseMember.warehouse_id == warehouse_id,
            WarehouseMember.status == "active",
            Role.module == "warehouse",
            Role.status == "active",
        )
    ).scalar_one_or_none()
    if result is None:
        raise HTTPException(status_code=404, detail="Warehouse not found")
    return result


@router.get("/warehouses")
def list_warehouses(
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> list[dict[str, str]]:
    is_admin = db.scalar(select(Role.id).join(UserRole, UserRole.role_id == Role.id).where(
        UserRole.user_id == user.id, Role.module == "platform", Role.name == "Admin", Role.status == "active"
    )) is not None
    query = select(Warehouse).order_by(Warehouse.code)
    if not is_admin:
        query = query.join(WarehouseMember, WarehouseMember.warehouse_id == Warehouse.id).where(
            WarehouseMember.user_id == user.id, WarehouseMember.status == "active"
        )
    rows = db.scalars(query).all()
    return [{"id": str(row.id), "code": row.code, "name": row.name, "status": row.status} for row in rows]


@router.post("/warehouses", status_code=201)
def create_warehouse(
    body: WarehouseCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    warehouse = Warehouse(code=body.code, name=body.name, owner_user_id=admin.id)
    db.add(warehouse)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Warehouse code already exists") from exc
    db.refresh(warehouse)
    return {"id": str(warehouse.id), "code": warehouse.code, "name": warehouse.name, "status": warehouse.status}


@router.patch("/warehouses/{warehouse_id}")
def update_warehouse(
    warehouse_id: UUID,
    body: WarehouseUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if warehouse_role(db, user, warehouse_id) not in {"Admin", "Manager"}:
        raise HTTPException(status_code=403, detail="Manager or Admin role required")
    warehouse = db.get(Warehouse, warehouse_id)
    values = body.model_dump(exclude_unset=True)
    if values.get("status") not in {None, "active", "inactive", "archived"}:
        raise HTTPException(status_code=422, detail="Invalid warehouse status")
    for key, value in values.items():
        setattr(warehouse, key, value)
    db.commit()
    db.refresh(warehouse)
    return {"id": str(warehouse.id), "code": warehouse.code, "name": warehouse.name, "status": warehouse.status}


@router.get("/warehouses/{warehouse_id}/products")
def list_products(
    warehouse_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, str]]:
    warehouse_role(db, user, warehouse_id)
    rows = db.scalars(select(Product).where(Product.warehouse_id == warehouse_id, Product.status == "active")).all()
    return [{"id": str(row.id), "sku": row.sku, "name": row.name, "unit": row.unit} for row in rows]


@router.post("/warehouses/{warehouse_id}/products", status_code=201)
def create_product(
    warehouse_id: UUID,
    body: ProductCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if warehouse_role(db, user, warehouse_id) not in {"Admin", "Manager"}:
        raise HTTPException(status_code=403, detail="Manager or Admin role required")
    product = Product(warehouse_id=warehouse_id, **body.model_dump())
    db.add(product)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="SKU already exists in this warehouse") from exc
    db.refresh(product)
    return {"id": str(product.id), "sku": product.sku, "name": product.name, "unit": product.unit}


@router.patch("/warehouses/{warehouse_id}/products/{product_id}")
def update_product(
    warehouse_id: UUID,
    product_id: UUID,
    body: ProductUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if warehouse_role(db, user, warehouse_id) not in {"Admin", "Manager"}:
        raise HTTPException(status_code=403, detail="Manager or Admin role required")
    product = db.scalar(select(Product).where(Product.id == product_id, Product.warehouse_id == warehouse_id))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found in this warehouse")
    values = body.model_dump(exclude_unset=True)
    if values.get("status") not in {None, "active", "inactive", "archived"}:
        raise HTTPException(status_code=422, detail="Invalid product status")
    for key, value in values.items():
        setattr(product, key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="SKU already exists in this warehouse") from exc
    db.refresh(product)
    return {"id": str(product.id), "sku": product.sku, "name": product.name, "unit": product.unit, "status": product.status}


@router.post("/warehouses/{warehouse_id}/inventory/transactions", status_code=201)
def inventory_transaction(
    warehouse_id: UUID,
    body: InventoryChangeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    idempotency_key: UUID | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, str | int]:
    role = warehouse_role(db, user, warehouse_id)
    if role not in {"Admin", "Manager", "Staff"}:
        raise HTTPException(status_code=403, detail="Inventory permission required")
    if body.transaction_type not in {"receipt", "issue"}:
        raise HTTPException(status_code=422, detail="transaction_type must be receipt or issue")
    product = db.scalar(select(Product.id).where(Product.id == body.product_id, Product.warehouse_id == warehouse_id))
    location = db.scalar(select(Location.id).where(Location.id == body.location_id, Location.warehouse_id == warehouse_id))
    if product is None or location is None:
        raise HTTPException(status_code=404, detail="Product or location not found in this warehouse")
    quantity = Decimal(str(body.quantity)).quantize(Decimal("0.001"))
    delta = quantity if body.transaction_type == "receipt" else -quantity
    try:
        result = apply_inventory_change(
            db, warehouse_id=warehouse_id, product_id=body.product_id, location_id=body.location_id,
            user_id=user.id, quantity_delta=delta, transaction_type=body.transaction_type, reason=body.reason,
            idempotency_key=idempotency_key,
        )
        db.commit()
    except InsufficientInventoryError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Insufficient inventory") from exc
    balance = db.scalar(select(Inventory).where(
        Inventory.warehouse_id == warehouse_id,
        Inventory.product_id == body.product_id,
        Inventory.location_id == body.location_id,
    ))
    return {
        "transaction_id": str(result.id),
        "quantity_after": str(result.quantity_after),
        "version": balance.version if balance else 0,
    }


@router.put("/warehouses/{warehouse_id}/members/{member_user_id}", status_code=204)
def assign_warehouse_role(
    warehouse_id: UUID,
    member_user_id: UUID,
    role_name: str,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    actor_role = warehouse_role(db, actor, warehouse_id)
    if actor_role not in {"Admin", "Manager"}:
        raise HTTPException(status_code=403, detail="Manager or Admin role required")
    if actor_role != "Admin" and role_name != "Staff":
        raise HTTPException(status_code=403, detail="Managers may only assign Staff within their warehouse")
    if role_name not in {"Manager", "Staff"}:
        raise HTTPException(status_code=422, detail="Warehouse role must be Manager or Staff")
    member = db.get(User, member_user_id)
    role = db.scalar(select(Role).where(Role.module == "warehouse", Role.name == role_name, Role.status == "active"))
    if member is None:
        raise HTTPException(status_code=404, detail="User not found")
    if role is None:
        role = Role(module="warehouse", name=role_name, is_system=True)
        db.add(role)
        db.flush()
    membership = db.scalar(select(WarehouseMember).where(
        WarehouseMember.warehouse_id == warehouse_id, WarehouseMember.user_id == member_user_id
    ))
    if membership is None:
        membership = WarehouseMember(warehouse_id=warehouse_id, user_id=member_user_id, role_id=role.id, status="active")
        db.add(membership)
    else:
        membership.role_id = role.id
        membership.status = "active"
    db.commit()


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    _secret()
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(status_code=409, detail="Email is already registered")
    user = User(
        auth_subject=f"local:{body.email.lower()}", email=body.email.lower(),
        display_name=body.display_name.strip(), password_hash=_password_hash(body.password), status="active",
    )
    db.add(user)
    try:
        db.flush()
        staff_role = db.scalar(select(Role).where(Role.module == "platform", Role.name == "Staff"))
        if staff_role is None:
            staff_role = Role(module="platform", name="Staff", description="Default registered user", is_system=True)
            db.add(staff_role)
            db.flush()
        db.add(UserRole(user_id=user.id, role_id=staff_role.id, role_module="platform"))
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email is already registered") from exc
    return _token_response(db, user)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    _secret()
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user is None or user.status != "active" or not _verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password", headers={"WWW-Authenticate": "Bearer"})
    user.last_login_at = datetime.now(UTC)
    db.commit()
    return _token_response(db, user)


@router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    _secret()
    token_hash = hashlib.sha256(body.refresh_token.encode()).hexdigest()
    session = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == token_hash))
    now = datetime.now(UTC)
    if session is None or session.revoked_at is not None or session.expires_at.replace(tzinfo=UTC) <= now:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
    session.revoked_at = now
    user = db.get(User, session.user_id)
    if user is None or user.status != "active":
        db.commit()
        raise HTTPException(status_code=401, detail="User is unavailable")
    return _token_response(db, user)


@router.post("/logout", status_code=204)
def logout(body: RefreshRequest, db: Session = Depends(get_db)) -> None:
    token_hash = hashlib.sha256(body.refresh_token.encode()).hexdigest()
    session = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == token_hash))
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        db.commit()


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.get("/users", response_model=list[UserResponse])
def list_users(
    _admin: User = Depends(require_admin), db: Session = Depends(get_db),
) -> list[User]:
    return list(db.scalars(select(User).order_by(User.created_at.desc())).all())


@router.put("/users/{user_id}/roles/{role_name}", status_code=204)
def assign_platform_role(
    user_id: UUID,
    role_name: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    if role_name not in {"Admin", "Manager", "Staff"}:
        raise HTTPException(status_code=422, detail="Role must be Admin, Manager, or Staff")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    role = db.scalar(select(Role).where(Role.module == "platform", Role.name == role_name))
    if role is None:
        role = Role(module="platform", name=role_name, is_system=True)
        db.add(role)
        db.flush()
    if db.get(UserRole, (user_id, role.id)) is None:
        db.add(UserRole(user_id=user_id, role_id=role.id, role_module="platform"))
    db.commit()


@router.patch("/users/{user_id}/status", response_model=UserResponse)
def update_user_status(
    user_id: UUID,
    new_status: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> User:
    if new_status not in {"active", "suspended", "deleted"}:
        raise HTTPException(status_code=422, detail="Status must be active, suspended, or deleted")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    user.status = new_status
    db.commit()
    db.refresh(user)
    return user


@router.post("/forgot-password", status_code=202)
def forgot_password(body: ForgotPasswordRequest, db: Session = Depends(get_db)) -> dict[str, str | bool]:
    del body, db
    # Intentionally no reset token is issued or claimed to have been emailed until a mail provider is configured.
    return {"status": "email_not_configured", "email_sent": False}
