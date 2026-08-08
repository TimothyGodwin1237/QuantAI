export const TIMEFRAMES = [
  { value: 'ONE_MINUTE', label: '1 Minute', shortLabel: '1m', seconds: 60 },
  { value: 'THREE_MINUTE', label: '3 Minute', shortLabel: '3m', seconds: 180 },
  { value: 'FIVE_MINUTE', label: '5 Minute', shortLabel: '5m', seconds: 300 },
  { value: 'TEN_MINUTE', label: '10 Minute', shortLabel: '10m', seconds: 600 },
  { value: 'FIFTEEN_MINUTE', label: '15 Minute', shortLabel: '15m', seconds: 900 },
  { value: 'THIRTY_MINUTE', label: '30 Minute', shortLabel: '30m', seconds: 1800 },
  { value: 'ONE_HOUR', label: '1 Hour', shortLabel: '1h', seconds: 3600 },
  { value: 'ONE_DAY', label: '1 Day', shortLabel: '1d', seconds: 86400 }
];

export const TIMEFRAME_MAP = TIMEFRAMES.reduce((acc, tf) => {
  acc[tf.value] = tf.label;
  return acc;
}, {});
