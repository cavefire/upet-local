// Rows for the charts and tables of a cat.
import type { BoxEvent, Month } from '../api/types';
import { average } from './format';

/** visits is null for days before the first visit. */
export interface Row { label: string; visits: number | null; weight: number | null; duration: number | null }

const label = (date: number, options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', ...options }).format(date);

/** One row for each of the last days, oldest first. visits: newest first. key: the day of a time as YYYY-MM-DD. */
export function byDay(visits: BoxEvent[], count: number, key: (ts: number) => string): Row[] {
  const groups = Map.groupBy(visits, (e) => key(e.ts));
  const oldest = visits.at(-1);
  const first = oldest && key(oldest.ts);
  const today = Date.parse(`${key(Date.now())}T00:00Z`);
  return Array.from({ length: count }, (_, i) => {
    const date = today - (count - 1 - i) * 864e5;
    const day = new Date(date).toISOString().slice(0, 10);
    const list = groups.get(day) ?? [];
    return {
      label: label(date, { day: 'numeric', month: 'short' }),
      visits: first && day >= first ? list.length : null,
      weight: average(list.map((e) => e.weight).filter(Boolean)),
      duration: average(list.map((e) => e.duration).filter(Boolean)),
    };
  });
}

export const byMonth = (months: Month[]): Row[] =>
  months.slice(-36).map((m) => ({ ...m, label: label(Date.parse(`${m.month}-01T00:00Z`), { month: 'short', year: '2-digit' }) }));
