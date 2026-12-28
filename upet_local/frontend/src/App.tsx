import { type ReactNode, useEffect, useRef, useState } from 'react';
import { api } from './api/client';
import { ServerContext, queryClient, useLiveUpdates, useStateQuery } from './api/hooks';
import type { Box, ServerState } from './api/types';
import { ImportDialog } from './dialogs/ImportDialog';
import { PairDialog } from './dialogs/PairDialog';
import { type AppDialog, DialogContext, useOpenDialog } from './dialogs/context';
import { PAGES, type Page, go, useRoute } from './lib/route';
import { CatPage } from './pages/CatPage';
import { Cats } from './pages/Cats';
import { History } from './pages/History';
import { Overview } from './pages/Overview';
import { Settings } from './pages/Settings';
import { Actions, Button, Card, Dot } from './ui/basics';
import { BoxPicture } from './ui/pictures';
import { Toaster } from './ui/toast';

export function App() {
  const live = useLiveUpdates(), { data: state, error } = useStateQuery(live), route = useRoute();
  const [dialog, setDialog] = useState<AppDialog | null>(null), close = () => setDialog(null);

  useEffect(() => { // an address such as #pair
    if (!route.dialog) return;
    setDialog(route.dialog);
    go('overview');
  }, [route.dialog]);
  useEffect(() => { // the first visit
    if (state && !state.timezone) {
      void api.setTimezone(Intl.DateTimeFormat().resolvedOptions().timeZone).then(() => queryClient.invalidateQueries()).catch(() => {});
    }
  }, [state]);

  if (!state) {
    return <Main>{error ? <Card title={error.message}><p className="text-muted">Trying again automatically.</p></Card> : <p className="text-muted">Loading…</p>}</Main>;
  }
  const box = state.boxes[0], reachable = live && !error;
  return (
    <ServerContext value={state}>
      <DialogContext value={setDialog}>
        <Header box={box} page={route.page} live={reachable} />
        {state.simulated && <p className="bg-accent-soft px-5 py-2 text-center text-sm">Demo with a simulated box. No real device is connected.</p>}
        <Main page={`${route.page}/${route.id ?? ''}`}>
          {reachable && !state.mqtt_connected && <p className="problem">The MQTT server isn’t running, so the box can’t be controlled right now.</p>}
          {box ? <PageContent page={route.page} id={route.id} box={box} state={state} /> : <Welcome />}
        </Main>
        {dialog === 'pair' && <PairDialog onClose={close} />}
        {dialog === 'import' && <ImportDialog onClose={close} />}
        <Toaster />
      </DialogContext>
    </ServerContext>
  );
}

function PageContent({ page, id, box, state }: { page: Page; id?: number; box: Box; state: ServerState }) {
  const cat = page === 'cats' && id ? state.cats.find((c) => c.id === id) : undefined;
  switch (page) {
    case 'overview': return <Overview box={box} />;
    case 'cats': return cat ? <CatPage key={cat.id} cat={cat} /> : <Cats />;
    case 'history': return <History />;
    case 'settings': return <Settings box={box} />;
  }
}

function Header({ box, page, live }: { box?: Box; page: Page; live: boolean }) {
  const name = box?.name ?? 'Litter box';
  useEffect(() => { document.title = `${name} · ${PAGES[page]}`; }, [name, page]);
  const status = !live ? 'Server unreachable' : !box ? '' : box.online ? 'Online' : 'Offline';
  return (
    <header className="border-b border-line bg-surface">
      <div className="mx-auto flex max-w-270 flex-wrap items-center gap-x-6 px-4 pt-2.5 sm:min-h-16 sm:px-5 sm:pt-0">
        <a href="#overview" className="flex min-w-0 items-center gap-2.5 font-semibold"><img src="./icon.svg" alt="" width="28" height="28" /><span className="max-w-40 truncate sm:max-w-56">{name}</span></a>
        {box && (
          <nav aria-label="Main" className="order-3 -mx-2 flex basis-full gap-1 overflow-x-auto py-2 sm:order-none sm:mx-0 sm:flex-1 sm:basis-auto">
            {Object.entries(PAGES).map(([key, text]) => (
              <a key={key} href={`#${key}`} aria-current={key === page ? 'page' : undefined}
                className="rounded-lg px-3 py-2 font-medium text-muted hover:bg-sunken hover:text-ink aria-[current]:bg-accent-soft aria-[current]:text-accent">{text}</a>
            ))}
          </nav>
        )}
        <span role="status" className="ml-auto flex items-center gap-2 text-sm whitespace-nowrap">{status && <Dot on={status === 'Online'} />}{status}</span>
      </div>
    </header>
  );
}

/** page: scrolls up and moves the focus when it changes. */
function Main({ page, children }: { page?: string; children: ReactNode }) {
  const ref = useRef<HTMLElement>(null), previous = useRef(page);
  useEffect(() => {
    if (previous.current !== page && previous.current !== undefined) {
      scrollTo(0, 0);
      ref.current?.focus({ preventScroll: true });
    }
    previous.current = page;
  }, [page]);
  return <main ref={ref} tabIndex={-1} className="mx-auto grid max-w-270 gap-5 px-4 pt-6 pb-16 *:min-w-0 focus:outline-none sm:px-5">{children}</main>;
}

function Welcome() {
  const openDialog = useOpenDialog();
  return (
    <section className="grid items-center gap-7 rounded-2xl border border-line bg-surface p-5 sm:grid-cols-[13rem_1fr]">
      <BoxPicture />
      <div className="grid gap-3.5">
        <h1>Connect your litter box</h1>
        <p>Pairing tells the box to use this server instead of the manufacturer’s cloud. You need a computer or Android phone with Bluetooth next to the box, and your Wi-Fi password.</p>
        <Actions><Button variant="primary" onClick={() => openDialog('pair')}>Pair the box</Button><Button onClick={() => openDialog('import')}>Import from the official app</Button></Actions>
      </div>
    </section>
  );
}
