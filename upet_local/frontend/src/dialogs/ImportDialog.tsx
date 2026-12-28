import { useEffect, useState } from 'react';
import { api, links } from '../api/client';
import { queryClient, useServer } from '../api/hooks';
import type { FoundBox, FoundCat, ImportResult, ImportStatus } from '../api/types';
import { REGIONS, type Region, countries, likelyCountry, regionOf } from '../lib/countries';
import { kg, plural, useDates } from '../lib/format';
import { Button, Item, LinkButton, List } from '../ui/basics';
import { Dialog, DialogActions, FormDialog } from '../ui/dialog';
import { Check, EXACT, Field } from '../ui/fields';
import { DirectPage } from './DirectPage';
import { Steps } from './Steps';

type Found = Extract<ImportStatus, { stage: 'ready' }>;
type Stage = { name: 'form' | 'loading' } | { name: 'failed'; reason: string } | { name: 'found'; found: Found } | { name: 'done'; result: ImportResult };

export function ImportDialog({ onClose }: { onClose: () => void }) {
  const { embedded, cloud_simulated, import_possible } = useServer();
  const [stage, setStage] = useState<Stage>({ name: 'form' });
  // Closing the dialog stops the import and drops what was downloaded.
  const cancel = () => { onClose(); api.cancelImport().catch(() => {}); };
  if (!import_possible) return <NoKey onClose={onClose} />;
  if (embedded && !cloud_simulated) return <DirectPage dialog="import" title="Import from the official app" onClose={onClose} />;
  switch (stage.name) {
    case 'form': return <Account onClose={onClose} onStarted={() => setStage({ name: 'loading' })} />;
    case 'loading': return <Loading onClose={cancel} onFound={(found) => setStage({ name: 'found', found })} onFailed={(reason) => setStage({ name: 'failed', reason })} />;
    case 'found': return <Preview found={stage.found} onClose={cancel} onSaved={(result) => setStage({ name: 'done', result })} />;
    case 'done': return <Finished result={stage.result} onClose={onClose} />;
    case 'failed':
      return (
        <Dialog key="failed" title="The import didn’t work" onClose={onClose}>
          <p role="alert">{stage.reason}</p>
          <DialogActions><Button onClick={onClose}>Close</Button><Button variant="primary" onClick={() => setStage({ name: 'form' })}>Try again</Button></DialogActions>
        </Dialog>
      );
  }
}

function NoKey({ onClose }: { onClose: () => void }) {
  const { embedded } = useServer();
  return (
    <Dialog title="The import needs the app key" onClose={onClose}>
      <p>The manufacturer’s cloud only answers requests signed with the key of the official app. That key belongs to the manufacturer, so it isn’t part of this project.</p>
      <p>If you have it, enter it {embedded ? 'as “cloud_key” in this app’s configuration in Home Assistant' : 'as UPET_CLOUD_KEY in the .env file'} and restart. Everything else works without it.</p>
      <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
    </Dialog>
  );
}

function Account({ onStarted, onClose }: { onStarted: () => void; onClose: () => void }) {
  const { cloud_simulated: demo, web_tls_port: port } = useServer();
  const [country, setCountry] = useState(likelyCountry), [region, setRegion] = useState<Region>(() => regionOf(country));
  const unsafe = !demo && !isSecureContext, secure = `https://${location.hostname}:${port}`;
  const start = async (f: FormData) => {
    await api.startImport({ account: String(f.get('account')).trim(), password: f.get('password'), country, region });
    onStarted();
  };
  return (
    <FormDialog title="Import from the official app" submit="Sign in" disabled={unsafe} onSubmit={start} onClose={onClose}>
      {demo ? <p className="hint">This is a simulated account. Don’t enter your real password here.</p> : (
        <>
          <p>Sign in with the account you use in the official app. This only copies data. Nothing is changed or deleted there.</p>
          <p className="hint">The official app may ask you to sign in again afterwards. Close it during the import.</p>
        </>
      )}
      {unsafe && <p className="hint">This page isn’t encrypted, so don’t enter a password here. Open <a className="link" href={`${secure}/#import`}>{secure}</a> and accept the certificate warning.</p>}
      <Field label="Email address" name="account" required maxLength={200} defaultValue={demo ? 'demo@example.com' : ''} {...EXACT} />
      <Field label="Password" name="password" type="password" required maxLength={200} autoComplete="off" defaultValue={demo ? 'demo' : ''} note="Used once to sign in. This server doesn’t store it." />
      <label className="grid gap-1 font-medium">Country of the account
        <select className="input" required value={country} onChange={(e) => { setCountry(e.target.value); setRegion(regionOf(e.target.value)); }}>
          <option value="">Choose…</option>{countries().map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
        </select>
      </label>
      <label className="grid gap-1 font-medium">Region
        <select className="input" value={region} onChange={(e) => setRegion(e.target.value as Region)}>
          {Object.entries(REGIONS).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>
        <small className="note font-normal">Set by the country. Try another one if your account isn’t found.</small>
      </label>
    </FormDialog>
  );
}

function Loading({ onFound, onFailed, onClose }: { onFound: (found: Found) => void; onFailed: (reason: string) => void; onClose: () => void }) {
  const [text, setText] = useState('Signing in');
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>, failures = 0, stopped = false;
    const look = async () => {
      let status: ImportStatus | null = null;
      try {
        status = await api.importStatus();
        failures = 0;
      } catch (err) {
        if (++failures >= 5) status = { stage: 'error', text: (err as Error).message };
      }
      if (stopped) return;
      if (status?.stage === 'ready') onFound(status);
      else if (status?.stage === 'error') onFailed(status.text);
      else if (status?.stage === 'none') onFailed('The import was stopped.');
      else {
        if (status) setText(status.text + (status.count ? `: ${plural(status.count, 'entry', 'entries')} so far` : ''));
        timer = setTimeout(look, 500);
      }
    };
    void look();
    return () => { stopped = true; clearTimeout(timer); };
  }, []);
  return (
    <Dialog key="loading" title="Copying your data" onClose={onClose}>
      <p className="text-muted">Long histories can take a few minutes. Nothing is saved yet.</p>
      <Steps steps={{ now: text }} now="now" />
      <DialogActions><Button onClick={onClose}>Cancel</Button></DialogActions>
    </Dialog>
  );
}

