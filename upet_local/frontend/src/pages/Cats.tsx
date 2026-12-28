import { useState } from 'react';
import { useServer } from '../api/hooks';
import type { Cat } from '../api/types';
import { CatDialog } from '../dialogs/CatDialog';
import { kg, plural, useDates } from '../lib/format';
import { Button, Card, Fact, Facts } from '../ui/basics';
import { Portrait } from '../ui/pictures';

export function Cats() {
  const { cats, unknown_week: unknown } = useServer();
  const [adding, setAdding] = useState(false);
  return (
    <>
      <div className="flex items-center justify-between gap-3"><h1>Cats</h1><Button variant="primary" onClick={() => setAdding(true)}>Add a cat</Button></div>
      {cats.length ? (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(18rem,100%),1fr))] gap-5">{cats.map((c) => <CatCard key={c.id} cat={c} />)}</div>
      ) : (
        <Card><p>The box tells cats apart by their weight. Add each cat with its current weight and visits are matched automatically.</p></Card>
      )}
      {unknown > 0 && (
        <p className="hint">{plural(unknown, 'visit')} in the last 7 days couldn’t be matched to a cat. <a className="link" href="#history">Assign them in the history</a></p>
      )}
      {adding && <CatDialog onClose={() => setAdding(false)} />}
    </>
  );
}

function CatCard({ cat }: { cat: Cat }) {
  const { when } = useDates();
  return (
    <Card>
      <div className="flex items-center gap-3"><Portrait cat={cat} /><h2 className="min-w-0 wrap-anywhere"><a href={`#cats/${cat.id}`} className="hover:underline">{cat.name}</a></h2></div>
      <Facts>
        <Fact name="Average weight" note="last 7 days">{cat.week_weight ? kg(cat.week_weight) : '–'}</Fact>
        <Fact name="Visits per day" note="last 7 days">{cat.week_visits ? (cat.week_visits / 7).toFixed(1) : '–'}</Fact>
      </Facts>
      <div className="flex items-center justify-between gap-3"><span className="note">{cat.last ? `Last visit: ${when(cat.last.ts)}` : 'No visits yet'}</span><a className="link" href={`#cats/${cat.id}`}>Charts</a></div>
    </Card>
  );
}
