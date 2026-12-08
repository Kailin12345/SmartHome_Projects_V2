import hashlib
import json
from datetime import UTC, datetime, time
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.auth import get_current_user, require_admin, warehouse_role
from app.db.session import get_db
from app.models.auth import User
from app.models.warehouse import (
    Category, Inventory, InventoryTransaction, Location, Product, ProductImage,
    ProductNfcTag, Warehouse, WarehouseMember, WarehouseNfcTag, LocationNfcTag,
)
from app.schemas.warehouse import (
    CategoryRequest, DashboardResponse, LocationPatch, LocationRequest, NfcBindRequest,
    NfcStatusPatch, ProductPatch, ProductRequest, StockMovementRequest, WarehouseRequest,
)
from app.services.inventory import InventoryConflictError, InsufficientInventoryError, apply_inventory_change
from app.models.warehouse import SyncLog
from app.schemas.sync import SyncBatchRequest, SyncBatchResponse, SyncOperationResult
from app.core.config import get_settings

router = APIRouter(prefix="/warehouse", tags=["warehouse"])


def _access(db: Session, user: User, warehouse_id: UUID, write: bool = False) -> None:
    role = warehouse_role(db, user, warehouse_id)
    if write and role not in {"Admin", "Manager"}:
        raise HTTPException(403, "需要倉庫管理者權限")


def _product(row: Product, stock: Decimal = Decimal("0")) -> dict:
    return {
        "id": str(row.id), "sku": row.sku, "barcode": row.barcode, "name": row.name,
        "category_id": str(row.category_id) if row.category_id else None, "unit": row.unit,
        "unit_cost": str(row.unit_cost) if row.unit_cost is not None else None,
        "low_stock_threshold": str(row.low_stock_threshold), "description": row.description,
        "status": row.status, "stock": str(stock),
    }


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    warehouse_ids = select(Warehouse.id).join(WarehouseMember, WarehouseMember.warehouse_id == Warehouse.id).where(
        WarehouseMember.user_id == user.id, WarehouseMember.status == "active"
    )
    # Admin users may view every warehouse; regular users see their memberships.
    from app.models.auth import Role, UserRole
    is_admin = db.scalar(select(Role.id).join(UserRole, UserRole.role_id == Role.id).where(
        UserRole.user_id == user.id, Role.module == "platform", Role.name == "Admin", Role.status == "active"
    )) is not None
    ids = None if is_admin else [row[0] for row in db.execute(warehouse_ids)]
    def scoped(query):
        return query if ids is None else query.where(Product.warehouse_id.in_(ids))
    product_count = db.scalar(scoped(select(func.count(Product.id)).where(Product.status == "active"))) or 0
    warehouse_count = db.scalar(select(func.count(Warehouse.id)).where(Warehouse.id.in_(ids))) if ids is not None else db.scalar(select(func.count(Warehouse.id)))
    stock_query = select(func.coalesce(func.sum(Inventory.quantity), 0))
    if ids is not None: stock_query = stock_query.where(Inventory.warehouse_id.in_(ids))
    total = db.scalar(stock_query) or Decimal("0")
    start = datetime.combine(datetime.now(UTC).date(), time.min, tzinfo=UTC)
    tx_query = select(InventoryTransaction).join(Inventory).where(InventoryTransaction.created_at >= start)
    if ids is not None: tx_query = tx_query.where(Inventory.warehouse_id.in_(ids))
    txs = list(db.scalars(tx_query.order_by(InventoryTransaction.created_at.desc()).limit(10)).all())
    totals = select(
        func.coalesce(func.sum(case((InventoryTransaction.transaction_type == "receipt", InventoryTransaction.quantity_delta), else_=0)), 0),
        func.coalesce(func.sum(case((InventoryTransaction.transaction_type == "issue", -InventoryTransaction.quantity_delta), else_=0)), 0),
    ).select_from(InventoryTransaction).join(Inventory).where(InventoryTransaction.created_at >= start)
    if ids is not None: totals = totals.where(Inventory.warehouse_id.in_(ids))
    receipts, issues = db.execute(totals).one()
    return DashboardResponse(warehouse_count=warehouse_count or 0, product_count=product_count,
        total_stock=total, today_receipts=receipts, today_issues=issues,
        recent_movements=[{"id": str(t.id), "type": t.transaction_type, "quantity": str(t.quantity_delta),
            "after": str(t.quantity_after), "reason": t.reason, "created_at": t.created_at} for t in txs])


