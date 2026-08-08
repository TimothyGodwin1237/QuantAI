import { z } from 'zod';

export const historicalFetchSchema = z.object({
  symbol: z.string().min(1, 'Instrument symbol is required'),
  symboltoken: z.string().min(1, 'Symbol token is required'),
  exchange: z.enum(['NSE', 'NFO', 'BSE']),
  interval: z.string().min(1, 'Timeframe interval is required'),
  fromdate: z.string().min(1, 'From date is required'),
  todate: z.string().min(1, 'To date is required'),
});

export const databaseFilterSchema = z.object({
  symbol: z.string().optional(),
  interval: z.string().optional(),
  fromdate: z.string().optional(),
  todate: z.string().optional(),
  limit: z.number().min(1).max(50000).default(100),
});

export const formatterFilterSchema = z.object({
  symbol: z.string().optional(),
  interval: z.string().optional(),
  fromdate: z.string().optional(),
  todate: z.string().optional(),
  deleteType: z.enum(['SPECIFIC', 'INSTRUMENT', 'TIMEFRAME', 'DATES', 'ALL']),
});
