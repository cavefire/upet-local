import { useState } from 'react';
import { api, links } from '../api/client';
import { useChangeBox, useSend, useServer } from '../api/hooks';
import type { Box, BoxConfig } from '../api/types';
import { ConfirmDialog } from '../dialogs/ConfirmDialog';
import { useOpenDialog } from '../dialogs/context';
import { useDates } from '../lib/format';
import { Actions, Button, Card, Fact, Facts, LinkButton } from '../ui/basics';
import { SavedInput, Setting, Switch } from '../ui/fields';
import { DataCard } from './DataCard';
import { HomeAssistantCard } from './HomeAssistantCard';

export function Settings({ box }: { box: Box }) {
  return (
    <>
      <h1>Settings</h1>
      {box.sync_pending && <p className="hint">{box.online ? 'Sending your changes to the box…' : 'The box is offline. It gets your changes when it reconnects.'}</p>}
      <CleaningCard box={box} />
      <BoxCard box={box} />
      <HomeAssistantCard />
      <OfficialCard />
      <DataCard />
      <DeviceCard box={box} />
    </>
  );
}

function CleaningCard({ box }: { box: Box }) {
  const change = useChangeBox(box), { schedule, clean_delay_min } = box.config;
  const addTime = () => change(({ schedule: used }) => {
    const hours = Array.from({ length: 24 }, (_, i) => `${String((i + 8) % 24).padStart(2, '0')}:00`);
    return { schedule: [...used, { on: true, time: hours.find((h) => !used.some((t) => t.time === h))! }] };
  });
  const editTime = (time: string, edit: Partial<BoxConfig['schedule'][number]>) =>
    change((c) => ({ schedule: c.schedule.map((t) => (t.time === time ? { ...t, ...edit } : t)) }));
  return (
    <Card title="Cleaning">
      <div className="divide-y divide-line">
        <Toggle box={box} name="auto_clean" title="Clean automatically" note="The box cleans itself after each visit." />
        <Setting title="Wait before cleaning" htmlFor="delay" note="Clumps need time to harden. The manufacturer recommends at least 10 minutes.">
          <span className="flex items-center gap-3"><SavedInput id="delay" type="number" min={1} max={60} className="w-24!" value={clean_delay_min} onSave={(v) => change(() => ({ clean_delay_min: Number(v) }))} />minutes</span>
        </Setting>
        <PeriodSetting box={box} name="quiet" title="Do not disturb" note="No automatic or scheduled cleaning in this period." />
        <Toggle box={box} name="shake_mode" title="Shake while cleaning" note="Sifts better with long or coarse litter." />
        <Setting title="Cleaning schedule" note="Cleans at these times every day."><Button disabled={schedule.length >= 10} onClick={addTime}>Add a time</Button></Setting>
        {schedule.map((t) => (
          <div key={t.time} className="flex items-center gap-3 py-4">
            <SavedInput type="time" className="w-32!" aria-label="Cleaning time" value={t.time} onSave={(time) => editTime(t.time, { time })} />
            <Button variant="quiet" className="mr-auto" aria-label={`Remove ${t.time}`} onClick={() => change((c) => ({ schedule: c.schedule.filter((x) => x.time !== t.time) }))}>Remove</Button>
            <Switch aria-label={`Clean at ${t.time}`} checked={t.on} onChange={(on) => editTime(t.time, { on })} />
          </div>
        ))}
      </div>
    </Card>
  );
}

