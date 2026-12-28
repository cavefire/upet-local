import { afterEach, expect, test, vi } from 'vitest';
import type { BoxEvent } from '../src/api/types';
import { byDay, byMonth } from '../src/lib/days';
import { dates } from '../src/lib/format';
import { ticks } from '../src/ui/chart';

afterEach(() => { vi.useRealTimers(); });

const visit = (time: string, weight: number): BoxEvent => ({ id: 1, ts: Date.parse(time), kind: 'visit', job: null, event_type: 3, cat_id: 1, weight, duration: 60 });

test('groups visits by day in the time zone of the box', () => {
  vi.setSystemTime('2026-03-31T10:00Z'); // two days after the clocks changed
  const rows = byDay([visit('2026-03-30T22:30Z', 4.4), visit('2026-03-30T08:00Z', 4.2), visit('2026-03-29T08:00Z', 0)], 4, dates('Europe/Berlin').key);
  expect(rows.map((r) => [r.label, r.visits, r.weight])).toEqual([['28 Mar', null, null], ['29 Mar', 1, null], ['30 Mar', 1, 4.2], ['31 Mar', 1, 4.4]]);
});

test('names months', () => {
  expect(byMonth([{ month: '2026-02', visits: 3, weight: 4, duration: null }])[0]!.label).toBe('Feb 26');
});

test.each([[0, 7], [3.9, 4.4], [0, 1], [0, 400]])('the axis covers %d to %d', (low, high) => {
  const marks = ticks(low, high);
  expect(marks[0]).toBeLessThanOrEqual(low);
  expect(marks.at(-1)).toBeGreaterThanOrEqual(high);
  expect(marks.length).toBeLessThanOrEqual(7);
});
