import urllib.request
import urllib.error
import json
import time

base_url = "http://localhost:8000/api/v1"

try:
    # 1. Login
    login_data = json.dumps({"identifier": "owner@demo.et", "password": "DemoPass1234"}).encode("utf-8")
    req = urllib.request.Request(f"{base_url}/auth/login", data=login_data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        token = res["token"]
        user = res["user"]
        print(f"1. Login OK: {user['displayName']} ({user['role']}) - Tenant: {user['tenantName']}")

    # 2. Get Inventory Dashboard
    req = urllib.request.Request(f"{base_url}/inventory/dashboard", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req) as resp:
        kpis = json.loads(resp.read().decode("utf-8"))["kpis"]
        print(f"2. Initial Inventory KPIs: Active SKUs: {kpis['active_skus_count']}, Units On Hand: {kpis['total_units_on_hand']}")

    # 3. Create Warehouse if not exists
    req = urllib.request.Request(f"{base_url}/inventory/warehouses", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req) as resp:
        warehouses = json.loads(resp.read().decode("utf-8"))["warehouses"]
        if not warehouses:
            wh_data = json.dumps({"code": "DEPOT-01", "name": "Merkato Central Depot", "is_primary": True}).encode("utf-8")
            req_post = urllib.request.Request(f"{base_url}/inventory/warehouses", data=wh_data, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
            with urllib.request.urlopen(req_post) as resp_post:
                wh = json.loads(resp_post.read().decode("utf-8"))
                wh_id = wh["id"]
                print(f"3. Created Primary Warehouse: {wh['name']} ({wh['code']})")
        else:
            wh_id = warehouses[0]["id"]
            print(f"3. Found Warehouse: {warehouses[0]['name']} ({warehouses[0]['code']})")

    # 4. Create Product
    sku = f"COF-{int(time.time())}"
    prod_data = json.dumps({
        "sku": sku,
        "name": "Yirgacheffe Grade 1 Washed 1kg",
        "selling_price_santim": 85000,
        "cost_price_santim": 60000,
        "base_uom": "bag",
        "min_stock_level": 10
    }).encode("utf-8")
    req_prod = urllib.request.Request(f"{base_url}/inventory/products", data=prod_data, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req_prod) as resp_prod:
        prod = json.loads(resp_prod.read().decode("utf-8"))
        prod_id = prod["id"]
        print(f"4. Created Product: {prod['name']} (SKU: {prod['sku']})")

    # 5. Receive 50 bags
    recv_data = json.dumps({
        "product_id": prod_id,
        "warehouse_id": wh_id,
        "quantity": 50,
        "unit_cost_santim": 60000,
        "reason": "Direct farm delivery from Sidama cooperative"
    }).encode("utf-8")
    req_recv = urllib.request.Request(f"{base_url}/inventory/movements/receive", data=recv_data, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req_recv) as resp_recv:
        recv = json.loads(resp_recv.read().decode("utf-8"))
        print(f"5. Received Stock: {recv['quantity']} units at {recv['unit_cost_santim']} santim/unit")

    # 6. Verify Dashboard KPIs
    req_dash = urllib.request.Request(f"{base_url}/inventory/dashboard", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req_dash) as resp_dash:
        updated_kpis = json.loads(resp_dash.read().decode("utf-8"))["kpis"]
        print("6. Verified Real-Time Inventory KPIs:")
        print(f"   - Active SKUs: {updated_kpis['active_skus_count']}")
        print(f"   - Total Units On Hand: {updated_kpis['total_units_on_hand']}")
        print(f"   - Total Stock Valuation (at cost): {updated_kpis['total_stock_value_cost_santim'] / 100:,.2f} ETB")
        print(f"   - Total Stock Valuation (at retail): {updated_kpis['total_stock_value_retail_santim'] / 100:,.2f} ETB")
        print(f"   - Potential Retail Profit: {updated_kpis['potential_retail_margin_santim'] / 100:,.2f} ETB")

except urllib.error.HTTPError as e:
    err_body = e.read().decode("utf-8")
    print(f"HTTP ERROR {e.code}: {err_body}")
    raise
