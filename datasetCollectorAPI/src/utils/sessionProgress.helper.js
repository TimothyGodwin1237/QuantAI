const {
  REGULAR_SESSION_START,
  REGULAR_SESSION_END,
  MUHURAT_SESSIONS
} = require('../constants/marketSessions');

/**
 * Parses "HH:MM" string to minutes from midnight (0-1439)
 * @param {string} timeStr - e.g. "09:15"
 * @returns {number}
 */
const timeToMinutes = (timeStr) => {
  const [hours, minutes] = timeStr.split(':').map((v) => parseInt(v, 10));
  return hours * 60 + minutes;
};

/**
 * Formats a Date object or ISO string into IST date string ("YYYY-MM-DD") and minutes from midnight in IST.
 * IST offset is UTC + 5 hours 30 minutes (330 minutes).
 * 
 * @param {Date|string|number} timestamp
 * @returns {{ istDateStr: string, istTotalMinutes: number }}
 */
const getISTTimeInfo = (timestamp) => {
  const dateObj = timestamp instanceof Date ? timestamp : new Date(timestamp);
  if (isNaN(dateObj.getTime())) {
    return { istDateStr: null, istTotalMinutes: null };
  }

  // Calculate IST Date components (+05:30)
  const IST_OFFSET_MS = (5 * 60 + 30) * 60 * 1000;
  const istDate = new Date(dateObj.getTime() + IST_OFFSET_MS);

  const year = istDate.getUTCFullYear();
  const month = String(istDate.getUTCMonth() + 1).padStart(2, '0');
  const day = String(istDate.getUTCDate()).padStart(2, '0');
  const istDateStr = `${year}-${month}-${day}`;

  const hours = istDate.getUTCHours();
  const minutes = istDate.getUTCMinutes();
  const istTotalMinutes = hours * 60 + minutes;

  return { istDateStr, istTotalMinutes };
};

/**
 * Calculates session_progress_percent and is_muhurat for a given candle timestamp.
 * 
 * Calculation Order:
 * 1. Convert timestamp to IST.
 * 2. Check the date against MUHURAT_SESSIONS.
 * 3. If it is a configured Muhurat session:
 *      use Muhurat start/end
 *      if inside session: is_muhurat = true, session_progress_percent = (elapsed / duration) * 100
 *      if outside session: is_muhurat = false, session_progress_percent = null
 * 4. Otherwise:
 *      use regular 09:15–15:30
 *      is_muhurat = false
 *      if inside session: session_progress_percent = (elapsed / 375) * 100
 *      if outside session: session_progress_percent = null
 * 
 * @param {Date|string|number} timestamp - Candle timestamp
 * @returns {{ session_progress_percent: number|null, is_muhurat: boolean }}
 */
const calculateSessionProgress = (timestamp) => {
  if (!timestamp) {
    return {
      session_progress_percent: null,
      is_muhurat: false
    };
  }

  const { istDateStr, istTotalMinutes } = getISTTimeInfo(timestamp);
  if (!istDateStr || istTotalMinutes === null) {
    return {
      session_progress_percent: null,
      is_muhurat: false
    };
  }

  // Check if date matches any configured Muhurat session
  const muhuratConfig = MUHURAT_SESSIONS.find((s) => s.date === istDateStr);

  if (muhuratConfig) {
    const startMinutes = timeToMinutes(muhuratConfig.start);
    const endMinutes = timeToMinutes(muhuratConfig.end);
    const duration = endMinutes - startMinutes;

    // Check whether the candle timestamp falls inside that Muhurat session [start, end)
    if (istTotalMinutes >= startMinutes && istTotalMinutes < endMinutes && duration > 0) {
      const elapsed = istTotalMinutes - startMinutes;
      const progress = parseFloat(((elapsed / duration) * 100).toFixed(2));
      return {
        session_progress_percent: progress,
        is_muhurat: true
      };
    }

    // Outside Muhurat session window on a Muhurat date
    return {
      session_progress_percent: null,
      is_muhurat: false
    };
  }

  // Regular Trading Session: 09:15 to 15:30 (375 minutes)
  const regStartMinutes = timeToMinutes(REGULAR_SESSION_START);
  const regEndMinutes = timeToMinutes(REGULAR_SESSION_END);
  const regDuration = regEndMinutes - regStartMinutes; // 375

  if (istTotalMinutes >= regStartMinutes && istTotalMinutes < regEndMinutes && regDuration > 0) {
    const elapsed = istTotalMinutes - regStartMinutes;
    const progress = parseFloat(((elapsed / regDuration) * 100).toFixed(2));
    return {
      session_progress_percent: progress,
      is_muhurat: false
    };
  }

  // Pre-market (< 09:15) or Post-market (>= 15:30)
  return {
    session_progress_percent: null,
    is_muhurat: false
  };
};

module.exports = {
  calculateSessionProgress,
  getISTTimeInfo,
  timeToMinutes
};
