import { useState } from 'react';
import { api } from '../api/client';
import { useEvents, useMonths, useSend } from '../api/hooks';
import type { BoxEvent, Cat } from '../api/types';
import { CatDialog } from '../dialogs/CatDialog';
import { ConfirmDialog } from '../dialogs/ConfirmDialog';
import { type Row, byDay, byMonth } from '../lib/days';
import { average, duration, kg, plural, useDates } from '../lib/format';
import { go } from '../lib/route';
import { Actions, Button, Card, Choice, Fact, Facts, PERIODS } from '../ui/basics';
import { Chart } from '../ui/chart';
import { Portrait, catColor } from '../ui/pictures';

export function CatPage({ cat }: { cat: Cat }) {
  const [days, setDays] = useState(30), dates = useDates();
  const events = useEvents(days, cat.id).data, months = byMonth(useMonths(cat.id).data ?? []);
  const visits = events?.filter((e) => e.kind === 'visit') ?? [];
  const rows = byDay(visits, days, dates.key);
  return (
    <>
      <Heading cat={cat} />
      <div><Choice label="Period" options={PERIODS} value={days} onChange={setDays} /></div>
      {events && (
        <>
          <Figures cat={cat} visits={visits} rows={rows} />
          <Charts cat={cat} period="day" rows={rows} />
        </>
      )}
      {months.length > 1 && (
        <>
          <div><h2>By month</h2><p className="note">Includes the totals from the official app.</p></div>
          <Charts cat={cat} period="month" rows={months} />
        </>
      )}
    </>
  );
}

function Heading({ cat }: { cat: Cat }) {
  const [open, setOpen] = useState<'edit' | 'remove' | null>(null), close = () => setOpen(null);
  const remove = useSend(() => api.removeCat(cat.id), `${cat.name} was removed.`);
  const age = cat.birthday ? Math.floor((Date.now() - Date.parse(cat.birthday)) / 31_557_600_000) : null;
  return (
    <>
      <p><a className="link" href="#cats">All cats</a></p>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <Portrait cat={cat} />
          <div className="min-w-0 wrap-anywhere"><h1>{cat.name}</h1><p className="text-muted">{age !== null && `${plural(age, 'year')} old, `}matched at about {kg(cat.weight)}</p></div>
        </div>
        <Actions><Button onClick={() => setOpen('edit')}>Edit</Button><Button variant="danger" onClick={() => setOpen('remove')}>Remove…</Button></Actions>
      </div>
      {cat.notes && <p className="whitespace-pre-wrap">{cat.notes}</p>}
      {open === 'edit' && <CatDialog cat={cat} onClose={close} />}
      {open === 'remove' && (
        <ConfirmDialog title={`Remove ${cat.name}?`} yes="Remove" onClose={close} onYes={() => remove.mutateAsync().then(() => go('cats'), () => undefined)}>
          Past visits stay in the history but are no longer matched to this cat. This can’t be undone.
        </ConfirmDialog>
      )}
    </>
  );
}

function Figures({ cat, visits, rows }: { cat: Cat; visits: BoxEvent[]; rows: Row[] }) {
  const { when } = useDates();
  const weights = rows.flatMap((r) => r.weight ?? []), counts = rows.flatMap((r) => r.visits ?? []);
  const change = weights.length > 1 ? weights.at(-1)! - weights[0]! : null, time = average(visits.map((e) => e.duration));
  return (
    <Card>
      <Facts>
        <Fact name="Latest weight" note={cat.last ? when(cat.last.ts) : ''}>{cat.last?.weight ? kg(cat.last.weight) : '–'}</Fact>
        <Fact name="Weight change" note="first to last day shown">{change === null ? '–' : `${change > 0 ? '+' : change < 0 ? '−' : ''}${kg(Math.abs(change))}`}</Fact>
        <Fact name="Visits per day" note={`${plural(visits.length, 'visit')} in total`}>{average(counts)?.toFixed(1) ?? '–'}</Fact>
        <Fact name="Time per visit" note="average">{time === null ? '–' : duration(time)}</Fact>
      </Facts>
    </Card>
  );
}

function Charts({ cat, period, rows }: { cat: Cat; period: 'day' | 'month'; rows: Row[] }) {
  const common = { color: catColor(cat), unit: `${period}s` as const };
  const points = (value: (r: Row) => number | null) => rows.map((r) => ({ label: r.label, value: value(r) }));
  const title = (text: string, note: string) => <>{text} <span className="note font-normal">{note}</span></>;
  const average = period === 'day' ? 'daily average' : 'monthly average';
  return (
    <>
      <Card title={title('Weight', `kg, ${average}`)}><Chart {...common} type="line" format={kg} name={`Weight of ${cat.name} by ${period}`} points={points((r) => r.weight)} /></Card>
      <div className="grid gap-5 md:grid-cols-2">
        <Card title={`Visits per ${period}`}><Chart {...common} type="bar" whole format={(v) => plural(v, 'visit')} name={`Visits per ${period} of ${cat.name}`} points={points((r) => r.visits)} /></Card>
        <Card title={title('Time per visit', `minutes, ${average}`)}><Chart {...common} type="line" format={(v) => duration(v * 60)} name={`Time per visit of ${cat.name} by ${period}`} points={points((r) => r.duration && r.duration / 60)} /></Card>
      </div>
      <Numbers period={period} rows={rows.filter((r) => r.visits !== null).toReversed()} />
    </>
  );
}

function Numbers({ period, rows }: { period: 'day' | 'month'; rows: Row[] }) {
  const cell = 'border-b border-line py-1.5 pr-3.5 text-left whitespace-nowrap';
  return (
    <details>
      <summary className="w-fit py-1.5 font-medium text-accent">Show the {period === 'day' ? 'numbers' : 'months'} as a table</summary>
      <div className="max-h-85 overflow-auto">
        <table className="w-full text-sm tabular-nums">
          <thead className="text-muted"><tr>{[period === 'day' ? 'Day' : 'Month', 'Visits', 'Weight', 'Time per visit'].map((h) => <th key={h} className={`${cell} font-medium`}>{h}</th>)}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label}><td className={cell}>{r.label}</td><td className={cell}>{r.visits}</td><td className={cell}>{r.weight ? kg(r.weight) : '–'}</td><td className={cell}>{r.duration ? duration(r.duration) : '–'}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
