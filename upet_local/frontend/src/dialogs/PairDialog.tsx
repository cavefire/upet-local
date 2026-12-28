import { useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import { queryClient, useServer } from '../api/hooks';
import { type Link, PairingError, type Step, type Wifi, checkWifi, connectBluetooth, pairBox, simulatedLink } from '../lib/pairing';
import { Button } from '../ui/basics';
import { Dialog, DialogActions, FormDialog } from '../ui/dialog';
import { Check, EXACT, Field } from '../ui/fields';
import { DirectPage } from './DirectPage';
import { Steps } from './Steps';

type Settings = Wifi & { url: string; ownerId: number };
type Stage = { name: 'form' | 'search' | 'done' } | { name: 'running'; step: Step | 'online' } | { name: 'failed'; reason: string };

const STEPS: Record<Step | 'online', string> = {
  wifi: 'Box joins the Wi-Fi and finds this server', bind: 'Box registers here', confirm: 'Box saves the pairing', online: 'Box comes online',
};
const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));

/** Until the box has signed in again and answered. since: server time before the pairing. */
async function comesOnline(sn: string, since: number) {
  for (let i = 0; i < 60; i++) {
    const state = await api.state().catch(() => null);
    if (state?.boxes.some((b) => b.sn === sn && b.online && b.login_at > since && b.last_seen > b.login_at)) return;
    await wait(1000);
  }
  throw new PairingError('The box saved the pairing but hasn’t come online. Check that port 21000 on the server is reachable, then unplug the box and plug it back in.');
}

export function PairDialog({ onClose }: { onClose: () => void }) {
  const { embedded } = useServer();
  return embedded ? <DirectPage dialog="pair" title="Pair the box" onClose={onClose} /> : <Pairing onClose={onClose} />;
}

function Pairing({ onClose }: { onClose: () => void }) {
  const { simulated } = useServer();
  const [stage, setStage] = useState<Stage>({ name: 'form' }), [settings, setSettings] = useState<Settings>();
  const open = useRef(true); // closing the dialog ends the attempt
  useEffect(() => { open.current = true; return () => { open.current = false; }; }, []);

  const pair = async (link: Link) => {
    try {
      setStage({ name: 'running', step: 'wifi' });
      const { now } = await api.state();
      const sn = await pairBox(link, settings!, (step) => setStage({ name: 'running', step }));
      setStage({ name: 'running', step: 'online' });
      await comesOnline(sn, now);
      setStage({ name: 'done' });
    } catch (err) {
      setStage({ name: 'failed', reason: (err as Error).message });
    } finally {
      link.close();
      void queryClient.invalidateQueries();
    }
  };
  const search = async () => {
    let link: Link;
    try {
      link = simulated ? simulatedLink : await connectBluetooth();
    } catch (err) {
      throw new Error((err as Error).name === 'NotFoundError' ? 'No box was selected.' : `The Bluetooth connection failed: ${(err as Error).message}`, { cause: err });
    }
    if (open.current) void pair(link);
    else link.close();
  };

  switch (stage.name) {
    case 'form':
      return <WifiForm onClose={onClose} onReady={(s) => { setSettings(s); setStage({ name: 'search' }); }} />;
    case 'search':
      return (
        <FormDialog key="search" title="Put the box in pairing mode" submit={simulated ? 'Pair the simulated box' : 'Search for the box'} onSubmit={search} onClose={onClose}>
          <p>{simulated ? 'The simulated box is always ready to pair.' : 'Hold the clean button on the box for 3 seconds until the light flashes blue. Then search and pick the entry that starts with FAE.'}</p>
        </FormDialog>
      );
    case 'running':
      return (
        <Dialog key="running" title="Pairing" locked onClose={onClose}>
          <p className="text-muted">Keep this page open and stay close to the box. This can take a minute.</p>
          <Steps steps={STEPS} now={stage.step} />
        </Dialog>
      );
    case 'done':
      return (
        <Dialog key="done" title="The box is paired" onClose={onClose}>
          <p>It now works with this server only. Next, add your cats so visits can be matched.</p>
          <DialogActions><Button variant="primary" onClick={onClose}>Done</Button></DialogActions>
        </Dialog>
      );
    case 'failed':
      return (
        <Dialog key="failed" title="Pairing didn’t finish" onClose={onClose}>
          <p role="alert">{stage.reason}</p>
          <DialogActions><Button onClick={onClose}>Close</Button><Button variant="primary" onClick={() => setStage({ name: 'search' })}>Try again</Button></DialogActions>
        </Dialog>
      );
  }
}

function WifiForm({ onReady, onClose }: { onReady: (settings: Settings) => void; onClose: () => void }) {
  const { simulated, host, web_tls_port: port } = useServer();
  const [unreachable, setUnreachable] = useState(false);
  const secure = `https://${location.hostname}:${port}`;
  const local = /^(10|172|192)\.[\d.]+$/.test(location.hostname) ? location.hostname : '';
  const check = async (f: FormData) => {
    const wifi = { ssid: String(f.get('ssid')), password: String(f.get('password')) }, wrong = checkWifi(wifi);
    if (wrong) throw new Error(wrong);
    try {
      const { url, owner_id: ownerId } = await api.startPairing(String(f.get('host')).trim(), f.has('skip'));
      onReady({ ...wifi, url, ownerId });
    } catch (err) {
      setUnreachable(/answers at/.test((err as Error).message));
      throw err;
    }
  };
  return (
    <FormDialog title="Pair the box" submit="Continue" busyText="Checking the address…" disabled={!simulated && !navigator.bluetooth} onSubmit={check} onClose={onClose}>
      {!simulated && !navigator.bluetooth && (
        <p className="hint">
          {isSecureContext
            ? 'This browser can’t use Bluetooth. Open this page in Chrome or Edge on a Mac, Windows PC or Android phone. iPhones, Safari and Firefox don’t support it.'
            : <>Browsers allow Bluetooth only on secure pages. Open <a className="link" href={`${secure}/#pair`}>{secure}</a> and accept the certificate warning. The certificate was made by this server, so your browser doesn’t know it.</>}
        </p>
      )}
      <p className="hint">After pairing, the box no longer works with the manufacturer’s app until you pair it there again.</p>
      <Field label="Wi-Fi name" name="ssid" required maxLength={32} note="The box only works with 2.4 GHz Wi-Fi." {...EXACT} />
      <Field label="Wi-Fi password" name="password" type="password" maxLength={63} autoComplete="off"
        note={simulated ? 'Enter anything here. The simulated box accepts every password.' : 'Goes straight to the box over Bluetooth. This server doesn’t see or store it.'} />
      <Field label="IP address of this server" name="host" required inputMode="decimal" placeholder="192.168.1.20" defaultValue={host || local}
        note="The address in your home network of the computer this server runs on. It should never change, so reserve it in your router." />
      {unreachable && <Check name="skip" label="Continue without this check" />}
    </FormDialog>
  );
}
