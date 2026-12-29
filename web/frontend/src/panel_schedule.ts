// Display polling only; these values must never change execution freshness,
// network read schedules, trade admission, or wallet balance safety checks.
export const PANEL_REFRESH = {
 dashboard: 180_000,
 prices: 60_000,
 balances: 1_800_000,
 trades: 3_600_000,
 logs: 300_000,
 connections: 60_000,
 system: 3_600_000,
 updates: 3_600_000,
} as const;
export const LOG_LIMIT = 20;
