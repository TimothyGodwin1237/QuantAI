/**
 * Expiry Utility — getExpiryDetails()
 *
 * Resolves the correct expiry date for a rolling option candle using
 * the static expiry calendar and computes all derived time-to-expiry metrics.
 *
 * Algorithm for totalCycleDays:
 *   totalCycleDays = selectedExpiry − lastExpiryBeforeTradeDate (calendar days)
 *
 *   This correctly handles expiryCode > 1:
 *     tradeDate  = 2023-01-02
 *     expiryCode = 2  → selectedExpiry = 2023-01-12
 *     lastExpiryBeforeTradeDate = 2022-12-29
 *     totalCycleDays = 14
 *
 * Verified against spec examples:
 *   getExpiryDetails({ underlying:'NIFTY', expiryFlag:'WEEK', expiryCode:1, tradeDate:'2023-01-02' })
 *   → { expiryDate:'2023-01-05', totalCycleDays:7,  daysToExpiry:3,  daysToExpiryPercent:42.86, expiryProgressPercent:57.14 }
 *
 *   getExpiryDetails({ underlying:'NIFTY', expiryFlag:'WEEK', expiryCode:2, tradeDate:'2023-01-02' })
 *   → { expiryDate:'2023-01-12', totalCycleDays:14, daysToExpiry:10, daysToExpiryPercent:71.43, expiryProgressPercent:28.57 }
 *
 *   Holiday edge:
 *   getExpiryDetails({ underlying:'NIFTY', expiryFlag:'WEEK', expiryCode:1, tradeDate:'2026-03-25' })
 *   → { expiryDate:'2026-03-30', totalCycleDays:6, daysToExpiry:5, daysToExpiryPercent:83.33, expiryProgressPercent:16.67 }
 */

const { getExpiryCalendar } = require('../constants/expiryCalendar/expiryCalendar');

// ─── Internal helpers ────────────────────────────────────────────────────────

/**
 * Parse a value to a "YYYY-MM-DD" string.
 * Accepts Date objects, epoch timestamps (ms or s), or date strings.
 * Returns null if unparseable.
 *
 * @param {Date|number|string} value
 * @returns {string|null}
 */
const toDateString = (value) => {
  if (!value) return null;
  let d;
  if (value instanceof Date) {
    d = value;
  } else if (typeof value === 'number') {
    // Auto-detect seconds vs milliseconds
    d = value < 1e11 ? new Date(value * 1000) : new Date(value);
  } else {
    const clean = String(value).trim().split(' ')[0]; // strip time component
    d = new Date(clean);
  }
  if (isNaN(d.getTime())) return null;
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
};

/**
 * Count calendar days between two "YYYY-MM-DD" date strings.
 * Returns a non-negative integer.
 *
 * @param {string} fromDateStr  earlier date
 * @param {string} toDateStr    later date
 * @returns {number}
 */
const calendarDaysBetween = (fromDateStr, toDateStr) => {
  const from = new Date(fromDateStr + 'T00:00:00Z');
  const to   = new Date(toDateStr   + 'T00:00:00Z');
  const diffMs = to.getTime() - from.getTime();
  return Math.max(0, Math.round(diffMs / (1000 * 60 * 60 * 24)));
};

// ─── Public API ──────────────────────────────────────────────────────────────

/**
 * Compute expiry metadata for a rolling option candle.
 *
 * @param {object} params
 * @param {string}        params.underlying  - e.g. 'NIFTY', 'BANKNIFTY'
 * @param {string}        params.expiryFlag  - e.g. 'WEEK', 'MONTH' (currently informational)
 * @param {number|string} params.expiryCode  - 1 = nearest expiry, 2 = next-next, …
 * @param {Date|number|string} params.tradeDate - candle timestamp / trade date
 *
 * @returns {{
 *   expiryDate:            string|null,   // "YYYY-MM-DD"
 *   totalCycleDays:        number|null,   // selectedExpiry − lastExpiryBeforeTradeDate
 *   daysToExpiry:          number|null,   // selectedExpiry − tradeDate (calendar days)
 *   daysToExpiryPercent:   number|null,   // (daysToExpiry / totalCycleDays) × 100
 *   expiryProgressPercent: number|null,   // ((totalCycleDays − daysToExpiry) / totalCycleDays) × 100
 * }}
 */
