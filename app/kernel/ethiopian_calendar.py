"""
app/kernel/ethiopian_calendar.py

Deterministic Ethiopian Calendar (Ge'ez / ዓ.ም.) conversion and formatting engine.
Converts bi-directionally between Gregorian dates and the 13-month Ethiopian Calendar:
  - 12 regular months of 30 days each (Meskerem through Nehase)
  - 1 intercalary month of 5 days (6 days in a leap year) (Pagume / ጳጉሜን)
  - Leap year logic: Ethiopian leap years occur when year % 4 == 3.
  - New Year (1 Meskerem) corresponds to September 11 (or September 12 in year after leap).

Designed for Ethiopian merchants to see defter debt aging, daily closeout sheets,
and paper thermal receipts in their native business calendar context.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Literal

ETHIOPIAN_MONTHS_AM: tuple[str, ...] = (
    "",
    "መስከረም",
    "ጥቅምት",
    "ኅዳር",
    "ታኅሣሥ",
    "ጥር",
    "የካቲት",
    "መጋቢት",
    "ሚያዝያ",
    "ግንቦት",
    "ሰኔ",
    "ሐምሌ",
    "ነሐሴ",
    "ጳጉሜን",
)

ETHIOPIAN_MONTHS_EN: tuple[str, ...] = (
    "",
    "Meskerem",
    "Tikimt",
    "Hidar",
    "Tahsas",
    "Tir",
    "Yakatit",
    "Megabit",
    "Miazia",
    "Ginbot",
    "Sene",
    "Hamle",
    "Nehase",
    "Pagume",
)


@dataclass(frozen=True)
class EthiopianDate:
    """Represents a validated date in the Ethiopian Calendar (ዓ.ም.)."""

    year: int
    month: int
    day: int
    month_name_am: str
    month_name_en: str
    is_leap_year: bool

    @property
    def formatted_am(self) -> str:
        """e.g. 'ኅዳር 17, 2019 ዓ.ም.'"""
        return f"{self.month_name_am} {self.day}, {self.year} ዓ.ም."

    @property
    def formatted_en(self) -> str:
        """e.g. 'Hidar 17, 2019 E.C.'"""
        return f"{self.month_name_en} {self.day}, {self.year} E.C."

    @property
    def short_iso(self) -> str:
        """e.g. '2019-03-17'"""
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"

    def to_bilingual(self, gdate: datetime.date | None = None) -> str:
        """e.g. 'ኅዳር 17, 2019 ዓ.ም. (Nov 26, 2026)'"""
        if gdate is None:
            gdate = ethiopian_to_gregorian(self.year, self.month, self.day)
        g_str = gdate.strftime("%b %d, %Y")
        return f"{self.formatted_am} ({g_str})"


def is_ethiopian_leap_year(year: int) -> bool:
    """Returns True if the given Ethiopian year has 6 days in Pagume."""
    return (year % 4) == 3


def ethiopian_to_gregorian(ey: int, em: int, ed: int) -> datetime.date:
    """
    Converts Ethiopian (year, month, day) to a Gregorian datetime.date.
    Validates month (1-13) and days (1-30 for months 1-12, 1-5 or 1-6 for Pagume).
    """
    if em < 1 or em > 13:
        raise ValueError(f"Invalid Ethiopian month: {em} (must be 1-13)")
    is_leap = is_ethiopian_leap_year(ey)
    max_days = 6 if (em == 13 and is_leap) else (5 if em == 13 else 30)
    if ed < 1 or ed > max_days:
        raise ValueError(f"Invalid Ethiopian day {ed} for month {em} in year {ey} (max: {max_days})")

    gy = ey + 7
    # Meskerem 1 starts on Sept 12 if previous Ethiopian year was leap (had Pagume 6)
    start_day = 12 if is_ethiopian_leap_year(ey - 1) else 11
    meskerem_1 = datetime.date(gy, 9, start_day)
    days_offset = (em - 1) * 30 + (ed - 1)
    return meskerem_1 + datetime.timedelta(days=days_offset)


def gregorian_to_ethiopian(gdate: datetime.date) -> EthiopianDate:
    """
    Converts a Gregorian datetime.date to an EthiopianDate dataclass.
    Handles leap-year transitions and Pagume boundaries.
    """
    gy = gdate.year
    ey = gy - 8

    # Check boundaries of Meskerem 1 for current vs next Ethiopian year
    start_day_prev = 12 if is_ethiopian_leap_year(ey - 1) else 11
    m1_prev = datetime.date(ey + 7, 9, start_day_prev)

    ey_next = ey + 1
    start_day_next = 12 if is_ethiopian_leap_year(ey_next - 1) else 11
    m1_next = datetime.date(ey_next + 7, 9, start_day_next)

    if gdate >= m1_next:
        ey_active = ey_next
        m1_active = m1_next
    else:
        ey_active = ey
        m1_active = m1_prev

    diff_days = (gdate - m1_active).days
    em = (diff_days // 30) + 1
    ed = (diff_days % 30) + 1

    return EthiopianDate(
        year=ey_active,
        month=em,
        day=ed,
        month_name_am=ETHIOPIAN_MONTHS_AM[em],
        month_name_en=ETHIOPIAN_MONTHS_EN[em],
        is_leap_year=is_ethiopian_leap_year(ey_active),
    )


def format_ethiopian_date(gdate: datetime.date, lang: Literal["am", "en"] = "am") -> str:
    """Formats a Gregorian date directly to localized Ethiopian string."""
    ed = gregorian_to_ethiopian(gdate)
    return ed.formatted_am if lang == "am" else ed.formatted_en


def format_bilingual_date(gdate: datetime.date) -> str:
    """Formats a Gregorian date to bilingual Ethiopian + Gregorian string."""
    ed = gregorian_to_ethiopian(gdate)
    return ed.to_bilingual(gdate)
