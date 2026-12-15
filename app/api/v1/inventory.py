"""
app/api/v1/inventory.py

REST API endpoints for the Business Control & Inventory Intelligence Platform.
Enforces tenant isolation via ApiPrincipal and session RLS context.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.deps import ApiPrincipal, api_auth, api_owner
from app.inventory.analytics import (
    detect_dead_stock,
    get_category_profitability,
    get_inventory_dashboard_kpis,
    get_margin_alerts,
    get_product_profitability,
    get_sales_velocity,
    get_sku_analytics_overview,
)
from app.inventory.costing import calculate_gross_margin_percentage
from app.inventory.exceptions import (
    DuplicateSKUError,
    InsufficientStockError,
    InventoryError,
    ProductNotFoundError,
    StockAdjustmentForbiddenError,
    WarehouseNotFoundError,
)
from app.inventory.replenishment import (
    audit_physical_count,
    generate_reorder_recommendations,
    get_expiring_batches,
)
from app.inventory.service import (
    add_uom_conversion,
    adjust_stock,
    assert_stock_modify_role,
    create_product,
    create_product_category,
    create_warehouse,
    dispatch_stock,
    get_or_create_stock_level,
    get_primary_warehouse,
    get_product,
    get_total_stock_on_hand,
    list_product_categories,
    list_products,
    list_warehouses,
    receive_stock,
    record_damaged_stock,
    record_expired_stock,
    transfer_stock,
)
from app.kernel.db import get_session
from app.kernel.events import append_event
from app.kernel.models import Product, Retailer, StockLevel, StockMovement
from app.kernel.tenant import set_tenant
from app.settings import settings


def require_inventory_enabled():
    if not settings.inventory_enabled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Inventory management is not enabled.",
        )


def require_stock_modify_role(principal: ApiPrincipal = Depends(api_auth)) -> ApiPrincipal:
    try:
        assert_stock_modify_role(principal.user.role)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    return principal


router = APIRouter(
    prefix="/inventory",
    tags=["inventory"],
    dependencies=[Depends(require_inventory_enabled)],
)


# ---------------------------------------------------------------------------
# Pydantic Request Schemas
# ---------------------------------------------------------------------------
class WarehouseCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    location: str | None = None
    is_primary: bool = False


class CategoryCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    code: str | None = Field(None, max_length=32)


class SupplierCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    phone: str | None = None
    tin_number: str | None = None
    lead_time_days: int = 7
    payment_terms_days: int = 0


class ProductCreateIn(BaseModel):
    sku: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    selling_price_santim: int = Field(..., ge=0)
    cost_price_santim: int = Field(0, ge=0)
    base_uom: str = Field("piece", max_length=32)
    category_id: uuid.UUID | None = None
    default_supplier_id: uuid.UUID | None = None
    barcode: str | None = None
    description: str | None = None
    min_stock_level: int = Field(0, ge=0)
    max_stock_level: int = Field(0, ge=0)
    is_batch_tracked: bool = False
    initial_stock: int = Field(0, ge=0)


class StockReceiveIn(BaseModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    quantity: int = Field(..., gt=0)
    unit_cost_santim: int = Field(..., ge=0)
    batch_number: str | None = None
    expiry_date: date | None = None
    supplier_id: uuid.UUID | None = None
    reference_id: str | None = None
    reason: str | None = None


class StockDispatchIn(BaseModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    quantity: int = Field(..., gt=0)
    invoice_id: uuid.UUID | None = None
    batch_id: uuid.UUID | None = None
    reason: str | None = None


class StockTransferIn(BaseModel):
    product_id: uuid.UUID
    source_warehouse_id: uuid.UUID
    dest_warehouse_id: uuid.UUID
    quantity: int = Field(..., gt=0)
    reason: str | None = None


class StockAdjustIn(BaseModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    physical_quantity: int = Field(..., ge=0)
    reason: str = Field(..., min_length=1)


class StockDamageIn(BaseModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    quantity: int = Field(..., gt=0)
    batch_id: uuid.UUID | None = None
    reason: str = Field(..., min_length=1)


class StockExpiryIn(BaseModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    quantity: int = Field(..., gt=0)
    batch_id: uuid.UUID | None = None
    reason: str | None = None


class PhysicalCountItemIn(BaseModel):
    product_id: uuid.UUID
    physical_quantity: int = Field(..., ge=0)


class AuditCountIn(BaseModel):
    warehouse_id: uuid.UUID
    count_records: list[PhysicalCountItemIn]
    auto_adjust: bool = False
    audit_notes: str = "Physical stock count reconciliation"


# ---------------------------------------------------------------------------
# Business Control Dashboard & Analytics Endpoints
# ---------------------------------------------------------------------------
@router.get("/dashboard")
def get_dashboard_summary(
    start_date: date | None = None,
    end_date: date | None = None,
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    kpis = get_inventory_dashboard_kpis(session, principal.tenant.id, start_date, end_date)
    return {"kpis": kpis}


@router.get("/profitability")
def get_profitability_report(
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(50, ge=1, le=200),
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    products = get_product_profitability(session, principal.tenant.id, start_date, end_date, limit)
    categories = get_category_profitability(session, principal.tenant.id, start_date, end_date)
    window_days = max(1, (end_date - start_date).days) if (start_date and end_date and end_date >= start_date) else 30
    sku_overview = get_sku_analytics_overview(session, principal.tenant.id, days=window_days)
    return {
        "products": products,
        "categories": categories,
        "sku_overview": sku_overview[:limit],
    }


@router.get("/sku-analytics")
def get_sku_analytics_endpoint(
    days: int = Query(30, ge=1, le=365),
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    skus = get_sku_analytics_overview(session, principal.tenant.id, days=days)
    dead_skus = [s for s in skus if s["is_dead_stock"]]
    return {
        "period_days": days,
        "skus": skus,
        "summary": {
            "total_skus": len(skus),
            "dead_stock_count": len(dead_skus),
            "total_trapped_capital_santim": sum(s["trapped_capital_santim"] for s in dead_skus),
            "total_gross_profit_santim": sum(s["gross_profit_santim"] for s in skus),
            "total_revenue_santim": sum(s["revenue_santim"] for s in skus),
        },
    }


@router.get("/velocity")
def get_velocity_report(
    days: int = Query(30, ge=7, le=180),
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    velocity = get_sales_velocity(session, principal.tenant.id, days=days)
    return {"sales_velocity": velocity}


@router.get("/dead-stock")
def get_dead_stock_report(
    days_inactive: int = Query(30, ge=14, le=365),
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    dead = detect_dead_stock(session, principal.tenant.id, days_inactive=days_inactive)
    total_trapped = sum(d["trapped_capital_santim"] for d in dead)
    return {
        "dead_stock": dead,
        "total_trapped_capital_santim": total_trapped,
    }


@router.get("/margin-alerts")
def get_alerts(
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    alerts = get_margin_alerts(session, principal.tenant.id)
    return {"alerts": alerts}


@router.get("/replenishment")
def get_replenishment_suggestions(
    warehouse_id: uuid.UUID | None = None,
    velocity_days: int = Query(30, ge=7, le=90),
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    recs = generate_reorder_recommendations(session, principal.tenant.id, warehouse_id, velocity_days)
    total_est_cost = sum(r["estimated_cost_santim"] for r in recs)
    return {
        "recommendations": recs,
        "total_estimated_reorder_cost_santim": total_est_cost,
    }


@router.get("/expiring-batches")
def get_expiring_stock(
    days_threshold: int = Query(90, ge=7, le=365),
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    batches = get_expiring_batches(session, principal.tenant.id, days_threshold)
    total_at_risk = sum(b["at_risk_value_santim"] for b in batches)
    return {
        "expiring_batches": batches,
        "total_at_risk_value_santim": total_at_risk,
    }


# ---------------------------------------------------------------------------
# Warehouse, Supplier & Category CRUD
# ---------------------------------------------------------------------------
@router.get("/warehouses")
def get_warehouses(
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    warehouses = list_warehouses(session, principal.tenant.id)
    return {
        "warehouses": [
            {
                "id": str(w.id),
                "code": w.code,
                "name": w.name,
                "location": w.location,
                "is_primary": w.is_primary,
            }
            for w in warehouses
        ]
    }


@router.post("/warehouses", status_code=status.HTTP_201_CREATED)
def add_warehouse(
    data: WarehouseCreateIn,
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    try:
        wh = create_warehouse(
            session,
            tenant_id=principal.tenant.id,
            code=data.code,
            name=data.name,
            location=data.location,
            is_primary=data.is_primary,
        )
        res = {
            "id": str(wh.id),
            "code": wh.code,
            "name": wh.name,
            "is_primary": wh.is_primary,
        }
        session.commit()
        return res
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/categories")
def get_categories(
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    cats = list_product_categories(session, principal.tenant.id)
    return {
        "categories": [{"id": str(c.id), "name": c.name, "code": c.code} for c in cats]
    }


@router.post("/categories", status_code=status.HTTP_201_CREATED)
def add_category(
    data: CategoryCreateIn,
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    try:
        cat = create_product_category(
            session,
            tenant_id=principal.tenant.id,
            name=data.name,
            code=data.code,
        )
        res = {"id": str(cat.id), "name": cat.name, "code": cat.code}
        session.commit()
        return res
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


# ---------------------------------------------------------------------------
# Product Catalog
# ---------------------------------------------------------------------------
@router.get("/products")
def get_products(
    category_id: uuid.UUID | None = None,
    search: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    prods = list_products(
        session,
        tenant_id=principal.tenant.id,
        category_id=category_id,
        search=search,
        limit=limit,
        offset=offset,
    )

    sku_metrics = {
        row["product_id"]: row
        for row in get_sku_analytics_overview(session, principal.tenant.id, days=30)
    }

    results = []
    for p in prods:
        on_hand = get_total_stock_on_hand(session, principal.tenant.id, p.id)
        margin = calculate_gross_margin_percentage(
            p.selling_price_santim, p.selling_price_santim - p.cost_price_santim
        )
        metrics = sku_metrics.get(str(p.id), {})
        results.append({
            "id": str(p.id),
            "sku": p.sku,
            "barcode": p.barcode,
            "name": p.name,
            "base_uom": p.base_uom,
            "selling_price_santim": p.selling_price_santim,
            "cost_price_santim": p.cost_price_santim,
            "gross_margin_percentage": margin,
            "total_on_hand": on_hand,
            "min_stock_level": p.min_stock_level,
            "max_stock_level": p.max_stock_level,
            "is_batch_tracked": p.is_batch_tracked,
            "category_id": str(p.category_id) if p.category_id else None,
            "supplier_id": str(p.default_supplier_id) if p.default_supplier_id else None,
            "units_sold_30d": metrics.get("units_sold", 0),
            "revenue_santim_30d": metrics.get("revenue_santim", 0),
            "gross_profit_santim_30d": metrics.get("gross_profit_santim", 0),
            "realized_margin_percentage_30d": metrics.get("gross_margin_percentage", margin),
            "daily_velocity": metrics.get("daily_velocity", 0.0),
            "is_dead_stock": metrics.get("is_dead_stock", False),
            "velocity_status": metrics.get("velocity_status", "HEALTHY"),
        })
    return {"products": results}


@router.post("/products", status_code=status.HTTP_201_CREATED)
def add_product(
    data: ProductCreateIn,
    principal: ApiPrincipal = Depends(require_stock_modify_role),
    session: Session = Depends(get_session),
):
    try:
        prod = create_product(
            session,
            tenant_id=principal.tenant.id,
            sku=data.sku,
            name=data.name,
            selling_price_santim=data.selling_price_santim,
            cost_price_santim=data.cost_price_santim,
            base_uom=data.base_uom,
            category_id=data.category_id,
            default_supplier_id=data.default_supplier_id,
            barcode=data.barcode,
            description=data.description,
            min_stock_level=data.min_stock_level,
            max_stock_level=data.max_stock_level,
            is_batch_tracked=data.is_batch_tracked,
        )
        total_on_hand = 0
        if data.initial_stock > 0:
            wh = get_primary_warehouse(session, principal.tenant.id)
            if not wh:
                wh = create_warehouse(
                    session,
                    tenant_id=principal.tenant.id,
                    code="WH-MAIN",
                    name="Main Shop",
                    is_primary=True,
                )
            receive_stock(
                session,
                tenant_id=principal.tenant.id,
                product_id=prod.id,
                warehouse_id=wh.id,
                quantity=data.initial_stock,
                unit_cost_santim=data.cost_price_santim,
                actor_id=principal.user.id,
                reason="Initial product stock",
            )
            total_on_hand = data.initial_stock
        res = {
            "id": str(prod.id),
            "sku": prod.sku,
            "barcode": prod.barcode,
            "name": prod.name,
            "selling_price_santim": prod.selling_price_santim,
            "cost_price_santim": prod.cost_price_santim,
            "total_on_hand": total_on_hand,
        }
        session.commit()
        return res
    except DuplicateSKUError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc))
    except PermissionError as exc:
        session.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


# ---------------------------------------------------------------------------
# Stock Movement Endpoints (Double-Entry Ledger)
# ---------------------------------------------------------------------------
@router.post("/movements/receive", status_code=status.HTTP_201_CREATED)
def receive_goods(
    data: StockReceiveIn,
    principal: ApiPrincipal = Depends(require_stock_modify_role),
    session: Session = Depends(get_session),
):
    try:
        mov = receive_stock(
            session,
            tenant_id=principal.tenant.id,
            product_id=data.product_id,
            warehouse_id=data.warehouse_id,
            quantity=data.quantity,
            unit_cost_santim=data.unit_cost_santim,
            batch_number=data.batch_number,
            expiry_date=data.expiry_date,
            supplier_id=data.supplier_id,
            reference_id=data.reference_id,
            actor_id=principal.user.id,
            reason=data.reason,
        )
        res = {
            "movement_id": str(mov.id),
            "movement_type": mov.movement_type,
            "quantity": mov.quantity,
            "unit_cost_santim": mov.unit_cost_santim,
            "total_cost_santim": mov.total_cost_santim,
        }
        session.commit()
        return res
    except PermissionError as exc:
        session.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except InventoryError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/movements/dispatch", status_code=status.HTTP_201_CREATED)
def dispatch_goods(
    data: StockDispatchIn,
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    try:
        mov = dispatch_stock(
            session,
            tenant_id=principal.tenant.id,
            product_id=data.product_id,
            warehouse_id=data.warehouse_id,
            quantity=data.quantity,
            invoice_id=data.invoice_id,
            batch_id=data.batch_id,
            actor_id=principal.user.id,
            reason=data.reason,
        )
        res = {
            "movement_id": str(mov.id),
            "movement_type": mov.movement_type,
            "quantity": mov.quantity,
            "unit_cost_santim": mov.unit_cost_santim,
            "total_cost_santim": mov.total_cost_santim,
        }
        session.commit()
        return res
    except InsufficientStockError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc))
    except InventoryError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/movements/transfer", status_code=status.HTTP_201_CREATED)
def transfer_goods(
    data: StockTransferIn,
    principal: ApiPrincipal = Depends(require_stock_modify_role),
    session: Session = Depends(get_session),
):
    try:
        out_mov, in_mov = transfer_stock(
            session,
            tenant_id=principal.tenant.id,
            product_id=data.product_id,
            source_warehouse_id=data.source_warehouse_id,
            dest_warehouse_id=data.dest_warehouse_id,
            quantity=data.quantity,
            actor_id=principal.user.id,
            reason=data.reason,
        )
        res = {
            "outbound_movement_id": str(out_mov.id),
            "inbound_movement_id": str(in_mov.id),
            "quantity": data.quantity,
        }
        session.commit()
        return res
    except InsufficientStockError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/movements/adjust")
def adjust_inventory_count(
    data: StockAdjustIn,
    principal: ApiPrincipal = Depends(require_stock_modify_role),
    session: Session = Depends(get_session),
):
    try:
        mov = adjust_stock(
            session,
            tenant_id=principal.tenant.id,
            product_id=data.product_id,
            warehouse_id=data.warehouse_id,
            physical_quantity=data.physical_quantity,
            actor_id=principal.user.id,
            reason=data.reason,
        )
        res = {
            "status": "adjusted",
            "movement_id": str(mov.id) if mov else None,
            "adjusted_quantity": data.physical_quantity,
        }
        session.commit()
        return res
    except StockAdjustmentForbiddenError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/movements/damage")
def write_off_damage(
    data: StockDamageIn,
    principal: ApiPrincipal = Depends(require_stock_modify_role),
    session: Session = Depends(get_session),
):
    try:
        mov = record_damaged_stock(
            session,
            tenant_id=principal.tenant.id,
            product_id=data.product_id,
            warehouse_id=data.warehouse_id,
            quantity=data.quantity,
            batch_id=data.batch_id,
            actor_id=principal.user.id,
            reason=data.reason,
        )
        res = {
            "movement_id": str(mov.id),
            "quantity": mov.quantity,
            "loss_value_santim": mov.total_cost_santim,
        }
        session.commit()
        return res
    except InsufficientStockError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/movements/expiry")
def write_off_expiry(
    data: StockExpiryIn,
    principal: ApiPrincipal = Depends(require_stock_modify_role),
    session: Session = Depends(get_session),
):
    try:
        mov = record_expired_stock(
            session,
            tenant_id=principal.tenant.id,
            product_id=data.product_id,
            warehouse_id=data.warehouse_id,
            quantity=data.quantity,
            batch_id=data.batch_id,
            actor_id=principal.user.id,
            reason=data.reason,
        )
        res = {
            "movement_id": str(mov.id),
            "quantity": mov.quantity,
            "loss_value_santim": mov.total_cost_santim,
        }
        session.commit()
        return res
    except InsufficientStockError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/audit-count")
def run_physical_count_audit(
    data: AuditCountIn,
    principal: ApiPrincipal = Depends(require_stock_modify_role),
    session: Session = Depends(get_session),
):
    try:
        records = [{"product_id": r.product_id, "physical_quantity": r.physical_quantity} for r in data.count_records]
        result = audit_physical_count(
            session,
            tenant_id=principal.tenant.id,
            warehouse_id=data.warehouse_id,
            count_records=records,
            actor_id=principal.user.id,
            auto_adjust=data.auto_adjust,
            audit_notes=data.audit_notes,
        )
        session.commit()
        return result
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


# ---------------------------------------------------------------------------
# CSV Batch Product Importer
# ---------------------------------------------------------------------------
@router.post("/import/products")
async def import_products_csv(
    file: UploadFile = File(...),
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
):
    """
    Imports catalog products in bulk from CSV format.
    Expects headers: sku, name, selling_price_etb (or selling_price_santim),
    cost_price_etb (optional), base_uom (optional), barcode (optional), min_stock (optional).
    Validates every row and reports individual row errors.
    """
    content = await file.read()
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            decoded = content.decode("latin-1")
        except Exception:
            raise HTTPException(status_code=400, detail="Unable to decode CSV file. Please upload UTF-8 encoded text.")

    f = io.StringIO(decoded)
    # Detect delimiter
    sample = decoded[:2048]
    delimiter = ","
    if "\t" in sample and sample.count("\t") > sample.count(","):
        delimiter = "\t"
    elif ";" in sample and sample.count(";") > sample.count(","):
        delimiter = ";"

    reader = csv.DictReader(f, delimiter=delimiter)
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV file has no headers.")

    # Normalize fieldnames
    headers = {h.strip().lower().replace(" ", "_"): h for h in reader.fieldnames if h}

    sku_col = headers.get("sku") or headers.get("item_code") or headers.get("product_code")
    name_col = headers.get("name") or headers.get("product_name") or headers.get("description")
    price_col = (
        headers.get("selling_price_santim")
        or headers.get("selling_price_etb")
        or headers.get("selling_price")
        or headers.get("price")
    )
    cost_col = (
        headers.get("cost_price_santim")
        or headers.get("cost_price_etb")
        or headers.get("cost_price")
        or headers.get("cost")
    )
    uom_col = headers.get("base_uom") or headers.get("uom") or headers.get("unit")
    barcode_col = headers.get("barcode")
    min_stock_col = headers.get("min_stock_level") or headers.get("min_stock")

    if not sku_col or not name_col or not price_col:
        raise HTTPException(
            status_code=400,
            detail="CSV missing required columns: 'sku', 'name', and 'selling_price' (or 'selling_price_etb').",
        )

    imported_count = 0
    errors: list[dict] = []

    for row_num, row in enumerate(reader, start=2):
        sku = (row.get(sku_col) or "").strip().upper()
        name = (row.get(name_col) or "").strip()
        raw_price = (row.get(price_col) or "").strip()

        if not sku or not name or not raw_price:
            errors.append({"row": row_num, "sku": sku, "error": "Missing required SKU, Name, or Selling Price."})
            continue

        try:
            # Parse price: if column has 'santim', parse as int; if 'etb' or plain price, multiply by 100
            if "santim" in price_col:
                price_santim = int(raw_price)
            else:
                price_santim = int(round(float(raw_price) * 100))
        except ValueError:
            errors.append({"row": row_num, "sku": sku, "error": f"Invalid selling price format: '{raw_price}'."})
            continue

        cost_santim = 0
        if cost_col and row.get(cost_col):
            raw_cost = (row.get(cost_col) or "").strip()
            if raw_cost:
                try:
                    if "santim" in cost_col:
                        cost_santim = int(raw_cost)
                    else:
                        cost_santim = int(round(float(raw_cost) * 100))
                except ValueError:
                    cost_santim = 0

        uom = (row.get(uom_col) or "piece").strip().lower() if uom_col else "piece"
        barcode = (row.get(barcode_col) or "").strip() if barcode_col else None
        min_stock = 0
        if min_stock_col and row.get(min_stock_col):
            try:
                min_stock = int(float(row.get(min_stock_col).strip()))
            except ValueError:
                min_stock = 0

        try:
            create_product(
                session,
                tenant_id=principal.tenant.id,
                sku=sku,
                name=name,
                selling_price_santim=price_santim,
                cost_price_santim=cost_santim,
                base_uom=uom,
                barcode=barcode,
                min_stock_level=min_stock,
            )
            imported_count += 1
        except DuplicateSKUError:
            errors.append({"row": row_num, "sku": sku, "error": f"Product SKU '{sku}' already exists."})
        except Exception as exc:
            errors.append({"row": row_num, "sku": sku, "error": str(exc)})

    session.commit()
    return {
        "status": "completed",
        "imported_count": imported_count,
        "failed_count": len(errors),
        "errors": errors[:50],  # Return up to first 50 errors
    }


# ---------------------------------------------------------------------------
# 1-Tap Sample Ethiopian Shop Starter Pack (Owner RBAC, Idempotent)
# ---------------------------------------------------------------------------
_STARTER_PRODUCTS: tuple[dict[str, Any], ...] = (
    {
        "sku": "OIL-5L",
        "name": "Sunflower Cooking Oil 5L",
        "barcode": "6001234567890",
        "base_uom": "jerrycan",
        "cost_price_santim": 95000,
        "selling_price_santim": 120000,
        "initial_stock": 24,
        "min_stock_level": 6,
    },
    {
        "sku": "SUGAR-50KG",
        "name": "Wonji White Sugar 50kg",
        "barcode": "6009876543210",
        "base_uom": "sack",
        "cost_price_santim": 580000,
        "selling_price_santim": 650000,
        "initial_stock": 10,
        "min_stock_level": 3,
    },
    {
        "sku": "RICE-25KG",
        "name": "Basmati Rice 25kg Bag",
        "barcode": "6005554443330",
        "base_uom": "bag",
        "cost_price_santim": 290000,
        "selling_price_santim": 380000,
        "initial_stock": 15,
        "min_stock_level": 5,
    },
    {
        "sku": "SOAP-BOX",
        "name": "Laundry Soap Box (24pcs)",
        "barcode": "6001112223330",
        "base_uom": "box",
        "cost_price_santim": 125000,
        "selling_price_santim": 180000,
        "initial_stock": 30,
        "min_stock_level": 8,
    },
    {
        "sku": "MILK-1L",
        "name": "Shola UHT Milk 1L Pack",
        "barcode": "6004443332220",
        "base_uom": "pack",
        "cost_price_santim": 9500,
        "selling_price_santim": 13000,
        "initial_stock": 48,
        "min_stock_level": 12,
    },
)

_STARTER_CUSTOMERS: tuple[dict[str, Any], ...] = (
    {
        "name": "Kebede Mini Market",
        "phone": "+251911234567",
        "credit_limit_santim": 15000000,
    },
    {
        "name": "Selam Grocery",
        "phone": "+251922555010",
        "credit_limit_santim": 8000000,
    },
)


@router.post("/seed-starter-pack")
def seed_starter_pack(
    principal: ApiPrincipal = Depends(api_owner),
    session: Session = Depends(get_session),
):
    """
    Populate 5 realistic Ethiopian retail SKUs (with barcodes, santim cost/selling prices,
    and initial stock) plus 2 sample credit customers when a new shop has 0 products.
    Owner-only and idempotent across repeated invocations.
    """
    tenant_id = principal.tenant.id
    user_id = principal.user.id
    set_tenant(session, tenant_id)

    existing_product_count = session.execute(
        select(func.count(Product.id)).where(Product.tenant_id == tenant_id)
    ).scalar_one()

    if existing_product_count > 0:
        return {
            "ok": True,
            "already_populated": True,
            "products_created": 0,
            "customers_created": 0,
            "message": "Shop catalog already contains products; starter pack skipped.",
        }

    wh = get_primary_warehouse(session, tenant_id)
    if wh is None:
        wh = create_warehouse(
            session,
            tenant_id=tenant_id,
            code="WH-MAIN",
            name="Main Shop",
            is_primary=True,
        )

    created_products: list[dict[str, Any]] = []
    for item in _STARTER_PRODUCTS:
        prod = create_product(
            session,
            tenant_id=tenant_id,
            sku=item["sku"],
            name=item["name"],
            selling_price_santim=item["selling_price_santim"],
            cost_price_santim=item["cost_price_santim"],
            base_uom=item["base_uom"],
            barcode=item["barcode"],
            min_stock_level=item["min_stock_level"],
        )
        receive_stock(
            session,
            tenant_id=tenant_id,
            product_id=prod.id,
            warehouse_id=wh.id,
            quantity=item["initial_stock"],
            unit_cost_santim=item["cost_price_santim"],
            actor_id=user_id,
            reason="Sample Shop Starter Pack initial stock",
        )
        created_products.append({
            "id": str(prod.id),
            "sku": prod.sku,
            "barcode": prod.barcode,
            "name": prod.name,
            "selling_price_santim": prod.selling_price_santim,
            "cost_price_santim": prod.cost_price_santim,
            "total_on_hand": item["initial_stock"],
        })

    existing_names = {
        str(n).strip().lower()
        for n in session.execute(
            select(Retailer.name).where(Retailer.tenant_id == tenant_id)
        ).scalars().all()
    }
    now_utc = datetime.now(timezone.utc)
    created_customers: list[dict[str, Any]] = []
    for cust in _STARTER_CUSTOMERS:
        if cust["name"].strip().lower() in existing_names:
            continue
        retailer = Retailer(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            name=cust["name"],
            phone=cust["phone"],
            credit_limit_santim=cust["credit_limit_santim"],
            created_at=now_utc,
        )
        session.add(retailer)
        session.flush()
        append_event(
            session,
            tenant_id=tenant_id,
            event_type="retailer.created",
            aggregate_type="retailer",
            aggregate_id=retailer.id,
            actor_id=user_id,
            payload={
                "retailer_id": str(retailer.id),
                "name": retailer.name,
                "phone": retailer.phone,
                "credit_limit_santim": retailer.credit_limit_santim,
            },
        )
        created_customers.append({
            "id": str(retailer.id),
            "name": retailer.name,
            "phone": retailer.phone,
        })

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="inventory.starter_pack_seeded",
        aggregate_type="tenant",
        aggregate_id=tenant_id,
        actor_id=user_id,
        payload={
            "products_created": len(created_products),
            "customers_created": len(created_customers),
        },
    )
    session.commit()
    return {
        "ok": True,
        "already_populated": False,
        "products_created": len(created_products),
        "customers_created": len(created_customers),
        "products": created_products,
        "customers": created_customers,
    }
