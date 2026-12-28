import { useState } from 'react';
import { useEvents, useServer } from '../api/hooks';
import { useDates } from '../lib/format';
import { Button, Card, Choice, List, PERIODS } from '../ui/basics';
import { EventLine } from './EventLine';

const PAGE_SIZE = 60;

export function History() {
  const { cats } = useServer(), dates = useDates();
  const [days, setDays] = useState(30), [kind, setKind] = useState('visit'), [cat, setCat] = useState('all'), [limit, setLimit] = useState(PAGE_SIZE);
  const events = useEvents(days).data;
  const list = events?.filter((e) => (kind === 'all' || e.kind === kind) && (cat === 'all' || (e.kind === 'visit' && e.cat_id === Number(cat)))) ?? [];
  const filter = <T,>(set: (value: T) => void) => (value: T) => { set(value); setLimit(PAGE_SIZE); };
  const setKindFilter = filter(setKind), setCatFilter = filter(setCat);
  return (
    <>
      <h1>History</h1>
      <div className="flex flex-wrap items-center gap-3">
        <select className="input w-auto" aria-label="Show" value={kind} onChange={(e) => setKindFilter(e.target.value)}>
          <option value="visit">Visits</option><option value="cleaned">Cleanings</option><option value="all">Everything</option>
        </select>
        <select className="input w-auto max-w-full" aria-label="Cat" value={cat} onChange={(e) => setCatFilter(e.target.value)}>
          <option value="all">All cats</option>{cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}<option value="0">Unknown cat</option>
        </select>
        <Choice label="Period" options={PERIODS} value={days} onChange={filter(setDays)} />
      </div>
      {[...Map.groupBy(list.slice(0, limit), (e) => dates.key(e.ts))].map(([day, group]) => (
        <Card key={day} title={dates.day(group[0]!.ts)}><List>{group.map((e) => <EventLine key={e.id} event={e} />)}</List></Card>
      ))}
      {events && !list.length && <Card><p className="text-muted">Nothing recorded for this selection.</p></Card>}
      {list.length > limit && <div><Button onClick={() => setLimit(limit + PAGE_SIZE)}>Show {Math.min(PAGE_SIZE, list.length - limit)} more of {list.length}</Button></div>}
    </>
  );
}
