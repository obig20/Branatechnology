import re

api_path = r"C:\Users\Noha\Downloads\EALL-Automator\daily-close-pwa\src\api.ts"
with open(api_path, "r", encoding="utf-8") as f:
    api_src = f.read()

# 1. Add types if not present
types_to_add = """export type InventoryKPIs = {
  active_skus_count: number;
  total_units_on_hand: number;
  total_stock_value_cost_santim: number;
  total_stock_value_retail_santim: number;
  potential_retail_margin_santim: number;
  period_units_sold: number;
  period_revenue_santim: number;
  period_cogs_santim: number;
  period_gross_profit_santim: number;
  period_gross_margin_percentage: number;
  period_loss_cost_santim: number;
  period_loss_units: number;
  low_stock_sku_count: number;
  near_expiry_batches_count: number;
};

export type ProductItem = {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  base_uom: string;
  selling_price_santim: number;
  cost_price_santim: number;
  gross_margin_percentage: number;
  total_on_hand: number;
  min_stock_level: number;
};

export type ReplenishmentItem = {
  product_id: string;
  sku: string;
  name: string;
  base_uom: string;
  supplier_name: string;
  on_hand: number;
  reorder_point: number;
  recommended_order_quantity: number;
  packaging_suggestion: string;
  estimated_cost_santim: number;
  urgency: 'CRITICAL' | 'HIGH' | 'NORMAL';
};
"""

if "export type InventoryKPIs" not in api_src:
    api_src = api_src.replace("export type Balance =", types_to_add + "\nexport type Balance =")

# 2. Add routes
routes_to_add = """  inventoryDashboard: '/api/v1/inventory/dashboard',
  inventoryProducts: '/api/v1/inventory/products',
  inventoryReplenishment: '/api/v1/inventory/replenishment',
  inventoryReceive: '/api/v1/inventory/movements/receive',
  inventoryWarehouses: '/api/v1/inventory/warehouses',
"""
if "inventoryDashboard:" not in api_src:
    api_src = api_src.replace("authMe: '/api/v1/auth/me',", "authMe: '/api/v1/auth/me',\n" + routes_to_add)

# 3. Add mock data
mocks_to_add = """
const mockInventoryKPIs: InventoryKPIs = {
  active_skus_count: 18,
  total_units_on_hand: 2840,
  total_stock_value_cost_santim: 42500000,
  total_stock_value_retail_santim: 58900000,
  potential_retail_margin_santim: 16400000,
  period_units_sold: 430,
  period_revenue_santim: 8900000,
  period_cogs_santim: 6400000,
  period_gross_profit_santim: 2500000,
  period_gross_margin_percentage: 28.09,
  period_loss_cost_santim: 45000,
  period_loss_units: 3,
  low_stock_sku_count: 2,
  near_expiry_batches_count: 1,
};

const mockProducts: ProductItem[] = [
  { id: 'p-1', sku: 'OIL-5L', barcode: '600123456789', name: 'Sunflower Cooking Oil 5L', base_uom: 'jerrycan', selling_price_santim: 120000, cost_price_santim: 95000, gross_margin_percentage: 20.83, total_on_hand: 140, min_stock_level: 30 },
  { id: 'p-2', sku: 'SUGAR-50KG', barcode: '600987654321', name: 'Wonji White Sugar 50kg', base_uom: 'sack', selling_price_santim: 650000, cost_price_santim: 580000, gross_margin_percentage: 10.77, total_on_hand: 45, min_stock_level: 20 },
  { id: 'p-3', sku: 'RICE-25KG', barcode: '600555444333', name: 'Basmati Rice 25kg Bag', base_uom: 'bag', selling_price_santim: 380000, cost_price_santim: 290000, gross_margin_percentage: 23.68, total_on_hand: 8, min_stock_level: 25 },
  { id: 'p-4', sku: 'SOAP-BOX', barcode: '600111222333', name: 'Laundry Soap Box (24pcs)', base_uom: 'box', selling_price_santim: 180000, cost_price_santim: 125000, gross_margin_percentage: 30.56, total_on_hand: 85, min_stock_level: 40 },
  { id: 'p-5', sku: 'MILK-CART', barcode: '600444333222', name: 'UHT Milk Carton (12x1L)', base_uom: 'carton', selling_price_santim: 145000, cost_price_santim: 110000, gross_margin_percentage: 24.14, total_on_hand: 3, min_stock_level: 15 },
];

const mockReplenishment: ReplenishmentItem[] = [
  { product_id: 'p-5', sku: 'MILK-CART', name: 'UHT Milk Carton (12x1L)', base_uom: 'carton', supplier_name: 'Shola Dairy', on_hand: 3, reorder_point: 20, recommended_order_quantity: 30, packaging_suggestion: '30 cartons', estimated_cost_santim: 3300000, urgency: 'CRITICAL' },
  { product_id: 'p-3', sku: 'RICE-25KG', name: 'Basmati Rice 25kg Bag', base_uom: 'bag', supplier_name: 'Modjo Grain Importers', on_hand: 8, reorder_point: 25, recommended_order_quantity: 40, packaging_suggestion: '40 bags', estimated_cost_santim: 11600000, urgency: 'HIGH' },
];
"""
if "const mockInventoryKPIs" not in api_src:
    api_src = api_src.replace("const mockReviews: ReviewItem[] = [", mocks_to_add + "\nconst mockReviews: ReviewItem[] = [")

