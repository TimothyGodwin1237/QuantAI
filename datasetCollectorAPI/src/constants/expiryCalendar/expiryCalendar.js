/**
 * Expiry Calendar Registry
 *
 * Central map: underlying name (uppercase) → sorted expiry dates string[].
 *
 * To add a new underlying (e.g. BANKNIFTY):
 *   1. Create `bankniftyExpiryCalendar.js` in this directory.
 *   2. Import and add it to EXPIRY_CALENDARS below.
 *   The collector logic requires NO changes.
 *
 * Lookup is case-insensitive (keys stored uppercase).
 */

const { NIFTY_EXPIRIES } = require('./niftyExpiryCalendar');

/**
 * Registry: underlying → sorted "YYYY-MM-DD" expiry date arrays (ascending).
 * Add new underlyings here when their calendars become available.
 *
 * @type {Record<string, string[]>}
 */
const EXPIRY_CALENDARS = {
  NIFTY: NIFTY_EXPIRIES,

  // ── Placeholders — populate when calendars are ready ──
  BANKNIFTY:   [],
  FINNIFTY:    [],
  MIDCPNIFTY:  [],
  SENSEX:      [],
  BANKEX:      [],
};

/**
 * Returns the sorted expiry date array for a given underlying.
 * Falls back to NIFTY if the underlying is unknown.
 *
 * @param {string} underlying - e.g. 'NIFTY', 'BANKNIFTY'
 * @returns {string[]} Sorted "YYYY-MM-DD" expiry dates
 */
const getExpiryCalendar = (underlying) => {
  const key = String(underlying || 'NIFTY').trim().toUpperCase();
  return EXPIRY_CALENDARS[key] || EXPIRY_CALENDARS['NIFTY'];
};

module.exports = { EXPIRY_CALENDARS, getExpiryCalendar };
