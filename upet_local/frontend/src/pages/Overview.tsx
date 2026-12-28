import { useState } from 'react';
import { api } from '../api/client';
import { useEvents, useSend, useServer } from '../api/hooks';
import type { Box } from '../api/types';
import { CatDialog } from '../dialogs/CatDialog';
import { plural, useDates } from '../lib/format';
import { Actions, Button, Card, Item, List } from '../ui/basics';
import { Portrait } from '../ui/pictures';
import { EventLine } from './EventLine';
import { StatusCard } from './StatusCard';

export function Overview({ box }: { box: Box }) {
  const { simulated } = useServer();
  const recent = useEvents(2).data?.filter((e) => e.kind !== 'other').slice(0, 6);
  return (
    <div className="grid items-start gap-5 md:grid-cols-[1.65fr_1fr]">
      <div className="grid min-w-0 gap-5">
        <StatusCard box={box} />
        {simulated && <DemoCard />}
        <Card title="Latest activity" aside={<a className="link" href="#history">All history</a>}>
          {recent?.length ? <List>{recent.map((e) => <EventLine key={e.id} event={e} withDay />)}</List> : recent && <p className="text-muted">Visits and cleanings show up here.</p>}
        </Card>
      </div>
      <div className="grid min-w-0 gap-5">
        <CatsToday />
        <BinCard box={box} />
      </div>
    </div>
  );
}

function CatsToday() {
  const { cats } = useServer(), { when } = useDates();
  const [adding, setAdding] = useState(false);
  return (
    <Card title="Cats today" aside={<a className="link" href="#cats">Details</a>}>
      {cats.length ? (
        <List>
          {cats.map((c) => (
            <Item key={c.id}>
              <Portrait cat={c} />
              <span className="min-w-0 flex-1 wrap-anywhere">
                <a href={`#cats/${c.id}`} className="font-bold hover:underline">{c.name}</a><br />
                <span className="note">{c.last ? `Last visit: ${when(c.last.ts)}` : 'No visits yet'}</span>
              </span>
              <span>{plural(c.today, 'visit')}</span>
            </Item>
          ))}
        </List>
      ) : (
        <>
          <p className="text-muted">Add your cats so the box can tell them apart by weight.</p>
          <div><Button onClick={() => setAdding(true)}>Add a cat</Button></div>
        </>
      )}
      {adding && <CatDialog onClose={() => setAdding(false)} />}
    </Card>
  );
}

function BinCard({ box }: { box: Box }) {
  const { when } = useDates(), { count, capacity, since } = box.bin;
  const emptied = useSend(() => api.binEmptied(box.sn), 'The count starts again at zero.');
  const full = count >= capacity;
  return (
    <Card title="Waste bin" aside={<span className="tabular-nums">{count} of {capacity} visits</span>}>
      <div className="h-2.5 overflow-hidden rounded-full bg-sunken">
        <div className={`h-full rounded-full ${full ? 'bg-bad' : 'bg-accent'}`} style={{ width: `${Math.min(1, count / capacity) * 100}%` }} />
      </div>
      <p className="note">{full ? 'Time to empty the waste bin.' : `Estimated from the visits since ${when(since)}.`}</p>
      <div><Button disabled={emptied.isPending} onClick={() => emptied.mutate()}>I emptied the bin</Button></div>
    </Card>
  );
}

function DemoCard() {
  const { cats } = useServer();
  const send = useSend(({ action, cat }: { action: string; cat?: string }) => api.simulate(action, cat));
  return (
    <Card title="Try it out">
      <p className="note">These buttons act on the simulated box.</p>
      <Actions>
        <Button onClick={() => send.mutate({ action: 'visit' })}>A cat visits</Button>
        <Button onClick={() => send.mutate({ action: 'visit', cat: 'unknown' })}>An unknown cat visits</Button>
        <Button onClick={() => send.mutate({ action: 'cover' })}>Open or close the cover</Button>
        <Button onClick={() => send.mutate({ action: 'stuck' })}>Jam or free the drum</Button>
        {cats.length > 0 && <Button onClick={() => send.mutate({ action: 'history' })}>Add 30 days of history</Button>}
      </Actions>
    </Card>
  );
}
