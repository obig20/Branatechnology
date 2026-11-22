main_path = r"C:\Users\Noha\Downloads\EALL-Automator\daily-close-pwa\src\main.ts"
with open(main_path, "r", encoding="utf-8") as f:
    main_src = f.read()

# 1. Update icon helper to include box
box_icon = "'home' | 'plus' | 'clock' | 'check' | 'phone' | 'send' | 'arrow' | 'shield' | 'logout' | 'box'"
main_src = main_src.replace(
    "function icon(name: 'home' | 'plus' | 'clock' | 'check' | 'phone' | 'send' | 'arrow' | 'shield' | 'logout')",
    f"function icon(name: {box_icon})",
)
main_src = main_src.replace(
    "function navItem(route: string, iconName: 'home' | 'plus' | 'clock' | 'check', label: string)",
    f"function navItem(route: string, iconName: 'home' | 'plus' | 'clock' | 'check' | 'box', label: string)",
)
main_src = main_src.replace(
    "logout: '<path d=\"M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4\"/><polyline points=\"16 17 21 12 16 7\"/><line x1=\"21\" y1=\"12\" x2=\"9\" y2=\"12\"/>',",
    "logout: '<path d=\"M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4\"/><polyline points=\"16 17 21 12 16 7\"/><line x1=\"21\" y1=\"12\" x2=\"9\" y2=\"12\"/>',\n    box: '<path d=\"M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z\"/><path d=\"m3.3 7 8.7 5 8.7-5\"/><path d=\"M12 22V12\"/>',",
)

# 2. Add copy keys
copy_en_extra = """    inventory: 'Inventory', inventorySub: 'Business control & profit intelligence.',
    inventoryKicker: 'STOCK & PROFIT', stockValuation: 'Stock Value (Cost)', grossProfit: 'Gross Profit',
    grossMargin: 'Gross Margin', reorderTitle: 'Smart Reorder Suggestions', noReorders: 'All stock levels are healthy.',
    productListTitle: 'Product Catalog & Margins', unitsOnHand: 'on hand', sellPrice: 'Sell', costPrice: 'Cost',
    urgencyBadge: 'Urgent', receiveStockBtn: 'Receive Goods', potentialMargin: 'Retail Value',
"""
copy_am_extra = """    inventory: 'እቃና ትርፍ', inventorySub: 'የእቃ ክምችትና የትርፍ ትንተና።',
    inventoryKicker: 'የንግድ ቁጥጥር', stockValuation: 'የእቃ ዋጋ (በወጪ)', grossProfit: 'ጠቅላላ ትርፍ',
    grossMargin: 'የትርፍ መቶኛ', reorderTitle: 'ስማርት የማዘዣ ጥቆማዎች', noReorders: 'ሁሉም የእቃ ክምችቶች በጥሩ ሁኔታ ላይ ናቸው።',
    productListTitle: 'የእቃ ዝርዝር እና ትርፍ', unitsOnHand: 'ያለ ክምችት', sellPrice: 'መሸጫ', costPrice: 'ወጪ',
    urgencyBadge: 'አስቸኳይ', receiveStockBtn: 'እቃ አስገባ', potentialMargin: 'የችርቻሮ ዋጋ',
"""
if "inventory: 'Inventory'" not in main_src:
    main_src = main_src.replace("loginError: 'Invalid credentials. Please try again.',", "loginError: 'Invalid credentials. Please try again.',\n" + copy_en_extra)
    main_src = main_src.replace("loginError: 'áˆ˜áˆ¨áŒƒá‹Ž á‰µáŠ­áŠ­áˆˆáŠ› áŠ á‹­á‹°áˆˆáˆ á ¢ áŠ¥á‰£áŠ­á‹Ž áŠ¥áŠ•á‹°áŒˆáŠ“ á‹­áˆžáŠ­áˆ©á ¢',", "loginError: 'áˆ˜áˆ¨áŒƒá‹Ž á‰µáŠ­áŠ­áˆˆáŠ› áŠ á‹­á‹°áˆˆáˆ á ¢ áŠ¥á‰£áŠ­á‹Ž áŠ¥áŠ•á‹°áŒˆáŠ“ á‹­áˆžáŠ­áˆ©á ¢',\n" + copy_am_extra)

# 3. Update bottom nav in shell
old_nav = "${navItem('/', 'home', t().today)}${navItem('/add-sale', 'plus', t().addSale)}${navItem('/overdue', 'clock', t().overdue)}${navItem('/review', 'check', t().review)}"
new_nav = "${navItem('/', 'home', t().today)}${navItem('/inventory', 'box', t().inventory)}${navItem('/add-sale', 'plus', t().addSale)}${navItem('/overdue', 'clock', t().overdue)}${navItem('/review', 'check', t().review)}"
main_src = main_src.replace(old_nav, new_nav)

# 4. Add route in render()
if "if (state.route === '/inventory') return void renderInventory();" not in main_src:
    main_src = main_src.replace(
        "if (state.route === '/review') return void renderReview();",
        "if (state.route === '/review') return void renderReview();\n  if (state.route === '/inventory') return void renderInventory();",
    )

