const { test, describe, after } = require('node:test');
const assert = require('node:assert');
const db = require('../src/config/db');
const { loadOptionCandles } = require('../src/services/options.repository');

describe('Options Repository Tests', () => {
  after(async () => {
    await db.pool.end();
  });
  test('loads real option candles for NIFTY call on 2024-08-08', async () => {
    const result = await loadOptionCandles({
      symbol: 'NIFTY',
      option_type: 'CALL',
      strike: 24100,
      timestamp: '2024-08-08T04:45:00.000Z'
    });

    assert.strictEqual(result.symbol, 'NIFTY');
    assert.strictEqual(result.option_type, 'CALL');
    assert.strictEqual(result.strike, 24100);
    assert.ok(result.candles.length > 0, 'Should return candles');
    assert.ok(result.matching_candle, 'Should find matching candle at 04:45:00');
    assert.strictEqual(result.matching_candle.timestamp, '2024-08-08T04:45:00.000Z');
    assert.strictEqual(result.matching_candle.strike, 24100);
    assert.ok(result.matching_candle.open > 0, 'Open should be positive');
  });

  test('loads real option candles for NIFTY put on 2024-08-08 with CE/PE alias', async () => {
    const result = await loadOptionCandles({
      symbol: 'NIFTY',
      option_type: 'PE',
      strike: 24200,
      timestamp: '2024-08-08T04:45:00.000Z'
    });

    assert.strictEqual(result.option_type, 'PUT');
    assert.strictEqual(result.strike, 24200);
    assert.ok(result.candles.length > 0, 'Should return candles');
    assert.ok(result.matching_candle, 'Should find matching candle');
  });
});