@router.get("/warehouses")
def warehouses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.api.v1.auth import list_warehouses
    return list_warehouses(user, db)


@router.post("/warehouses", status_code=201)
def create_warehouse(body: WarehouseRequest, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    row = Warehouse(code=body.code, name=body.name, owner_user_id=admin.id)
    db.add(row)
    try:
        db.commit(); db.refresh(row)
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409, "倉庫代碼已存在") from exc
    return {"id": str(row.id), "code": row.code, "name": row.name, "status": row.status}


@router.get("/warehouses/{warehouse_id}")
def warehouse_detail(warehouse_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id)
    row = db.get(Warehouse, warehouse_id)
    if row is None: raise HTTPException(404, "找不到倉庫")
    return {"id": str(row.id), "code": row.code, "name": row.name, "status": row.status, "created_at": row.created_at}


@router.delete("/warehouses/{warehouse_id}", status_code=204)
def delete_warehouse(warehouse_id: UUID, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(Warehouse, warehouse_id)
    if row is None: raise HTTPException(404, "找不到倉庫")
    products = db.scalar(select(func.count(Product.id)).where(Product.warehouse_id == warehouse_id)) or 0
    if products: raise HTTPException(409, "倉庫仍有商品或庫存關聯，請先封存資料")
    db.delete(row); db.commit()


@router.get("/warehouses/{warehouse_id}/categories")
def categories(warehouse_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id)
    return [{"id": str(x.id), "name": x.name, "description": x.description} for x in db.scalars(select(Category).where(Category.warehouse_id == warehouse_id).order_by(Category.name)).all()]


@router.post("/warehouses/{warehouse_id}/categories", status_code=201)
def create_category(warehouse_id: UUID, body: CategoryRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True); row = Category(warehouse_id=warehouse_id, **body.model_dump()); db.add(row)
    try: db.commit(); db.refresh(row)
    except IntegrityError as exc: db.rollback(); raise HTTPException(409, "分類名稱已存在") from exc
    return {"id": str(row.id), "name": row.name, "description": row.description}


@router.get("/warehouses/{warehouse_id}/locations")
def locations(warehouse_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id)
    return [{"id": str(x.id), "code": x.code, "name": x.name} for x in db.scalars(select(Location).where(Location.warehouse_id == warehouse_id).order_by(Location.code)).all()]


@router.post("/warehouses/{warehouse_id}/locations", status_code=201)
def create_location(warehouse_id: UUID, body: LocationRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True); row = Location(warehouse_id=warehouse_id, **body.model_dump()); db.add(row)
    try: db.commit(); db.refresh(row)
    except IntegrityError as exc: db.rollback(); raise HTTPException(409, "庫位代碼已存在") from exc
    return {"id": str(row.id), "code": row.code, "name": row.name}


@router.patch("/warehouses/{warehouse_id}/locations/{location_id}")
def update_location(warehouse_id: UUID, location_id: UUID, body: LocationPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True)
    row = db.scalar(select(Location).where(Location.id == location_id, Location.warehouse_id == warehouse_id))
    if row is None:
        raise HTTPException(404, "找不到儲位")
    values = body.model_dump(exclude_unset=True)
    if values.get("status") not in {None, "active", "inactive", "archived"}:
        raise HTTPException(422, "儲位狀態無效")
    for key, value in values.items():
        setattr(row, key, value)
    try:
        db.commit(); db.refresh(row)
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409, "儲位代碼已存在") from exc
    return {"id": str(row.id), "code": row.code, "name": row.name, "status": row.status}


