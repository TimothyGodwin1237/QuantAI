"""Source-specific Dhan LTT decoding. Historical chart epochs are NOT feed LTTs.

Paired NSE_FNO REST/Full-feed observations on 2026-11-16 confirmed the
WebSocket integer encodes IST wall-clock components on a Unix-shaped axis.
Decode those components in IST exactly once. REST LTT is an IST date string.
Never choose the timezone by whichever conversion makes a quote look fresh.
"""
from datetime import datetime, timezone

from .settings import IST

UTC = timezone.utc


def decode_trade_time(raw, source):
    result = {'trade_at_raw': raw, 'trade_at': None, 'trade_time_error': None,
              'trade_time_encoding': source}
    try:
        if source == 'DHAN_WS_IST_WALL_EPOCH':
            if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
                raise ValueError('Invalid epoch')
            # Keep the encoded calendar components, attach their actual timezone,
            # then convert to UTC. This is not a correction to chart API epochs.
            at = datetime.fromtimestamp(raw, UTC).replace(tzinfo=IST)
        elif source == 'DHAN_REST_IST_DATETIME':
            if not isinstance(raw, str): raise ValueError('Missing REST time')
            at = datetime.strptime(raw, '%d/%m/%Y %H:%M:%S').replace(tzinfo=IST)
        else:
            raise ValueError('Unsupported source')
        # Dhan's documented 01/01/1980 sentinel is not a real current trade.
        if at.year < 2000:
            result['trade_time_error'] = 'MISSING_OR_SENTINEL_TRADE_TIME'
        else:
            result['trade_at'] = at.astimezone(UTC).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        result['trade_time_error'] = 'INVALID_OR_MISSING_TRADE_TIME'
    return result


def timestamp_age(value, now):
    """Strict aware timestamps only; missing/naive/pre-market-era data fail closed."""
    try:
        at = datetime.fromisoformat(value)
        if at.tzinfo is None or now.tzinfo is None or at.year < 2000:
            return None
        return (now - at).total_seconds()
    except (TypeError, ValueError, OverflowError):
        return None


def quote_timing(quote, now):
    quote = quote or {}
    return {'evaluated_at': now.isoformat(),
            'received_age_seconds': timestamp_age(quote.get('received_at'), now),
            'trade_age_seconds': timestamp_age(quote.get('trade_at'), now),
            'trade_at_raw': quote.get('trade_at_raw'),
            'trade_time_encoding': quote.get('trade_time_encoding'),
            'trade_time_error': quote.get('trade_time_error')}
