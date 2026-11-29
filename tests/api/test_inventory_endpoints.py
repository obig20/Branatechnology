"""
tests/api/test_inventory_endpoints.py

Integration tests for the /api/v1/inventory REST endpoints.
Verifies authenticated endpoints, RLS tenancy, stock movements,
BI dashboards, and CSV batch import.
"""

from __future__ import annotations

import io
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.kernel.models import User
from app.kernel.tenant import set_tenant
from app.settings import settings
from tests.conftest import authenticate_client


@pytest.fixture(autouse=True)
def enable_inventory_flag(monkeypatch):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)


@pytest.fixture
def auth_client(client: TestClient, db_session: Session, owner_user_a: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_a)
    return client


def test_warehouse_api_lifecycle(auth_client: TestClient, tenant_a):
    # 1. Create Warehouse
    res = auth_client.post(
        "/api/v1/inventory/warehouses",
        json={"code": "WH-API-1", "name": "API Test Warehouse", "location": "Addis Ababa", "is_primary": True},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["code"] == "WH-API-1"
    assert data["is_primary"] is True
    wh_id = data["id"]

    # 2. List Warehouses
    res = auth_client.get("/api/v1/inventory/warehouses")
    assert res.status_code == 200
    warehouses = res.json()["warehouses"]
    assert any(w["id"] == wh_id for w in warehouses)


def test_product_and_movement_api(auth_client: TestClient, tenant_a):
    # 1. Create Warehouse
    res = auth_client.post(
        "/api/v1/inventory/warehouses",
        json={"code": "WH-MOV", "name": "Movement Warehouse"},
    )
    assert res.status_code == 201
    wh_id = res.json()["id"]

    # 2. Create Product
    res = auth_client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "API-PROD-01",
            "name": "API Test Coffee 500g",
            "selling_price_santim": 35000,  # 350.00 ETB
            "cost_price_santim": 25000,     # 250.00 ETB
            "base_uom": "bag",
            "min_stock_level": 10,
        },
    )
    assert res.status_code == 201
    prod_id = res.json()["id"]

    # 3. Receive Stock
    res = auth_client.post(
        "/api/v1/inventory/movements/receive",
        json={
            "product_id": prod_id,
            "warehouse_id": wh_id,
            "quantity": 50,
            "unit_cost_santim": 25000,
            "reason": "Initial factory batch",
        },
    )
    assert res.status_code == 201
    assert res.json()["quantity"] == 50

    # 4. Dispatch Stock
    res = auth_client.post(
        "/api/v1/inventory/movements/dispatch",
        json={
            "product_id": prod_id,
            "warehouse_id": wh_id,
            "quantity": 10,
            "reason": "Retail walk-in sale",
        },
    )
    assert res.status_code == 201
    assert res.json()["quantity"] == 10

    # 5. Over-dispatch fails with 409 Conflict
    res = auth_client.post(
        "/api/v1/inventory/movements/dispatch",
        json={
            "product_id": prod_id,
            "warehouse_id": wh_id,
            "quantity": 100,
            "reason": "Impossible dispatch",
        },
    )
    assert res.status_code == 409


def test_dashboard_and_bi_endpoints(auth_client: TestClient, tenant_a):
    # Dashboard KPIs
    res = auth_client.get("/api/v1/inventory/dashboard")
    assert res.status_code == 200
    assert "kpis" in res.json()
    assert "total_stock_value_cost_santim" in res.json()["kpis"]

    # Profitability
    res = auth_client.get("/api/v1/inventory/profitability")
    assert res.status_code == 200
    assert "products" in res.json()
    assert "categories" in res.json()

    # Sales Velocity
    res = auth_client.get("/api/v1/inventory/velocity")
    assert res.status_code == 200
    assert "sales_velocity" in res.json()

    # Dead Stock
    res = auth_client.get("/api/v1/inventory/dead-stock")
    assert res.status_code == 200
    assert "dead_stock" in res.json()

    # Replenishment
    res = auth_client.get("/api/v1/inventory/replenishment")
    assert res.status_code == 200
    assert "recommendations" in res.json()

    # Margin Alerts
    res = auth_client.get("/api/v1/inventory/margin-alerts")
    assert res.status_code == 200
    assert "alerts" in res.json()


