import { api } from '../api/client';
import { useSend, useServer } from '../api/hooks';
import type { BoxEvent } from '../api/types';
import { duration, kg, upperFirst, useDates } from '../lib/format';
import { Item } from '../ui/basics';
import { Portrait } from '../ui/pictures';

const JOBS: Record<string, string> = {
  auto: 'Cleaned automatically', schedule: 'Cleaned on schedule', manual: 'Cleaned on request', emptied: 'Litter emptied', flattened: 'Litter flattened',
};

/** withDay: for lists that aren't grouped by day. Otherwise the cat of a visit can be changed. */
export function EventLine({ event: e, withDay }: { event: BoxEvent; withDay?: boolean }) {
  const { cats } = useServer(), { when, clock } = useDates();
  const time = withDay ? upperFirst(when(e.ts)) : clock(e.ts);
  const assign = useSend((cat: number) => api.assignVisit(e.id, cat), 'Saved.');
  if (e.kind !== 'visit') {
    return <Item><span>{(e.job && JOBS[e.job]) || `Other box event, code ${e.event_type}`}<br /><span className="note tabular-nums">{time}</span></span></Item>;
  }
  const cat = cats.find((c) => c.id === e.cat_id);
  const facts = [e.weight && kg(e.weight), e.duration && duration(e.duration)].filter(Boolean).join(', ');
  return (
    <Item>
      <Portrait cat={cat} small />
      <span className="min-w-0 flex-1 wrap-anywhere">
        <strong>{cat?.name ?? 'Unknown cat'}</strong><br />
        <span className="note tabular-nums">{time}{facts && ` · ${facts}`}</span>
      </span>
      {!withDay && cats.length > 0 && (
        <select className={`input w-auto max-w-[50%] ${cat ? 'border-transparent text-muted hover:border-line' : ''}`} aria-label={`Cat for the visit at ${clock(e.ts)}`}
          value={assign.isPending ? assign.variables : cat?.id ?? 0} onChange={(ev) => assign.mutate(Number(ev.target.value))}>
          <option value={0}>{cat ? 'Not a known cat' : 'Which cat?'}</option>
          {cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      )}
    </Item>
  );
}
