import re

file_path = r"C:\Users\Noha\Downloads\daily-close\app\api\v1\inventory.py"
with open(file_path, "r", encoding="utf-8") as f:
    src = f.read()

# 1. add_warehouse
old_wh = """        session.commit()
        return {
            "id": str(wh.id),
            "code": wh.code,
            "name": wh.name,
            "is_primary": wh.is_primary,
        }"""
new_wh = """        res = {
            "id": str(wh.id),
            "code": wh.code,
            "name": wh.name,
            "is_primary": wh.is_primary,
        }
        session.commit()
        return res"""
src = src.replace(old_wh, new_wh)

# 2. add_supplier
old_sup = """        session.commit()
        return {"id": str(sup.id), "name": sup.name}"""
new_sup = """        res = {"id": str(sup.id), "name": sup.name}
        session.commit()
        return res"""
src = src.replace(old_sup, new_sup)

# 3. add_category
old_cat = """        session.commit()
        return {"id": str(cat.id), "name": cat.name, "code": cat.code}"""
new_cat = """        res = {"id": str(cat.id), "name": cat.name, "code": cat.code}
        session.commit()
        return res"""
src = src.replace(old_cat, new_cat)

# 4. add_product
old_prod = """        session.commit()
        return {
            "id": str(prod.id),
            "sku": prod.sku,
            "name": prod.name,
            "selling_price_santim": prod.selling_price_santim,
            "cost_price_santim": prod.cost_price_santim,
        }"""
new_prod = """        res = {
            "id": str(prod.id),
            "sku": prod.sku,
            "name": prod.name,
            "selling_price_santim": prod.selling_price_santim,
            "cost_price_santim": prod.cost_price_santim,
        }
        session.commit()
        return res"""
src = src.replace(old_prod, new_prod)

# 5. receive_goods
old_recv = """        session.commit()
        return {
            "movement_id": str(mov.id),
            "movement_type": mov.movement_type,
            "quantity": mov.quantity,
            "unit_cost_santim": mov.unit_cost_santim,
            "total_cost_santim": mov.total_cost_santim,
        }"""
new_recv = """        res = {
            "movement_id": str(mov.id),
            "movement_type": mov.movement_type,
            "quantity": mov.quantity,
            "unit_cost_santim": mov.unit_cost_santim,
            "total_cost_santim": mov.total_cost_santim,
        }
        session.commit()
        return res"""
src = src.replace(old_recv, new_recv)

# 6. dispatch_goods
old_disp = """        session.commit()
        return {
            "movement_id": str(mov.id),
            "movement_type": mov.movement_type,
            "quantity": mov.quantity,
            "unit_cost_santim": mov.unit_cost_santim,
            "total_cost_santim": mov.total_cost_santim,
        }"""
new_disp = """        res = {
            "movement_id": str(mov.id),
            "movement_type": mov.movement_type,
            "quantity": mov.quantity,
            "unit_cost_santim": mov.unit_cost_santim,
            "total_cost_santim": mov.total_cost_santim,
        }
        session.commit()
        return res"""
src = src.replace(old_disp, new_disp)

# 7. transfer_goods
old_trf = """        session.commit()
        return {
            "outbound_movement_id": str(out_mov.id),
            "inbound_movement_id": str(in_mov.id),
            "quantity": data.quantity,
        }"""
new_trf = """        res = {
            "outbound_movement_id": str(out_mov.id),
            "inbound_movement_id": str(in_mov.id),
            "quantity": data.quantity,
        }
        session.commit()
        return res"""
src = src.replace(old_trf, new_trf)

# 8. adjust_inventory_count
old_adj = """        session.commit()
        return {
            "status": "adjusted",
            "movement_id": str(mov.id) if mov else None,
            "adjusted_quantity": data.physical_quantity,
        }"""
new_adj = """        res = {
            "status": "adjusted",
            "movement_id": str(mov.id) if mov else None,
            "adjusted_quantity": data.physical_quantity,
        }
        session.commit()
        return res"""
src = src.replace(old_adj, new_adj)

# 9. write_off_damage
old_dmg = """        session.commit()
        return {
            "movement_id": str(mov.id),
            "quantity": mov.quantity,
            "loss_value_santim": mov.total_cost_santim,
        }"""
new_dmg = """        res = {
            "movement_id": str(mov.id),
            "quantity": mov.quantity,
            "loss_value_santim": mov.total_cost_santim,
        }
        session.commit()
        return res"""
src = src.replace(old_dmg, new_dmg)

# 10. write_off_expiry
old_exp = """        session.commit()
        return {
            "movement_id": str(mov.id),
            "quantity": mov.quantity,
            "loss_value_santim": mov.total_cost_santim,
        }"""
new_exp = """        res = {
            "movement_id": str(mov.id),
            "quantity": mov.quantity,
            "loss_value_santim": mov.total_cost_santim,
        }
        session.commit()
        return res"""
src = src.replace(old_exp, new_exp)

with open(file_path, "w", encoding="utf-8") as f:
    f.write(src)

with open(r"C:\Users\Noha\Downloads\EALL-Automator\daily-close-backend\app\api\v1\inventory.py", "w", encoding="utf-8") as f:
    f.write(src)

print("Updated app/api/v1/inventory.py in both repositories.")