const getExpiryDetails = ({ underlying, expiryFlag, expiryCode, tradeDate }) => {
  const NULL_RESULT = {
    expiryDate: null,
    totalCycleDays: null,
    daysToExpiry: null,
    daysToExpiryPercent: null,
    expiryProgressPercent: null,
  };

  // ── 1. Resolve trade date ──────────────────────────────────────────────────
  const tradeDateStr = toDateString(tradeDate);
  if (!tradeDateStr) {
    console.warn('[expiryUtils] getExpiryDetails: unparseable tradeDate:', tradeDate);
    return NULL_RESULT;
  }

  // ── 2. Load calendar ───────────────────────────────────────────────────────
  const calendar = getExpiryCalendar(underlying);
  if (!calendar || calendar.length === 0) {
    console.warn(`[expiryUtils] getExpiryDetails: no expiry calendar found for underlying "${underlying}"`);
    return NULL_RESULT;
  }

  // ── 3. Parse expiryCode ────────────────────────────────────────────────────
  const code = Math.max(1, parseInt(expiryCode, 10) || 1);

  // ── 4. Find all expiry dates >= tradeDate ──────────────────────────────────
  const upcoming = calendar.filter((d) => d >= tradeDateStr);
  if (upcoming.length < code) {
    console.warn(
      `[expiryUtils] getExpiryDetails: calendar has only ${upcoming.length} upcoming expiry(s) ` +
      `for tradeDate=${tradeDateStr}, underlying=${underlying}, but expiryCode=${code} was requested.`
    );
    return NULL_RESULT;
  }

  // ── 5. Selected expiry = code-th upcoming date (1-indexed) ────────────────
  const expiryDate = upcoming[code - 1]; // "YYYY-MM-DD"

  // ── 6. Last expiry BEFORE tradeDate ──────────────────────────────────────
  //       This is the anchor for totalCycleDays regardless of expiryCode.
  const pastExpiries = calendar.filter((d) => d < tradeDateStr);
  const prevExpiry = pastExpiries.length > 0
    ? pastExpiries[pastExpiries.length - 1]
    : null;

  // ── 7. totalCycleDays = selectedExpiry − prevExpiry ───────────────────────
  //       If there is no previous expiry (calendar starts after tradeDate),
  //       fall back to selectedExpiry − tradeDate so the ratio is always 1.
  let totalCycleDays;
  if (prevExpiry) {
    totalCycleDays = calendarDaysBetween(prevExpiry, expiryDate);
  } else {
    totalCycleDays = calendarDaysBetween(tradeDateStr, expiryDate);
  }

  if (totalCycleDays === 0) {
    // Edge case: tradeDate is exactly on an expiry, treat as 1-day cycle.
    totalCycleDays = 1;
  }

  // ── 8. daysToExpiry = selectedExpiry − tradeDate ──────────────────────────
  const daysToExpiry = calendarDaysBetween(tradeDateStr, expiryDate);

  // ── 9. Derived percentages (rounded to 2 decimal places) ──────────────────
  const daysToExpiryPercent   = parseFloat(((daysToExpiry   / totalCycleDays) * 100).toFixed(2));
  const expiryProgressPercent = parseFloat((((totalCycleDays - daysToExpiry) / totalCycleDays) * 100).toFixed(2));

  return {
    expiryDate,
    totalCycleDays,
    daysToExpiry,
    daysToExpiryPercent,
    expiryProgressPercent,
  };
};

module.exports = { getExpiryDetails, toDateString, calendarDaysBetween };
