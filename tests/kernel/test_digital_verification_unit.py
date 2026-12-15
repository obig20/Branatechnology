"""
tests/kernel/test_digital_verification_unit.py

Pure unit tests (no database required) for:
  - Telebirr, CBE, and Bank of Abyssinia (BOA) SMS/QR parsing
  - Canonical reference normalization
  - Integer santim inventory costing math
"""

from __future__ import annotations

from app.inventory.costing import (
    calculate_gross_margin_percentage,
    calculate_gross_profit,
    calculate_moving_average_cost,
)
from app.kernel.digital_verification import (
    extract_canonical_reference,
    parse_payment_receipt_text,
)


def test_parse_boa_qr_and_sms_receipts():
    qr_url = "https://cs.bankofabyssinia.com/slip/?trx=FT26333BOA99"
    parsed_qr = parse_payment_receipt_text(qr_url)
    assert parsed_qr.provider == "boa"
    assert parsed_qr.reference == "FT26333BOA99"
    assert parsed_qr.receipt_url == qr_url

    sms = (
        "Dear Customer, your Bank of Abyssinia account has been credited with "
        "ETB 1,250.75 on 2026-12-13. Ref: BOA99881122."
    )
    parsed_sms = parse_payment_receipt_text(sms)
    assert parsed_sms.provider == "boa"
    assert parsed_sms.reference == "BOA99881122"
    assert parsed_sms.amount_santim == 125075


def test_extract_canonical_reference_normalizes_urls_and_manual_codes():
    ref_url, prov_url, is_slip_url = extract_canonical_reference(
        "https://apps.cbe.com.et:100/?id=FT26333ABCD9"
    )
    assert ref_url == "FT26333ABCD9"
    assert prov_url == "cbe"
    assert is_slip_url is False

    ref_sms, prov_sms, is_slip_sms = extract_canonical_reference(
        "You have received ETB 500.00 from Abebe. Transaction number: TB44556677."
    )
    assert ref_sms == "TB44556677"
    assert prov_sms == "telebirr"
    assert is_slip_sms is True

    ref_bare, prov_bare, is_slip_bare = extract_canonical_reference(
        "  tb-pay-1122  ", fallback_provider="telebirr"
    )
    assert ref_bare == "TB-PAY-1122"
    assert prov_bare == "telebirr"
    assert is_slip_bare is False


def test_integer_santim_costing_and_margin():
    wac = calculate_moving_average_cost(10, 10000, 10, 12000)
    assert wac == 11000  # 110.00 ETB in integer santim

    gp = calculate_gross_profit(25000, 18000)
    assert gp == 7000
    assert calculate_gross_margin_percentage(25000, gp) == 28.0