@router.delete("/warehouses/{warehouse_id}/locations/{location_id}", status_code=204)
def delete_location(warehouse_id: UUID, location_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True)
    row = db.scalar(select(Location).where(Location.id == location_id, Location.warehouse_id == warehouse_id))
    if row is None:
        raise HTTPException(404, "找不到儲位")
    if db.scalar(select(func.count(Inventory.id)).where(Inventory.location_id == location_id)):
        raise HTTPException(409, "儲位仍有庫存關聯，請先清空庫存")
    db.delete(row); db.commit()


@router.get("/warehouses/{warehouse_id}/products")
def products(warehouse_id: UUID, q: str | None = Query(default=None), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id)
    query = select(Product).where(Product.warehouse_id == warehouse_id, Product.status == "active").order_by(Product.name)
    if q: query = query.where((Product.name.ilike(f"%{q}%")) | (Product.sku.ilike(f"%{q}%")) | (Product.barcode.ilike(f"%{q}%")))
    rows = db.scalars(query).all()
    result = []
    for row in rows:
        total = db.scalar(select(func.coalesce(func.sum(Inventory.quantity), 0)).where(Inventory.product_id == row.id)) or Decimal("0")
        result.append(_product(row, total))
    return result


@router.get("/warehouses/{warehouse_id}/products/{product_id}")
def product_detail(warehouse_id: UUID, product_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id)
    row = db.scalar(select(Product).where(Product.id == product_id, Product.warehouse_id == warehouse_id))
    if row is None:
        raise HTTPException(404, "找不到商品")
    stock = db.scalar(select(func.coalesce(func.sum(Inventory.quantity), 0)).where(Inventory.product_id == row.id)) or Decimal("0")
    images = db.scalars(select(ProductImage).where(ProductImage.product_id == row.id, ProductImage.status == "active").order_by(ProductImage.sort_order)).all()
    return {**_product(row, stock), "images": [{"id": str(image.id), "url": image.image_url, "alt": image.alt_text} for image in images]}


@router.post("/warehouses/{warehouse_id}/products", status_code=201)
def create_product(warehouse_id: UUID, body: ProductRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True)
    data = body.model_dump(); image_url = data.pop("image_url")
    row = Product(warehouse_id=warehouse_id, **data); db.add(row)
    try:
        db.flush()
        if image_url: db.add(ProductImage(product_id=row.id, image_url=image_url))
        db.commit(); db.refresh(row)
    except IntegrityError as exc: db.rollback(); raise HTTPException(409, "SKU、條碼或分類關聯已存在/無效") from exc
    return _product(row)


@router.patch("/warehouses/{warehouse_id}/products/{product_id}")
def update_product(warehouse_id: UUID, product_id: UUID, body: ProductPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True); row = db.scalar(select(Product).where(Product.id == product_id, Product.warehouse_id == warehouse_id))
    if row is None: raise HTTPException(404, "找不到商品")
    for key, value in body.model_dump(exclude_unset=True).items(): setattr(row, key, value)
    try: db.commit(); db.refresh(row)
    except IntegrityError as exc: db.rollback(); raise HTTPException(409, "SKU、條碼或分類關聯已存在/無效") from exc
    return _product(row)


@router.delete("/warehouses/{warehouse_id}/products/{product_id}", status_code=204)
def delete_product(warehouse_id: UUID, product_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True); row = db.scalar(select(Product).where(Product.id == product_id, Product.warehouse_id == warehouse_id))
    if row is None: raise HTTPException(404, "找不到商品")
    if db.scalar(select(func.count(InventoryTransaction.id)).join(Inventory).where(Inventory.product_id == product_id)): raise HTTPException(409, "商品已有庫存異動紀錄，請改為停用")
    db.delete(row); db.commit()


@router.get("/warehouses/{warehouse_id}/inventory")
def inventory(warehouse_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id)
    rows = db.execute(select(Inventory, Product, Location).join(Product, Product.id == Inventory.product_id).join(Location, Location.id == Inventory.location_id).where(Inventory.warehouse_id == warehouse_id)).all()
    return [{"id": str(inv.id), "product_id": str(product.id), "product_name": product.name, "sku": product.sku, "location_id": str(location.id), "location": location.name, "quantity": str(inv.quantity), "low_stock": inv.quantity <= product.low_stock_threshold, "version": inv.version} for inv, product, location in rows]


