styles_path = r"C:\Users\Noha\Downloads\EALL-Automator\daily-close-pwa\src\styles.css"
with open(styles_path, "r", encoding="utf-8") as f:
    css = f.read()

# Replace repeat(4, 1fr) with repeat(5, 1fr) for bottom-nav
css = css.replace("grid-template-columns: repeat(4, 1fr)", "grid-template-columns: repeat(5, 1fr)")

extra_css = """
/* Inventory & BI Expansion Styles */
.inv-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 0 16px 12px; }
.inv-stat-card { padding: 12px 10px; border: 1px solid var(--border); border-radius: 14px; background: #fff; text-align: center; }
.inv-stat-card span { display: block; margin-bottom: 5px; color: #728078; font-size: 10px; font-weight: 750; }
.inv-stat-card strong { color: #1e3b2e; font-size: 13px; font-weight: 850; }
.inv-alert-strip { display: flex; gap: 8px; margin: 0 16px 14px; overflow-x: auto; padding-bottom: 4px; }
.inv-pill { display: inline-flex; align-items: center; gap: 6px; padding: 6px 11px; border-radius: 999px; font-size: 10px; font-weight: 800; white-space: nowrap; }
.inv-pill.crit { background: #fde8e8; color: #9c1c1c; border: 1px solid #f8b4b4; }
.inv-pill.warn { background: #fef08a; color: #713f12; border: 1px solid #fde047; }
.inv-pill.info { background: #e0f2fe; color: #0369a1; border: 1px solid #bae6fd; }
.reorder-card { margin-bottom: 9px; padding: 13px 15px; border: 1px solid var(--border); border-radius: 15px; background: #fff; }
.reorder-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px; }
.reorder-title { font-weight: 800; color: #1c362a; font-size: 13px; }
.reorder-urgency { font-size: 9px; font-weight: 900; padding: 2px 7px; border-radius: 999px; }
.reorder-urgency.CRITICAL { background: #fee2e2; color: #991b1b; }
.reorder-urgency.HIGH { background: #fef3c7; color: #92400e; }
.reorder-details { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; font-size: 11px; color: #516359; }
.reorder-details strong { color: #1e3b2e; }
.inv-product-row { display: flex; justify-content: space-between; align-items: center; padding: 11px 14px; border: 1px solid var(--border); border-radius: 13px; background: #fff; margin-bottom: 7px; }
.inv-prod-info h4 { margin: 0 0 3px; font-size: 12px; color: #1e3b2e; font-weight: 800; }
.inv-prod-info p { margin: 0; font-size: 10px; color: #728078; }
.inv-prod-numbers { text-align: right; }
.inv-prod-numbers strong { display: block; font-size: 12px; color: var(--green-dark); font-weight: 850; }
.inv-prod-numbers span { font-size: 10px; color: #728078; }
"""

if ".inv-grid" not in css:
    css += extra_css

with open(styles_path, "w", encoding="utf-8") as f:
    f.write(css)

print("Updated daily-close-pwa/src/styles.css successfully.")