function BoxCard({ box }: { box: Box }) {
  const change = useChangeBox(box), { timezone } = useServer(), here = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const setTimezone = useSend(() => api.setTimezone(here), 'Saved.');
  return (
    <Card title="Box">
      <div className="divide-y divide-line">
        <Toggle box={box} name="child_lock" title="Child lock" note="Turns off the buttons on the box." />
        <PeriodSetting box={box} name="light_off" title="Lights off" note="Keeps the lights on the box off in this period." />
        <Setting title="Waste bin lasts for" htmlFor="bin" note="After this many visits you’re reminded to empty it.">
          <span className="flex items-center gap-3"><SavedInput id="bin" type="number" min={1} max={500} className="w-24!" value={box.config.bin_capacity} onSave={(v) => change(() => ({ bin_capacity: Number(v) }))} />visits</span>
        </Setting>
        <Setting title="Name" htmlFor="name"><SavedInput id="name" maxLength={24} className="max-w-64" value={box.name} onSave={(name) => change(() => ({ name }))} /></Setting>
        <Setting title="Time zone" note={`${timezone ?? 'UTC'}. Used for schedules and quiet times.`}>
          {here !== timezone && <Button onClick={() => setTimezone.mutate()}>Use {here}</Button>}
        </Setting>
      </div>
    </Card>
  );
}

function OfficialCard() {
  const { archive } = useServer(), openDialog = useOpenDialog();
  return (
    <Card title="Official account">
      <p className="text-muted">Copies your cats, photos, history and settings from the manufacturer’s cloud. Do this before it shuts down.</p>
      <Actions>
        <Button onClick={() => openDialog('import')}>Import from the official app…</Button>
        {archive && <LinkButton href={links.archive} download>Download the original data</LinkButton>}
      </Actions>
    </Card>
  );
}

function DeviceCard({ box }: { box: Box }) {
  const { host, version } = useServer(), { when } = useDates(), openDialog = useOpenDialog();
  const [removing, setRemoving] = useState(false);
  const remove = useSend(() => api.removeBox(box.sn));
  return (
    <Card title="Device">
      <Facts>
        <Fact small name="Serial number">{box.sn}</Fact>
        <Fact small name="Firmware">{box.version || 'Shown after the first event'}</Fact>
        <Fact small name="Last contact">{box.last_seen ? when(box.last_seen) : 'Never'}</Fact>
        <Fact small name="Server address">{host || 'Not set'}</Fact>
        <Fact small name="App version">{version}</Fact>
      </Facts>
      {box.raw && (
        <details>
          <summary className="w-fit py-1.5 font-medium text-accent">Raw sensor values</summary>
          <dl className="grid max-h-85 grid-cols-[auto_1fr] gap-x-6 gap-y-1 overflow-auto text-sm tabular-nums">
            {Object.entries(box.raw).filter(([k]) => k !== 'timestamp').map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>)}
          </dl>
        </details>
      )}
      <Actions>
        <Button onClick={() => openDialog('pair')}>Pair again…</Button>
        {!box.online && <Button variant="danger" onClick={() => setRemoving(true)}>Remove this box…</Button>}
      </Actions>
      {removing && (
        <ConfirmDialog title="Remove this box?" yes="Remove box" onClose={() => setRemoving(false)} onYes={() => remove.mutateAsync().catch(() => undefined)}>
          Its settings are deleted. The visit history stays. The box shows up again if it reconnects.
        </ConfirmDialog>
      )}
    </Card>
  );
}

function Toggle({ box, name, title, note }: { box: Box; name: 'auto_clean' | 'shake_mode' | 'child_lock'; title: string; note: string }) {
  const change = useChangeBox(box);
  return <Setting title={title} note={note} htmlFor={name}><Switch id={name} checked={box.config[name]} onChange={(on) => change(() => ({ [name]: on }))} /></Setting>;
}

function PeriodSetting({ box, name, title, note }: { box: Box; name: 'quiet' | 'light_off'; title: string; note: string }) {
  const change = useChangeBox(box), period = box.config[name];
  const edit = (part: Partial<typeof period>) => change((c) => ({ [name]: { ...c[name], ...part } }));
  return (
    <Setting title={title} note={note} htmlFor={name}>
      <span className="order-3 flex w-full items-center gap-3 sm:order-none sm:w-auto">
        <SavedInput type="time" className="w-32!" aria-label={`${title}: start`} value={period.start} onSave={(start) => edit({ start })} />to
        <SavedInput type="time" className="w-32!" aria-label={`${title}: end`} value={period.end} onSave={(end) => edit({ end })} />
      </span>
      <Switch id={name} checked={period.on} onChange={(on) => edit({ on })} />
    </Setting>
  );
}