@router.post("/warehouses/{warehouse_id}/inventory/movements", status_code=201)
def movement(warehouse_id: UUID, body: StockMovementRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db), idempotency_key: UUID | None = Header(default=None, alias="Idempotency-Key")):
    _access(db, user, warehouse_id)
    if not db.scalar(select(Product.id).where(Product.id == body.product_id, Product.warehouse_id == warehouse_id)) or not db.scalar(select(Location.id).where(Location.id == body.location_id, Location.warehouse_id == warehouse_id)): raise HTTPException(404, "商品或庫位不屬於此倉庫")
    delta = body.quantity if body.transaction_type == "receipt" else -body.quantity
    if body.transaction_type == "adjustment":
        current = db.scalar(select(Inventory.quantity).where(Inventory.product_id == body.product_id, Inventory.location_id == body.location_id)) or Decimal("0")
        delta = body.quantity - current
        if delta == 0: raise HTTPException(422, "調整後數量不可與目前庫存相同")
    try:
        tx = apply_inventory_change(db, warehouse_id=warehouse_id, product_id=body.product_id, location_id=body.location_id, user_id=user.id, quantity_delta=delta, transaction_type=body.transaction_type, reason=body.reason, idempotency_key=idempotency_key)
        db.commit()
    except InsufficientInventoryError as exc: db.rollback(); raise HTTPException(409, "庫存不足，無法出庫或調整") from exc
    return {"id": str(tx.id), "quantity_delta": str(tx.quantity_delta), "quantity_after": str(tx.quantity_after), "message": "庫存異動已記錄"}


@router.get("/warehouses/{warehouse_id}/inventory/movements")
def movements(warehouse_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id)
    rows = db.scalars(select(InventoryTransaction).join(Inventory).where(Inventory.warehouse_id == warehouse_id).order_by(InventoryTransaction.created_at.desc()).limit(100)).all()
    return [{"id": str(x.id), "type": x.transaction_type, "delta": str(x.quantity_delta), "after": str(x.quantity_after), "reason": x.reason, "created_at": x.created_at} for x in rows]


def _fingerprint(uid: str) -> str: return hashlib.sha256(uid.strip().upper().encode()).hexdigest()


@router.get("/warehouses/{warehouse_id}/nfc")
def nfc_list(warehouse_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id)
    rows = db.scalars(select(ProductNfcTag).join(Product).where(Product.warehouse_id == warehouse_id).order_by(ProductNfcTag.created_at.desc())).all()
    return [{"id": str(x.id), "uid_fingerprint": x.uid_fingerprint, "product_id": str(x.product_id), "status": x.status, "created_at": x.created_at} for x in rows]


@router.post("/warehouses/{warehouse_id}/nfc/bind", status_code=201)
def bind_nfc(warehouse_id: UUID, body: NfcBindRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True)
    if not db.scalar(select(Product.id).where(Product.id == body.product_id, Product.warehouse_id == warehouse_id)): raise HTTPException(404, "找不到商品")
    fingerprint = _fingerprint(body.uid)
    if db.scalar(select(ProductNfcTag.id).where(ProductNfcTag.uid_fingerprint == fingerprint)): raise HTTPException(409, "此 NFC UID 已綁定")
    row = ProductNfcTag(product_id=body.product_id, uid_fingerprint=fingerprint, fingerprint_key_version="sha256-v1")
    db.add(row); db.commit(); db.refresh(row)
    return {"id": str(row.id), "uid_fingerprint": row.uid_fingerprint, "product_id": str(row.product_id), "status": row.status, "message": "NFC 已綁定"}


@router.get("/warehouses/{warehouse_id}/nfc/lookup")
def lookup_nfc(warehouse_id: UUID, uid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id); row = db.scalar(select(ProductNfcTag).join(Product).where(Product.warehouse_id == warehouse_id, ProductNfcTag.uid_fingerprint == _fingerprint(uid)))
    if row is None: raise HTTPException(404, "NFC UID 尚未綁定")
    return {"uid_fingerprint": row.uid_fingerprint, "product_id": str(row.product_id), "status": row.status}


