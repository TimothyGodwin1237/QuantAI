/**
 * Central Market Sessions Configuration
 * 
 * Defines standard regular trading session hours and specific Muhurat trading session schedules.
 * Note: Timings are interpreted in Indian Standard Time (IST, UTC+5:30).
 */

const REGULAR_SESSION_START = '09:15';
const REGULAR_SESSION_END = '15:30';

const MUHURAT_SESSIONS = [
  {
    date: '2020-11-14',
    start: '18:15',
    end: '19:15'
  },
  {
    date: '2021-11-04',
    start: '18:15',
    end: '19:15'
  },
  {
    date: '2022-10-24',
    start: '18:15',
    end: '19:15'
  },
  {
    date: '2023-11-12',
    start: '18:15',
    end: '19:15'
  },
  {
    date: '2024-11-01',
    start: '18:00',
    end: '19:00'
  },
  {
    date: '2025-10-21',
    start: '13:45',
    end: '14:45'
  }
];

module.exports = {
  REGULAR_SESSION_START,
  REGULAR_SESSION_END,
  MUHURAT_SESSIONS
};
