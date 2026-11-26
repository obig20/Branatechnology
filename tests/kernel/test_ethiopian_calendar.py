"""
tests/kernel/test_ethiopian_calendar.py

Unit test suite for the deterministic Ethiopian Calendar engine.
Tests boundary conditions, leap-year Pagume 6 transitions, and 50-year roundtrip accuracy.
"""

from __future__ import annotations

import datetime
import pytest

from app.kernel.ethiopian_calendar import (
    EthiopianDate,
    ethiopian_to_gregorian,
    format_bilingual_date,
    format_ethiopian_date,
    gregorian_to_ethiopian,
    is_ethiopian_leap_year,
)


class TestEthiopianCalendarAnchors:
    def test_ethiopian_millennium_anchor(self):
        """2007-09-12 Gregorian was Meskerem 1, 2000 ዓ.ም."""
        g = datetime.date(2007, 9, 12)
        eth = gregorian_to_ethiopian(g)
        assert eth.year == 2000
        assert eth.month == 1
        assert eth.day == 1
        assert eth.month_name_am == "መስከረም"
        assert eth.month_name_en == "Meskerem"
        assert eth.formatted_am == "መስከረም 1, 2000 ዓ.ም."
        assert eth.formatted_en == "Meskerem 1, 2000 E.C."
        assert ethiopian_to_gregorian(2000, 1, 1) == g

    def test_leap_year_pagume_6(self):
        """2015 ዓ.ም. was a leap year (2015 % 4 == 3). Pagume had 6 days (Sep 11, 2023)."""
        assert is_ethiopian_leap_year(2015) is True
        g_pagume_6 = datetime.date(2023, 9, 11)
        eth = gregorian_to_ethiopian(g_pagume_6)
        assert eth.year == 2015
        assert eth.month == 13
        assert eth.day == 6
        assert eth.month_name_am == "ጳጉሜን"
        assert ethiopian_to_gregorian(2015, 13, 6) == g_pagume_6

        # Next day (Sep 12, 2023) is Meskerem 1, 2016
        g_mesk_1 = datetime.date(2023, 9, 12)
        eth_next = gregorian_to_ethiopian(g_mesk_1)
        assert eth_next.year == 2016
        assert eth_next.month == 1
        assert eth_next.day == 1
        assert ethiopian_to_gregorian(2016, 1, 1) == g_mesk_1

    def test_non_leap_pagume_5(self):
        """2016 ዓ.ም. was not leap. Pagume had 5 days (Sep 10, 2024). Next day is Sep 11."""
        assert is_ethiopian_leap_year(2016) is False
        g_pagume_5 = datetime.date(2024, 9, 10)
        eth = gregorian_to_ethiopian(g_pagume_5)
        assert eth.year == 2016
        assert eth.month == 13
        assert eth.day == 5
        assert ethiopian_to_gregorian(2016, 13, 5) == g_pagume_5

        g_mesk_1 = datetime.date(2024, 9, 11)
        eth_next = gregorian_to_ethiopian(g_mesk_1)
        assert eth_next.year == 2017
        assert eth_next.month == 1
        assert eth_next.day == 1

    def test_current_date_conversion(self):
        """Nov 26, 2026 is Hidar 17, 2019 ዓ.ም."""
        g = datetime.date(2026, 11, 26)
        eth = gregorian_to_ethiopian(g)
        assert eth.year == 2019
        assert eth.month == 3
        assert eth.day == 17
        assert eth.month_name_am == "ኅዳር"
        assert eth.formatted_am == "ኅዳር 17, 2019 ዓ.ም."
        assert eth.to_bilingual(g) == "ኅዳር 17, 2019 ዓ.ም. (Nov 26, 2026)"
        assert ethiopian_to_gregorian(2019, 3, 17) == g


class TestEthiopianCalendarRoundTrip:
    def test_fifty_year_exhaustive_round_trip(self):
        """Verify that every single day from 1995 to 2045 roundtrips perfectly without error."""
        cur = datetime.date(1995, 1, 1)
        end = datetime.date(2045, 12, 31)
        while cur <= end:
            eth = gregorian_to_ethiopian(cur)
            back = ethiopian_to_gregorian(eth.year, eth.month, eth.day)
            assert back == cur, f"Roundtrip failed for {cur}: got {eth} -> {back}"
            cur += datetime.timedelta(days=1)


class TestEthiopianCalendarValidationAndFormatting:
    def test_invalid_month_raises(self):
        with pytest.raises(ValueError, match="Invalid Ethiopian month"):
            ethiopian_to_gregorian(2017, 14, 1)

    def test_invalid_day_raises_on_regular_month(self):
        with pytest.raises(ValueError, match="Invalid Ethiopian day"):
            ethiopian_to_gregorian(2017, 1, 31)

    def test_invalid_day_raises_on_non_leap_pagume(self):
        # 2016 was not leap, max day is 5
        with pytest.raises(ValueError, match="max: 5"):
            ethiopian_to_gregorian(2016, 13, 6)

    def test_formatting_helpers(self):
        g = datetime.date(2026, 11, 26)
        assert format_ethiopian_date(g, "am") == "ኅዳር 17, 2019 ዓ.ም."
        assert format_ethiopian_date(g, "en") == "Hidar 17, 2019 E.C."
        assert format_bilingual_date(g) == "ኅዳር 17, 2019 ዓ.ም. (Nov 26, 2026)"