@router.patch("/warehouses/{warehouse_id}/nfc/{tag_id}")
def update_nfc(warehouse_id: UUID, tag_id: UUID, body: NfcStatusPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True)
    row = db.scalar(select(ProductNfcTag).join(Product).where(ProductNfcTag.id == tag_id, Product.warehouse_id == warehouse_id))
    if row is None or body.status not in {"active", "disabled", "lost"}: raise HTTPException(422, "NFC 或狀態無效")
    row.status = body.status; db.commit(); return {"id": str(row.id), "status": row.status, "message": "NFC 狀態已更新"}


@router.get("/warehouses/{warehouse_id}/nfc-tags")
def nfc_tags(warehouse_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """List all NFC bindings for products, the warehouse, and locations."""
    _access(db, user, warehouse_id)
    result = []
    for tag in db.scalars(select(ProductNfcTag).join(Product).where(Product.warehouse_id == warehouse_id)).all():
        product = db.get(Product, tag.product_id)
        stock = db.scalar(select(func.coalesce(func.sum(Inventory.quantity), 0)).where(Inventory.product_id == tag.product_id)) or Decimal("0")
        result.append({"id": str(tag.id), "target_type": "product", "target_id": str(tag.product_id), "uid_fingerprint": tag.uid_fingerprint, "status": tag.status, "created_at": tag.created_at, "data": {"name": product.name, "sku": product.sku, "description": product.description, "stock": str(stock)}})
    for tag in db.scalars(select(WarehouseNfcTag).where(WarehouseNfcTag.warehouse_id == warehouse_id)).all():
        warehouse = db.get(Warehouse, tag.warehouse_id)
        result.append({"id": str(tag.id), "target_type": "warehouse", "target_id": str(tag.warehouse_id), "uid_fingerprint": tag.uid_fingerprint, "status": tag.status, "created_at": tag.created_at, "data": {"name": warehouse.name, "code": warehouse.code}})
    for tag in db.scalars(select(LocationNfcTag).join(Location).where(Location.warehouse_id == warehouse_id)).all():
        location = db.get(Location, tag.location_id)
        result.append({"id": str(tag.id), "target_type": "location", "target_id": str(tag.location_id), "uid_fingerprint": tag.uid_fingerprint, "status": tag.status, "created_at": tag.created_at, "data": {"name": location.name, "code": location.code}})
    return sorted(result, key=lambda row: row["created_at"], reverse=True)


@router.post("/warehouses/{warehouse_id}/nfc-tags", status_code=201)
def bind_nfc_tag(warehouse_id: UUID, body: NfcBindRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True)
    target_id = body.target_id or body.product_id
    if target_id is None: raise HTTPException(422, "必須指定綁定目標")
    fingerprint = _fingerprint(body.uid)
    if any(db.scalar(select(model.id).where(model.uid_fingerprint == fingerprint)) for model in (ProductNfcTag, WarehouseNfcTag, LocationNfcTag)):
        raise HTTPException(409, "此 NFC UID 已綁定")
    if body.target_type == "product":
        if not db.scalar(select(Product.id).where(Product.id == target_id, Product.warehouse_id == warehouse_id)): raise HTTPException(404, "商品不存在")
        row = ProductNfcTag(product_id=target_id, uid_fingerprint=fingerprint, fingerprint_key_version="sha256-v1")
    elif body.target_type == "warehouse":
        if target_id != warehouse_id or db.get(Warehouse, target_id) is None: raise HTTPException(404, "倉庫不存在")
        row = WarehouseNfcTag(warehouse_id=target_id, uid_fingerprint=fingerprint, fingerprint_key_version="sha256-v1")
    elif body.target_type == "location":
        if not db.scalar(select(Location.id).where(Location.id == target_id, Location.warehouse_id == warehouse_id)): raise HTTPException(404, "儲位不存在")
        row = LocationNfcTag(location_id=target_id, uid_fingerprint=fingerprint, fingerprint_key_version="sha256-v1")
    else: raise HTTPException(422, "NFC 綁定目標無效")
    db.add(row); db.commit(); db.refresh(row)
    return {"id": str(row.id), "target_type": body.target_type, "target_id": str(target_id), "uid_fingerprint": row.uid_fingerprint, "status": row.status, "message": "NFC 已綁定"}


@router.get("/warehouses/{warehouse_id}/nfc-tags/lookup")
def lookup_nfc_tag(warehouse_id: UUID, uid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id)
    fingerprint = _fingerprint(uid)
    product_tag = db.scalar(select(ProductNfcTag).join(Product).where(Product.warehouse_id == warehouse_id, ProductNfcTag.uid_fingerprint == fingerprint))
    if product_tag:
        product = db.get(Product, product_tag.product_id)
        stock = db.scalar(select(func.coalesce(func.sum(Inventory.quantity), 0)).where(Inventory.product_id == product.id)) or Decimal("0")
        return {"uid_fingerprint": fingerprint, "target_type": "product", "target_id": str(product.id), "status": product_tag.status, "data": {"name": product.name, "sku": product.sku, "description": product.description, "stock": str(stock)}}
    warehouse_tag = db.scalar(select(WarehouseNfcTag).where(WarehouseNfcTag.warehouse_id == warehouse_id, WarehouseNfcTag.uid_fingerprint == fingerprint))
    if warehouse_tag:
        warehouse = db.get(Warehouse, warehouse_id)
        return {"uid_fingerprint": fingerprint, "target_type": "warehouse", "target_id": str(warehouse.id), "status": warehouse_tag.status, "data": {"name": warehouse.name, "code": warehouse.code}}
    location_tag = db.scalar(select(LocationNfcTag).join(Location).where(Location.warehouse_id == warehouse_id, LocationNfcTag.uid_fingerprint == fingerprint))
    if location_tag:
        location = db.get(Location, location_tag.location_id)
        return {"uid_fingerprint": fingerprint, "target_type": "location", "target_id": str(location.id), "status": location_tag.status, "data": {"name": location.name, "code": location.code}}
    raise HTTPException(404, "NFC UID 尚未綁定")


@router.delete("/warehouses/{warehouse_id}/nfc-tags/{tag_id}", status_code=204)
def unbind_nfc_tag(warehouse_id: UUID, tag_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True)
    row = db.scalar(select(ProductNfcTag).join(Product).where(ProductNfcTag.id == tag_id, Product.warehouse_id == warehouse_id))
    if row is None: row = db.scalar(select(WarehouseNfcTag).where(WarehouseNfcTag.id == tag_id, WarehouseNfcTag.warehouse_id == warehouse_id))
    if row is None: row = db.scalar(select(LocationNfcTag).join(Location).where(LocationNfcTag.id == tag_id, Location.warehouse_id == warehouse_id))
    if row is None: raise HTTPException(404, "NFC 標籤不存在")
    db.delete(row); db.commit()


@router.patch("/warehouses/{warehouse_id}/nfc-tags/{tag_id}")
def update_nfc_tag(warehouse_id: UUID, tag_id: UUID, body: NfcStatusPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _access(db, user, warehouse_id, True)
    row = db.scalar(select(ProductNfcTag).join(Product).where(ProductNfcTag.id == tag_id, Product.warehouse_id == warehouse_id))
    if row is None: row = db.scalar(select(WarehouseNfcTag).where(WarehouseNfcTag.id == tag_id, WarehouseNfcTag.warehouse_id == warehouse_id))
    if row is None: row = db.scalar(select(LocationNfcTag).join(Location).where(LocationNfcTag.id == tag_id, Location.warehouse_id == warehouse_id))
    if row is None or body.status not in {"active", "disabled", "lost"}: raise HTTPException(422, "NFC 或狀態無效")
    row.status = body.status; db.commit(); return {"id": str(row.id), "status": row.status, "message": "NFC 狀態已更新"}


@router.get("/system/settings")
def system_settings(user: User = Depends(get_current_user)):
    settings = get_settings()
    return {
        "app_name": settings.app_name,
        "api_version": settings.api_version,
        "environment": settings.app_env,
        "allowed_origins": settings.allowed_origins,
        "inventory_precision": 3,
        "nfc_fingerprint": "SHA-256",
    }


@router.post("/sync", response_model=SyncBatchResponse)
def synchronize_offline_operations(
    body: SyncBatchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SyncBatchResponse:
    results: list[SyncOperationResult] = []
    for operation in body.operations:
        payload_hash = hashlib.sha256(
            json.dumps(operation.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        existing = db.scalar(select(SyncLog).where(
            SyncLog.user_id == user.id, SyncLog.operation_id == operation.operation_id
        ))
        if existing is not None:
            if existing.payload_hash == payload_hash:
                results.append(SyncOperationResult(operation_id=operation.operation_id, status="duplicate"))
            else:
                results.append(SyncOperationResult(operation_id=operation.operation_id, status="conflict", detail="operation_id 已被不同內容使用"))
            continue

        log = SyncLog(
            user_id=user.id,
            operation_id=operation.operation_id,
            device_id=operation.device_id,
            client_created_at=operation.client_created_at,
            module="warehouse",
            operation_type=f"stock.{operation.transaction_type}",
            payload_hash=payload_hash,
            status="received",
        )
        db.add(log)
        try:
            _access(db, user, operation.warehouse_id)
            product_exists = db.scalar(select(Product.id).where(Product.id == operation.product_id, Product.warehouse_id == operation.warehouse_id))
            location_exists = db.scalar(select(Location.id).where(Location.id == operation.location_id, Location.warehouse_id == operation.warehouse_id))
            if not product_exists or not location_exists:
                raise ValueError("商品或庫位不屬於指定倉庫")
            current = db.scalar(select(Inventory.quantity).where(
                Inventory.product_id == operation.product_id, Inventory.location_id == operation.location_id
            )) or Decimal("0")
            delta = operation.quantity if operation.transaction_type == "receipt" else -operation.quantity
            if operation.transaction_type == "adjustment":
                delta = operation.quantity - current
                if delta == 0:
                    raise ValueError("調整後數量不可與目前庫存相同")
            transaction = apply_inventory_change(
                db,
                warehouse_id=operation.warehouse_id,
                product_id=operation.product_id,
                location_id=operation.location_id,
                user_id=user.id,
                quantity_delta=delta,
                transaction_type=operation.transaction_type,
                reason=operation.reason,
                idempotency_key=operation.operation_id,
                expected_version=operation.expected_version,
            )
            log.status = "applied"
            log.processed_at = datetime.now(UTC)
            db.commit()
            results.append(SyncOperationResult(operation_id=operation.operation_id, status="applied", transaction_id=transaction.id))
        except InventoryConflictError as exc:
            db.rollback()
            log = SyncLog(user_id=user.id, operation_id=operation.operation_id, device_id=operation.device_id, client_created_at=operation.client_created_at, module="warehouse", operation_type=f"stock.{operation.transaction_type}", payload_hash=payload_hash, status="conflict", error_code="inventory_version_conflict")
            db.add(log); db.commit()
            results.append(SyncOperationResult(operation_id=operation.operation_id, status="conflict", detail=str(exc)))
        except InsufficientInventoryError as exc:
            db.rollback()
            log = SyncLog(user_id=user.id, operation_id=operation.operation_id, device_id=operation.device_id, client_created_at=operation.client_created_at, module="warehouse", operation_type=f"stock.{operation.transaction_type}", payload_hash=payload_hash, status="rejected", error_code="insufficient_inventory")
            db.add(log); db.commit()
            results.append(SyncOperationResult(operation_id=operation.operation_id, status="rejected", detail=str(exc)))
        except Exception as exc:
            db.rollback()
            log = SyncLog(user_id=user.id, operation_id=operation.operation_id, device_id=operation.device_id, client_created_at=operation.client_created_at, module="warehouse", operation_type=f"stock.{operation.transaction_type}", payload_hash=payload_hash, status="rejected", error_code="sync_rejected")
            db.add(log); db.commit()
            results.append(SyncOperationResult(operation_id=operation.operation_id, status="rejected", detail=str(exc)))
    return SyncBatchResponse(results=results)
