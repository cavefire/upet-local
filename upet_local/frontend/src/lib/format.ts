// Dates in the box's time zone, weights and durations.
import { useServer } from '../api/hooks';

export const kg = (v: number) => `${v.toFixed(2)} kg`;
export const duration = (s: number) => (s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);
export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
export const upperFirst = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function average(list: number[]): number | null {
  return list.length ? list.reduce((a, b) => a + b, 0) / list.length : null;
}

export function dates(timeZone?: string) {
  const format = (ts: number, options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-GB', { timeZone, ...options }).format(ts);
  /** YYYY-MM-DD */
  const key = (ts: number) => new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(ts);
  const clock = (ts: number) => format(ts, { hour: '2-digit', minute: '2-digit' });
  const relative = (ts: number) => {
    const day = key(ts);
    return day === key(Date.now()) ? 'today' : day === key(Date.now() - 864e5) ? 'yesterday' : null;
  };
  return {
    key,
    clock,
    day: (ts: number) => upperFirst(relative(ts) ?? format(ts, { weekday: 'long', day: 'numeric', month: 'long' })),
    when: (ts: number) => `${relative(ts) ?? format(ts, { day: 'numeric', month: 'short' })}, ${clock(ts)}`,
    long: (ts: number) => format(ts, { day: 'numeric', month: 'long', year: 'numeric' }),
  };
}

export const useDates = () => dates(useServer().timezone ?? undefined);
