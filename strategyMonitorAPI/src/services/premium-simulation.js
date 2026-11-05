// Retrospective execution assumptions only. Never feeds outcomes into inference.
const db = require('../config/db');
const {createHash}=require('node:crypto');
const MINUTE = 60000;
const day = t => new Date(Date.parse(t) + 330 * MINUTE).toISOString().slice(0, 10);
const round = n => Math.round(n * 100) / 100;
function riskSettings(value = {}) {
  const result = {mode:value.mode ?? 'amount',target:Number(value.target ?? 10),stop:Number(value.stop ?? 5)};
  if (!['amount','percent'].includes(result.mode) || !Number.isFinite(result.target) || !Number.isFinite(result.stop)
    || result.target <= 0 || result.stop <= 0 || (result.mode === 'percent' && result.stop >= 100))
    throw new Error('TP and SL must be positive finite numbers; percentage SL must be below 100%.');
  return result;
}
function charges(price, side, date) {
  const turnover = price * 65, brokerage = 20;
  const exchange = turnover * 0.000495; // User-supplied Dhan estimate, not a verified historical tariff.
  const sebi = turnover * 0.000001;
  const gst = .18 * (brokerage + exchange + sebi);
  const stamp = side === 'buy' ? turnover * .00003 : 0;
  const stt = side === 'sell' ? turnover * (date < '2026-04-01' ? .001 : .0015) : 0;
  return { brokerage, exchange, sebi, gst, stamp, stt, total: brokerage + exchange + sebi + gst + stamp + stt };
}
async function contract(signal) {
  const date = day(signal.timestamp), strike = Math.round(Number(signal.close) / 50) * 50;
  // Select expiry ONLY from the closed signal bar; no day-wide/future fallback.
  const found = await db.query(`SELECT DISTINCT expiry_date::text AS expiry_date FROM raw_option_candles
    WHERE underlying='NIFTY' AND symbol='NIFTY' AND exchange='NSE_FNO'
    AND expiry_flag='WEEK' AND expiry_code=1 AND is_muhurat IS NOT TRUE
    AND timestamp=$1 AND strike=$2 AND option_type=$3 AND expiry_date >= $4::date
    ORDER BY expiry_date LIMIT 1`, [signal.timestamp, strike, signal.ai_signal, date]);
  if (!found.rows.length) return { rows: [], strike, expiry: null };
  const expiry = found.rows[0].expiry_date;
  const result = await db.query(`SELECT timestamp,open::float,high::float,low::float,close::float,volume::float
    FROM raw_option_candles WHERE underlying='NIFTY' AND symbol='NIFTY' AND exchange='NSE_FNO'
    AND expiry_flag='WEEK' AND expiry_code=1 AND is_muhurat IS NOT TRUE
    AND expiry_date=$1::date AND strike=$2 AND option_type=$3
    AND timestamp >= $4 AND timestamp <= $5 ORDER BY timestamp,id`,
  [expiry, strike, signal.ai_signal, signal.as_of, `${date}T15:20:00+05:30`]);
  return { rows: result.rows, strike, expiry };
}
function exitTrade(rows, entryTime, ambiguity = 'stop_first', settings = {}) {
  const risk = riskSettings(settings);
  const first = rows[0], start = Date.parse(entryTime), date = day(entryTime);
  const deadline = Date.parse(`${date}T15:20:00+05:30`);
  const valid = b => b && ['open','high','low','close','volume'].every(k => Number.isFinite(b[k]))
    && b.low > 0 && b.high >= Math.max(b.open,b.close) && b.low <= Math.min(b.open,b.close) && b.volume > 0;
  if (!valid(first) || Date.parse(first.timestamp) !== start) return { missingEntry: true };
  const entry = first.open, targetAmount = risk.mode === 'percent' ? entry*risk.target/100 : risk.target;
  const stopAmount = risk.mode === 'percent' ? entry*risk.stop/100 : risk.stop;
  const target = entry + targetAmount, stop = Math.max(0, entry - stopAmount);
  for (let i=0; i<rows.length; i++) {
    const b = rows[i], time = Date.parse(b.timestamp);
    if (time !== start + i * MINUTE || !valid(b) || (rows[i+1] && Date.parse(rows[i+1].timestamp) === time))
      return { unresolved: true, entry, at: new Date(start+i*MINUTE).toISOString(), reason: 'MISSING_DUPLICATE_OR_INVALID_CONTRACT_BAR' };
    let price, reason, ambiguous = false;
    if (b.open <= stop) { price=b.open; reason='SL_GAP'; }
    else if (b.open >= target) { price=target; reason='TP'; }
    else if (time >= deadline) { price=b.open; reason='TIME_EXIT'; }
    else if (b.low <= stop && b.high >= target) {
      ambiguous=true; price=ambiguity === 'stop_first' ? stop : target; reason=ambiguity === 'stop_first' ? 'SL' : 'TP';
    } else if (b.low <= stop) { price=stop; reason='SL'; }
    else if (b.high >= target) { price=target; reason='TP'; }
    if (price !== undefined) return { entry, target_price:target, stop_price:stop, target_amount:targetAmount, stop_amount:entry-stop,
      exit:price, reason, ambiguous, exit_time:new Date(time).toISOString(), available_after:time+MINUTE };
  }
  return { unresolved:true, entry, reason:'CONTRACT_ENDS_BEFORE_EXIT', at:rows.at(-1).timestamp };
}
async function simulate(signals, range, { loadContract = contract, progress = () => {}, cancelled = () => false, settings = {} } = {}) {
  const risk = riskSettings(settings);
  if (!range || range.from_date < '2026-01-01' || range.to_date > '2026-12-31' || range.from_date > range.to_date)
    throw new Error('Premium simulation currently supports 2026 only (verified NIFTY lot size: 65).');
  const cache = new Map(), scenarios = [];
  for (const ambiguity of ['stop_first','target_first']) {
    let balance=50000, busyUntil=0, halted=null;
    const trades=[], skipped=[];
    for (let i=0; i<signals.length; i++) {
      if (cancelled()) throw new Error('Simulation cancelled');
      const s=signals[i], time=Date.parse(s.as_of), date=day(s.timestamp);
      if (date < range.from_date || date > range.to_date || time !== Date.parse(s.timestamp)+MINUTE
        || !['CALL','PUT'].includes(s.ai_signal)) throw new Error('Invalid replay signal timing');
      if (time < busyUntil) { skipped.push({ timestamp:s.timestamp,reason:'POSITION_OPEN' }); continue; }
      if (time >= Date.parse(`${date}T15:20:00+05:30`)) { skipped.push({timestamp:s.timestamp,reason:'ENTRY_AFTER_CUTOFF'});continue; }
      if (!cache.has(s.timestamp)) cache.set(s.timestamp, await loadContract(s));
      const data=cache.get(s.timestamp), result=exitTrade(data.rows, s.as_of, ambiguity, risk);
      if (result.missingEntry) { skipped.push({timestamp:s.timestamp,reason:'MISSING_ENTRY_QUOTE'});continue; }
      const buy=charges(result.entry,'buy',date);
      if (result.entry*65+buy.total > balance) { skipped.push({timestamp:s.timestamp,reason:'INSUFFICIENT_CASH'});continue; }
      if (result.unresolved) { halted={...result,signal:s,contract:{strike:data.strike,expiry:data.expiry}};break; }
      const sell=charges(result.exit,'sell',date), gross=(result.exit-result.entry)*65, fees=buy.total+sell.total;
      balance = round(balance + round(gross) - round(fees)); busyUntil=result.available_after;
      trades.push({signal_time:s.timestamp,entry_time:s.as_of,side:s.ai_signal,strike:data.strike,expiry:data.expiry,
        ...result, gross:round(gross),fees:round(fees),net:round(round(gross)-round(fees)),balance:round(balance),charges:{buy,sell}});
      progress({scenario:ambiguity,processed:i+1,total:signals.length});
    }
    const monthly=[];let rolling=50000;
    for (let m=Number(range.from_date.slice(5,7));m<=Number(range.to_date.slice(5,7));m++) {
      const month=`2026-${String(m).padStart(2,'0')}`, selected=trades.filter(t=>day(t.entry_time).startsWith(month));
      const gross=selected.reduce((a,t)=>a+t.gross,0),fees=selected.reduce((a,t)=>a+t.fees,0);
      const incomplete=halted && day(halted.signal.timestamp).slice(0,7)<=month;
      const opening=rolling;rolling+=gross-fees;
      monthly.push({month,trades:selected.length,tp:selected.filter(t=>t.reason==='TP').length,
        sl:selected.filter(t=>t.reason.startsWith('SL')).length,time_exits:selected.filter(t=>t.reason==='TIME_EXIT').length,
        ambiguous:selected.filter(t=>t.ambiguous).length,gross:round(gross),fees:round(fees),net:round(gross-fees),
        opening:incomplete?null:round(opening),closing:incomplete?null:round(rolling),incomplete:Boolean(incomplete)});
    }
    scenarios.push({ambiguity,status:halted?'incomplete':'complete',ending_balance:halted?null:round(balance),monthly,trades,skipped,halted});
  }
  return {range,signals:signals.length,signals_sha256:createHash('sha256').update(JSON.stringify(signals)).digest('hex'),
    simulator_sha256:createHash('sha256').update(require('node:fs').readFileSync(__filename)).digest('hex'),
    initial_capital:50000,lot_size:65,target:risk.target,stop:risk.stop,settings:risk,scenarios,
    assumptions:['Historical simulation; not a blind holdout or guaranteed return.',
      'ATM rounded to nearest 50 (ties upward); nearest weekly expiry observed at signal time; next-minute open entry.',
      'One long option lot at a time, cash funded; same strike and expiry throughout; 15:20 IST open time exit.',
      'No bid/ask or slippage model. OHLC fills assume immediate execution. Same-minute TP/SL order is unknown.',
      'Dhan estimate supplied by user: Rs20/order, exchange 0.0495% both sides, SEBI 0.0001%, GST18%, buy stamp0.003%. Historical tariff not verified; broker rounding/other levies may differ.',
      'Sell STT0.10% Jan-Mar2026,0.15% from Apr1; no buy STT. Lot65.',
      'Missing entry quotes skip signals; missing/invalid bars while holding halt accounting. Scenarios are assumptions, not guaranteed bounds.'],
    sources:['https://nsearchives.nseindia.com/content/circulars/FAOP70616.pdf','https://nsearchives.nseindia.com/content/circulars/FATAX73524.pdf','https://dhan.co/pricing/']};
}
module.exports={simulate,exitTrade,charges,riskSettings};
