api_path = r"C:\Users\Noha\Downloads\EALL-Automator\daily-close-pwa\src\api.ts"
with open(api_path, "r", encoding="utf-8") as f:
    api_src = f.read()

inventory_api_methods = """  // ---------------------------------------------------------------------------
  // Inventory & Business Intelligence
  // ---------------------------------------------------------------------------
  getInventoryDashboard: () => request<{ kpis: InventoryKPIs }>(routes.inventoryDashboard),
  getInventoryProducts: (search?: string) => request<{ products: ProductItem[] }>(`${routes.inventoryProducts}${search ? `?search=${encodeURIComponent(search)}` : ''}`),
  getReplenishment: () => request<{ recommendations: ReplenishmentItem[]; total_estimated_reorder_cost_santim: number }>(routes.inventoryReplenishment),
  getWarehouses: () => request<{ warehouses: { id: string; code: string; name: string }[] }>(routes.inventoryWarehouses),
  receiveStock: (data: { product_id: string; warehouse_id: string; quantity: number; unit_cost_santim: number; reason?: string }) =>
    request<{ movement_id: string }>(routes.inventoryReceive, { method: 'POST', body: JSON.stringify(data) }),
};"""

if "getInventoryDashboard:" not in api_src:
    # replace the closing }; of api
    last_brace = api_src.rfind("};")
    if last_brace != -1:
        api_src = api_src[:last_brace] + inventory_api_methods + api_src[last_brace + 2:]

with open(api_path, "w", encoding="utf-8") as f:
    f.write(api_src)

print("Added inventory methods to api.ts")

# Now update main.ts
main_path = r"C:\Users\Noha\Downloads\EALL-Automator\daily-close-pwa\src\main.ts"
with open(main_path, "r", encoding="utf-8") as f:
    main_src = f.read()

# Add types to import if not present
if "type InventoryKPIs" not in main_src:
    main_src = main_src.replace(
        "import { api, type AuthUser, type Balance, type Dashboard, type Language, type ReviewItem, type Shop } from './api';",
        "import { api, type AuthUser, type Balance, type Dashboard, type Language, type ReviewItem, type Shop, type InventoryKPIs, type ProductItem, type ReplenishmentItem } from './api';",
    )

# Fix type annotations on r and p in renderInventory
main_src = main_src.replace(
    "const reorderRows = reorders.length\n      ? reorders.map((r) => `",
    "const reorderRows = reorders.length\n      ? reorders.map((r: ReplenishmentItem) => `",
)
main_src = main_src.replace(
    "const productRows = prods.length\n      ? prods.map((p) => `",
    "const productRows = prods.length\n      ? prods.map((p: ProductItem) => `",
)

with open(main_path, "w", encoding="utf-8") as f:
    f.write(main_src)

print("Updated main.ts with types")