# 5. Add renderInventory function
render_inventory_fn = """
async function renderInventory() {
  loading(t().inventory, t().inventorySub);
  try {
    const [dashRes, repRes, prodRes] = await Promise.all([
      api.getInventoryDashboard(),
      api.getReplenishment(),
      api.getInventoryProducts(),
    ]);

    const kpis = dashRes.kpis;
    const reorders = repRes.recommendations;
    const prods = prodRes.products;

    const valCostETB = kpis.total_stock_value_cost_santim / 100;
    const valRetailETB = kpis.total_stock_value_retail_santim / 100;
    const gpETB = kpis.period_gross_profit_santim / 100;
    const marginPct = kpis.period_gross_margin_percentage;

    const reorderRows = reorders.length
      ? reorders.map((r) => `
        <div class="reorder-card">
          <div class="reorder-header">
            <div>
              <span class="reorder-title">${esc(r.name)}</span>
              <p style="margin:2px 0 0;font-size:10px;color:#728078;">${esc(r.sku)} · ${esc(r.supplier_name)}</p>
            </div>
            <span class="reorder-urgency ${esc(r.urgency)}">${esc(r.urgency)}</span>
          </div>
          <div class="reorder-details">
            <div>${state.lang === 'am' ? 'ያለ ክምችት' : 'On Hand'}: <strong>${r.on_hand} ${esc(r.base_uom)}</strong></div>
            <div>${state.lang === 'am' ? 'የሚታዘዝ' : 'Order'}: <strong>${esc(r.packaging_suggestion)}</strong></div>
          </div>
          <p style="margin:6px 0 0;font-size:10px;color:var(--green-dark);font-weight:800;">
            ${state.lang === 'am' ? 'የሚገመት ወጪ' : 'Est. Cost'}: ${money(r.estimated_cost_santim / 100)}
          </p>
        </div>
      `).join('')
      : `<div class="empty-inline">${esc(t().noReorders)}</div>`;

    const productRows = prods.length
      ? prods.map((p) => `
        <div class="inv-product-row">
          <div class="inv-prod-info">
            <h4>${esc(p.name)}</h4>
            <p>${esc(p.sku)} · ${state.lang === 'am' ? 'ወጪ' : 'Cost'}: ${money(p.cost_price_santim / 100)}</p>
          </div>
          <div class="inv-prod-numbers">
            <strong>${money(p.selling_price_santim / 100)}</strong>
            <span>${p.total_on_hand} ${esc(p.base_uom)} · <b style="color:var(--green);">${p.gross_margin_percentage}%</b></span>
          </div>
        </div>
      `).join('')
      : `<div class="empty-inline">${state.lang === 'am' ? 'ምንም እቃ አልተገኘም' : 'No products found.'}</div>`;

    const content = `
      <section class="section-block" style="padding-top:0;">
        <div class="inv-grid">
          <div class="inv-stat-card">
            <span>${esc(t().stockValuation)}</span>
            <strong>${money(valCostETB)}</strong>
          </div>
          <div class="inv-stat-card">
            <span>${esc(t().grossProfit)}</span>
            <strong style="color:var(--green);">${money(gpETB)}</strong>
            <small style="display:block;font-size:9px;color:#728078;">${marginPct}% margin</small>
          </div>
          <div class="inv-stat-card">
            <span>${esc(t().potentialMargin)}</span>
            <strong>${money(valRetailETB)}</strong>
          </div>
        </div>

        <div class="inv-alert-strip">
          <span class="inv-pill ${kpis.low_stock_sku_count > 0 ? 'crit' : 'info'}">
            ${kpis.low_stock_sku_count} ${state.lang === 'am' ? 'ዝቅተኛ ክምችት' : 'Low Stock'}
          </span>
          <span class="inv-pill ${kpis.near_expiry_batches_count > 0 ? 'warn' : 'info'}">
            ${kpis.near_expiry_batches_count} ${state.lang === 'am' ? 'ሊያልቅ የደረሰ' : 'Near Expiry'}
          </span>
          <span class="inv-pill info">
            ${kpis.active_skus_count} ${state.lang === 'am' ? 'አክቲቭ እቃዎች' : 'Active SKUs'}
          </span>
        </div>

        <div class="section-heading" style="margin-top:14px;">
          <div>
            <p class="eyebrow">${esc(t().inventoryKicker)}</p>
            <h2>${esc(t().reorderTitle)}</h2>
          </div>
        </div>
        <div style="padding:0 16px;">
          ${reorderRows}
        </div>

        <div class="section-heading" style="margin-top:20px;">
          <div>
            <p class="eyebrow">${state.lang === 'am' ? 'የእቃ ዝርዝር' : 'CATALOG'}</p>
            <h2>${esc(t().productListTitle)}</h2>
          </div>
        </div>
        <div style="padding:0 16px 20px;">
          ${productRows}
        </div>
      </section>
    `;

    shell(content, t().inventory, t().inventorySub);
  } catch (error) {
    showError(message(error), renderInventory, t().inventory);
  }
}
"""

if "async function renderInventory()" not in main_src:
    main_src += render_inventory_fn

with open(main_path, "w", encoding="utf-8") as f:
    f.write(main_src)

print("Updated daily-close-pwa/src/main.ts successfully.")
