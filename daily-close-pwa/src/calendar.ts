/**
 * daily-close-pwa/src/calendar.ts
 *
 * Deterministic Ethiopian Calendar (Ge'ez / ዓ.ም.) Engine for Daily Close PWA.
 * Zero external dependencies. Converts bi-directionally between Gregorian and Ethiopian dates:
 *   - 12 months of 30 days each + 1 month of 5 days (6 in leap year) (Pagume / ጳጉሜን)
 *   - Ethiopian leap year occurs when year % 4 === 3.
 *   - Meskerem 1 starts on Sept 11 (or Sept 12 following a leap year).
 *
 * Provides bilingual display helpers for header badges, receipts, and closeouts.
 */

export interface EthiopianDate {
  year: number;
  month: number;
  day: number;
  monthNameAm: string;
  monthNameEn: string;
  isLeapYear: boolean;
  formattedAm: string;
  formattedEn: string;
  formattedBilingual: string;
  shortIso: string;
}

export const ETHIOPIAN_MONTHS_AM: readonly string[] = [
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
];

export const ETHIOPIAN_MONTHS_EN: readonly string[] = [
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
];

export function isEthiopianLeapYear(year: number): boolean {
  return ((year % 4) + 4) % 4 === 3;
}

/**
 * Converts a JS Date (or UTC/local date) to an EthiopianDate object.
 */
export function toEthiopian(gDateInput: Date | string | number = new Date()): EthiopianDate {
  const gDate = typeof gDateInput === "object" ? gDateInput : new Date(gDateInput);
  const gy = gDate.getFullYear();
  const ey = gy - 8;

  // Meskerem 1 of ey (previous Ethiopian year anchor)
  const startDayPrev = isEthiopianLeapYear(ey - 1) ? 12 : 11;
  const m1Prev = new Date(ey + 7, 8, startDayPrev); // month index 8 is September

  // Meskerem 1 of ey + 1 (next Ethiopian year anchor)
  const eyNext = ey + 1;
  const startDayNext = isEthiopianLeapYear(eyNext - 1) ? 12 : 11;
  const m1Next = new Date(eyNext + 7, 8, startDayNext);

  // Normalize midnight timestamps to prevent timezone/daylight jitter
  const gMidnight = new Date(gDate.getFullYear(), gDate.getMonth(), gDate.getDate()).getTime();
  const prevMidnight = new Date(m1Prev.getFullYear(), m1Prev.getMonth(), m1Prev.getDate()).getTime();
  const nextMidnight = new Date(m1Next.getFullYear(), m1Next.getMonth(), m1Next.getDate()).getTime();

  let eyActive: number;
  let m1ActiveTime: number;

  if (gMidnight >= nextMidnight) {
    eyActive = eyNext;
    m1ActiveTime = nextMidnight;
  } else {
    eyActive = ey;
    m1ActiveTime = prevMidnight;
  }

  const diffDays = Math.round((gMidnight - m1ActiveTime) / 86400000);
  const em = Math.floor(diffDays / 30) + 1;
  const ed = (diffDays % 30) + 1;
  const isLeap = isEthiopianLeapYear(eyActive);

  const monthNameAm = ETHIOPIAN_MONTHS_AM[em] || "";
  const monthNameEn = ETHIOPIAN_MONTHS_EN[em] || "";
  const formattedAm = `${monthNameAm} ${ed}, ${eyActive} ዓ.ም.`;
  const formattedEn = `${monthNameEn} ${ed}, ${eyActive} E.C.`;

  // Gregorian short string
  const monthsGreg = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const gregStr = `${monthsGreg[gDate.getMonth()]} ${gDate.getDate()}, ${gDate.getFullYear()}`;
  const formattedBilingual = `${formattedAm} (${gregStr})`;

  const shortIso = `${eyActive.toString().padStart(4, "0")}-${em.toString().padStart(2, "0")}-${ed.toString().padStart(2, "0")}`;

  return {
    year: eyActive,
    month: em,
    day: ed,
    monthNameAm,
    monthNameEn,
    isLeapYear: isLeap,
    formattedAm,
    formattedEn,
    formattedBilingual,
    shortIso,
  };
}

/**
 * Converts Ethiopian year, month, day to Gregorian Date.
 */
export function toGregorian(ey: number, em: number, ed: number): Date {
  if (em < 1 || em > 13) {
    throw new Error(`Invalid Ethiopian month: ${em}`);
  }
  const isLeap = isEthiopianLeapYear(ey);
  const maxDays = em === 13 ? (isLeap ? 6 : 5) : 30;
  if (ed < 1 || ed > maxDays) {
    throw new Error(`Invalid Ethiopian day ${ed} for month ${em} in year ${ey} (max: ${maxDays})`);
  }

  const gy = ey + 7;
  const startDay = isEthiopianLeapYear(ey - 1) ? 12 : 11;
  const meskerem1 = new Date(gy, 8, startDay);
  const daysOffset = (em - 1) * 30 + (ed - 1);
  const res = new Date(meskerem1.getTime() + daysOffset * 86400000);
  return res;
}

/**
 * Format date for merchant UI header badge or display
 */
export function formatEthiopian(dateInput: Date | string | number = new Date(), lang: "am" | "en" = "am"): string {
  const eth = toEthiopian(dateInput);
  return lang === "am" ? eth.formattedAm : eth.formattedEn;
}

/**
 * Format date bilingual e.g. "ኅዳር 17, 2019 ዓ.ም. (Nov 26, 2026)"
 */
export function formatBilingualDate(dateInput: Date | string | number = new Date()): string {
  return toEthiopian(dateInput).formattedBilingual;
}

/**
 * Formats bilingual compact timestamp for thermal ESC/POS receipts
 * e.g. "17/03/2019 ዓ.ም. 14:35 (26/11/2026)"
 */
export function formatReceiptTimestamp(dateInput: Date | string | number = new Date()): string {
  const d = typeof dateInput === "object" ? dateInput : new Date(dateInput);
  const eth = toEthiopian(d);
  const hh = d.getHours().toString().padStart(2, "0");
  const mm = d.getMinutes().toString().padStart(2, "0");
  const gDay = d.getDate().toString().padStart(2, "0");
  const gMon = (d.getMonth() + 1).toString().padStart(2, "0");
  const gYear = d.getFullYear();

  return `${eth.day.toString().padStart(2, "0")}/${eth.month.toString().padStart(2, "0")}/${eth.year} ዓ.ም. ${hh}:${mm} (${gDay}/${gMon}/${gYear})`;
}
