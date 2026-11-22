"""
app/inventory/costing.py

Deterministic costing and profitability engine.
Strictly integer santim (Rule 1). No float values in monetary domain operations.
"""

from __future__ import annotations


def calculate_moving_average_cost(
    current_qty: int,
    current_cost_santim: int,
    receipt_qty: int,
    receipt_cost_santim: int,
) -> int:
    """
    Compute new Moving Weighted Average Cost (WAC) per unit in Santim.

    Formula:
        New WAC = ((Current Qty * Current WAC) + (Receipt Qty * Receipt Cost)) / (Current Qty + Receipt Qty)

    Uses deterministic half-up rounding in pure integer arithmetic.
    """
    if receipt_qty <= 0:
        return max(0, current_cost_santim)
    if current_qty <= 0 or current_cost_santim <= 0:
        return max(0, receipt_cost_santim)

    total_qty = current_qty + receipt_qty
    total_cost = (current_qty * current_cost_santim) + (receipt_qty * receipt_cost_santim)

    # Half-up rounding in integer math
    return (total_cost + (total_qty // 2)) // total_qty


def calculate_gross_profit(revenue_santim: int, cogs_santim: int) -> int:
    """
    Gross Profit = Revenue - COGS (in Santim).
    Can be negative if goods sold below cost.
    """
    return revenue_santim - cogs_santim


def calculate_gross_margin_percentage(revenue_santim: int, gross_profit_santim: int) -> float:
    """
    Gross Margin % = (Gross Profit / Revenue) * 100.
    Returns percentage rounded to 2 decimal places for presentation.
    """
    if revenue_santim <= 0:
        return 0.0
    return round((gross_profit_santim / revenue_santim) * 100.0, 2)


def calculate_inventory_valuation(quantity: int, unit_cost_santim: int) -> int:
    """
    Total stock valuation in Santim at current weighted average cost.
    """
    if quantity <= 0 or unit_cost_santim <= 0:
        return 0
    return quantity * unit_cost_santim
