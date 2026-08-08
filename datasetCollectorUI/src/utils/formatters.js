import dayjs from 'dayjs';

/**
 * Format numbers with Indian numbering style (e.g. 1,42,500)
 */
export const formatNumber = (val) => {
  if (val === null || val === undefined || isNaN(val)) return '0';
  return Number(val).toLocaleString('en-IN');
};

/**
 * Format currency in INR
 */
export const formatCurrency = (val) => {
  if (val === null || val === undefined || isNaN(val)) return '₹0.00';
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(val);
};

/**
 * Format timestamp into standard trading UI date time string
 */
export const formatDateTime = (dateStr, formatStr = 'YYYY-MM-DD HH:mm:ss') => {
  if (!dateStr) return 'N/A';
  return dayjs(dateStr).format(formatStr);
};

/**
 * Format date for input pickers (YYYY-MM-DD)
 */
export const formatDateInput = (dateStr) => {
  if (!dateStr) return '';
  return dayjs(dateStr).format('YYYY-MM-DD');
};

/**
 * Format bytes into readable database size (MB, GB, etc.)
 */
export const formatBytes = (bytes, decimals = 2) => {
  if (!bytes || bytes === 0) return '0 Bytes';
  const k = 1024;
  const dm = decimals < 0 ? 0 : decimals;
  const sizes = ['Bytes', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + ' ' + sizes[i];
};

/**
 * Format timeframe enum key to human readable format
 */
export const formatTimeframeName = (intervalStr) => {
  if (!intervalStr) return 'N/A';
  const map = {
    ONE_MINUTE: '1 Minute',
    THREE_MINUTE: '3 Minute',
    FIVE_MINUTE: '5 Minute',
    TEN_MINUTE: '10 Minute',
    FIFTEEN_MINUTE: '15 Minute',
    THIRTY_MINUTE: '30 Minute',
    ONE_HOUR: '1 Hour',
    ONE_DAY: '1 Day',
  };
  return map[intervalStr] || intervalStr;
};