function Preview({ found, onSaved, onClose }: { found: Found; onSaved: (result: ImportResult) => void; onClose: () => void }) {
  const { boxes, cats, missing } = found, inUse = boxes.some((b) => b.in_use);
  const save = async (f: FormData) => {
    const result = await api.applyImport(found.id, f.has('settings'));
    void queryClient.invalidateQueries();
    onSaved(result);
  };
  if (!boxes.length && !cats.length) {
    return (
      <Dialog key="nothing" title="Nothing found" onClose={onClose}>
        <p>This account has no cats and no litter box. Check the country and region.</p>
        <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
      </Dialog>
    );
  }
  return (
    <FormDialog key="found" title="Found in your account" submit="Import" onSubmit={save} onClose={onClose}>
      {cats.length > 0 && <div><h3>{plural(cats.length, 'cat')}</h3><List>{cats.map((c, i) => <CatFound key={i} cat={c} />)}</List></div>}
      {boxes.map((b) => <BoxFound key={b.sn} box={b} />)}
      {missing.length > 0 && <p className="hint">Not available: {missing.join(', ')}. The import works without it.</p>}
      {boxes.some((b) => b.settings) && (
        <Check name="settings" defaultChecked={!inUse} label="Also use the box settings from the official app"
          note={inUse ? 'Replaces the settings you have here, and the box gets them.' : 'Cleaning, schedule, quiet times, lights, child lock and waste bin.'} />
      )}
    </FormDialog>
  );
}

function CatFound({ cat }: { cat: FoundCat }) {
  const weight = cat.weight ? kg(cat.weight) : cat.known ? 'No weight in the account' : 'No weight in the account, so 4 kg is used. Please correct it after the import.';
  const totals = cat.totals.map((t) => `${t.count} by ${t.period}${t.first ? ` (from ${t.first})` : ''}`).join(', ');
  return (
    <Item>
      <span className="min-w-0 flex-1 wrap-anywhere"><strong>{cat.name}</strong><span className="note block">{weight}{cat.photo && ', with photo'}{totals && <><br />Statistics: {totals}</>}</span></span>
      <span className="note">{cat.known ? 'Already here' : 'New'}</span>
    </Item>
  );
}

function BoxFound({ box }: { box: FoundBox }) {
  const { long } = useDates();
  return <div><h3>{box.name}</h3><p className="note">{box.sn}</p><p>{plural(box.visits, 'visit')} and {plural(box.cleanings, 'cleaning')}{box.first && ` since ${long(box.first)}`}</p></div>;
}

function Finished({ result: r, onClose }: { result: ImportResult; onClose: () => void }) {
  return (
    <Dialog key="done" title="Import finished" onClose={onClose}>
      <p>
        Added {plural(r.cats, 'cat')}, {plural(r.visits, 'visit')} and {plural(r.cleanings, 'cleaning')}{r.other > 0 && `, plus ${plural(r.other, 'other event')}`}.
        {r.months > 0 && ` Monthly totals for ${plural(r.months, 'month')} are on the cat’s page.`}
        {r.known > 0 && ` ${plural(r.known, 'entry was', 'entries were')} already here.`}
      </p>
      {r.skipped_cats.length > 0 && <p className="hint">Only 10 cats fit, so these were left out: {r.skipped_cats.join(', ')}.</p>}
      <p>The original data is saved too, including details this app doesn’t show. Keep a copy somewhere safe.</p>
      <DialogActions><LinkButton href={links.archive} download>Download the original data</LinkButton><Button variant="primary" onClick={onClose}>Done</Button></DialogActions>
    </Dialog>
  );
}
