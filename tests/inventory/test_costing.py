"""
tests/inventory/test_costing.py

Unit tests for deterministic Moving Weighted Average Cost (WAC),
COGS, gross profit, and inventory valuation.
Strictly integer santim (Rule 1).
"""

from app.inventory.costing import (
    calculate_gross_margin_percentage,
    calculate_gross_profit,
    calculate_inventory_valuation,
    calculate_moving_average_cost,
)


def test_moving_average_cost_initial_receipt():
    # If no existing stock, new receipt cost becomes the product cost
    cost = calculate_moving_average_cost(
        current_qty=0,
        current_cost_santim=0,
        receipt_qty=100,
        receipt_cost_santim=5000,  # 50.00 ETB
    )
    assert cost == 5000


def test_moving_average_cost_weighted_average():
    # 100 units @ 50.00 ETB (5,000 santim) + 100 units @ 70.00 ETB (7,000 santim)
    # Total units = 200, Total cost = 500,000 + 700,000 = 1,200,000 santim
    # New average = 1,200,000 / 200 = 6,000 santim (60.00 ETB)
    cost = calculate_moving_average_cost(
        current_qty=100,
        current_cost_santim=5000,
        receipt_qty=100,
        receipt_cost_santim=7000,
    )
    assert cost == 6000


def test_moving_average_cost_half_up_rounding():
    # 2 units @ 100 santim (200) + 1 unit @ 102 santim (102) = 302 santim / 3 units = 100.666... santim
    # Round half-up -> 101 santim
    cost = calculate_moving_average_cost(
        current_qty=2,
        current_cost_santim=100,
        receipt_qty=1,
        receipt_cost_santim=102,
    )
    assert cost == 101


def test_moving_average_cost_zero_receipt():
    cost = calculate_moving_average_cost(
        current_qty=50,
        current_cost_santim=3500,
        receipt_qty=0,
        receipt_cost_santim=4000,
    )
    assert cost == 3500


def test_gross_profit_and_margin():
    # Revenue: 1,000 ETB (100,000 santim)
    # COGS: 700 ETB (70,000 santim)
    # Gross Profit: 300 ETB (30,000 santim)
    # Margin: 30.0%
    gp = calculate_gross_profit(revenue_santim=100000, cogs_santim=70000)
    assert gp == 30000

    margin = calculate_gross_margin_percentage(revenue_santim=100000, gross_profit_santim=gp)
    assert margin == 30.0


def test_negative_gross_profit_when_sold_below_cost():
    # Sold below cost (liquidation / fire sale / pricing error)
    # Revenue: 400 ETB (40,000 santim)
    # COGS: 500 ETB (50,000 santim)
    # Gross profit: -100 ETB (-10,000 santim)
    gp = calculate_gross_profit(revenue_santim=40000, cogs_santim=50000)
    assert gp == -10000

    margin = calculate_gross_margin_percentage(revenue_santim=40000, gross_profit_santim=gp)
    assert margin == -25.0


def test_inventory_valuation():
    # 500 cartons @ 4,500 santim each = 2,250,000 santim (22,500.00 ETB)
    val = calculate_inventory_valuation(quantity=500, unit_cost_santim=4500)
    assert val == 2250000

    assert calculate_inventory_valuation(quantity=0, unit_cost_santim=4500) == 0
    assert calculate_inventory_valuation(quantity=500, unit_cost_santim=0) == 0