def test_csv_product_import_api(auth_client: TestClient, tenant_a):
    csv_data = (
        "sku,name,selling_price_etb,cost_price_etb,base_uom,min_stock_level\n"
        "IMP-001,Ethiopian Highland Tea,85.50,60.00,box,15\n"
        "IMP-002,Wondo Genet Honey 500g,220.00,165.00,jar,5\n"
    )
    csv_file = io.BytesIO(csv_data.encode("utf-8"))

    res = auth_client.post(
        "/api/v1/inventory/import/products",
        files={"file": ("products.csv", csv_file, "text/csv")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "completed"
    assert data["imported_count"] == 2
    assert data["failed_count"] == 0

    # Query product list to confirm imported products exist
    res = auth_client.get("/api/v1/inventory/products?search=Honey")
    assert res.status_code == 200
    prods = res.json()["products"]
    assert len(prods) == 1
    assert prods[0]["sku"] == "IMP-002"
    assert prods[0]["selling_price_santim"] == 22000  # 220.00 ETB in santim!
    assert prods[0]["cost_price_santim"] == 16500     # 165.00 ETB in santim!


def test_inventory_feature_flag_disabled_returns_404(auth_client: TestClient, monkeypatch):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", False)
    res = auth_client.get("/api/v1/inventory/dashboard")
    assert res.status_code == 404
    assert "Inventory management is not enabled" in res.json()["detail"]

    res_post = auth_client.post("/api/v1/inventory/warehouses", json={"code": "WH-X", "name": "Warehouse X"})
    assert res_post.status_code == 404
    assert "Inventory management is not enabled" in res_post.json()["detail"]


def test_inventory_feature_flag_enabled_allows_access(auth_client: TestClient, monkeypatch):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)
    res = auth_client.get("/api/v1/inventory/warehouses")
    assert res.status_code == 200


def test_csv_product_import_validation_and_error_handling(auth_client: TestClient, tenant_a, monkeypatch):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)
    csv_data = (
        "sku,name,selling_price_etb,cost_price_etb,base_uom,min_stock_level\n"
        ",Missing SKU Product,100.00,70.00,pcs,5\n"
        "VAL-001,Valid Test Product,150.00,100.00,pcs,10\n"
        "VAL-002,Invalid Price Product,not_a_number,50.00,pcs,5\n"
    )
    csv_file = io.BytesIO(csv_data.encode("utf-8"))

    res = auth_client.post(
        "/api/v1/inventory/import/products",
        files={"file": ("products_with_errors.csv", csv_file, "text/csv")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["imported_count"] == 1
    assert data["failed_count"] == 2
    assert len(data["errors"]) == 2


def test_seed_starter_pack_owner_rbac_and_idempotent(
    client: TestClient, db_session: Session, tenant_a, owner_user_a: User, cashier_user_a: User
):
    from sqlalchemy import select
    from app.kernel.models import Retailer

    # Cashier is forbidden (Owner RBAC required)
    authenticate_client(client, db_session, cashier_user_a)
    r_cashier = client.post("/api/v1/inventory/seed-starter-pack")
    assert r_cashier.status_code == 403

    # Owner populates 5 SKUs + 2 customers on empty shop
    authenticate_client(client, db_session, owner_user_a)
    r_seed = client.post("/api/v1/inventory/seed-starter-pack")
    assert r_seed.status_code == 200
    body = r_seed.json()
    assert body["ok"] is True
    assert body["already_populated"] is False
    assert body["products_created"] == 5
    assert body["customers_created"] == 2
    assert len(body["products"]) == 5
    for p in body["products"]:
        assert p["barcode"]
        assert p["selling_price_santim"] > p["cost_price_santim"] > 0
        assert p["total_on_hand"] > 0

    set_tenant(db_session, tenant_a.id)
    customers = db_session.execute(select(Retailer).where(Retailer.tenant_id == tenant_a.id)).scalars().all()
    assert len(customers) == 2

    # Second call is idempotent (products > 0 -> skipped)
    r_repeat = client.post("/api/v1/inventory/seed-starter-pack")
    assert r_repeat.status_code == 200
    repeat_body = r_repeat.json()
    assert repeat_body["ok"] is True
    assert repeat_body["already_populated"] is True
    assert repeat_body["products_created"] == 0
    assert repeat_body["customers_created"] == 0