# Mock router handling
mock_routes_handler = """  if (path === routes.inventoryDashboard) return { kpis: mockInventoryKPIs } as T;
  if (path.startsWith(routes.inventoryProducts)) return { products: mockProducts } as T;
  if (path.startsWith(routes.inventoryReplenishment)) return { recommendations: mockReplenishment, total_estimated_reorder_cost_santim: 14900000 } as T;
  if (path === routes.inventoryWarehouses) return { warehouses: [{ id: 'wh-1', code: 'MAIN', name: 'Main Depot' }] } as T;
  if (path === routes.inventoryReceive && init?.method === 'POST') return { ok: true } as T;
"""
if "routes.inventoryDashboard" not in api_src:
    api_src = api_src.replace("if (path === routes.reviewQueue) return mockReviews.map", mock_routes_handler + "  if (path === routes.reviewQueue) return mockReviews.map")

# 4. Add methods to api object
methods_to_add = """  // ---------------------------------------------------------------------------
  // Inventory & Business Intelligence
  // ---------------------------------------------------------------------------
  async getInventoryDashboard(): Promise<{ kpis: InventoryKPIs }> {
    return request<{ kpis: InventoryKPIs }>(routes.inventoryDashboard);
  },

  async getInventoryProducts(search?: string): Promise<{ products: ProductItem[] }> {
    const q = search ? `?search=${encodeURIComponent(search)}` : '';
    return request<{ products: ProductItem[] }>(`${routes.inventoryProducts}${q}`);
  },

  async getReplenishment(): Promise<{ recommendations: ReplenishmentItem[]; total_estimated_reorder_cost_santim: number }> {
    return request<{ recommendations: ReplenishmentItem[]; total_estimated_reorder_cost_santim: number }>(routes.inventoryReplenishment);
  },

  async getWarehouses(): Promise<{ warehouses: { id: string; code: string; name: string }[] }> {
    return request<{ warehouses: { id: string; code: string; name: string }[] }>(routes.inventoryWarehouses);
  },

  async receiveStock(data: { product_id: string; warehouse_id: string; quantity: number; unit_cost_santim: number; reason?: string }): Promise<any> {
    return request(routes.inventoryReceive, { method: 'POST', body: JSON.stringify(data) });
  },
"""
if "getInventoryDashboard()" not in api_src:
    api_src = api_src.replace("async getBalances(token: string): Promise<Balance> {", methods_to_add + "\n  async getBalances(token: string): Promise<Balance> {")

with open(api_path, "w", encoding="utf-8") as f:
    f.write(api_src)

print("Updated daily-close-pwa/src/api.ts successfully.")
