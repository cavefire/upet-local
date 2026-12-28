import { useState } from 'react';
import { api } from '../api/client';
import { useSend } from '../api/hooks';
import type { Box, Job } from '../api/types';
import { useOpenDialog } from '../dialogs/context';
import { ConfirmDialog } from '../dialogs/ConfirmDialog';
import { useDates } from '../lib/format';
import { Actions, Button } from '../ui/basics';
import { BoxPicture } from '../ui/pictures';

const JOBS: Record<string, string> = { clean: 'Cleaning', flatten: 'Flattening the litter', empty: 'Emptying the litter', reset: 'Returning to the start position' };

export function headline(b: Box, when: (ts: number) => string): [title: string, text: string] {
  if (!b.online) return ['Offline', b.last_seen ? `Last contact: ${when(b.last_seen)}. Check that the box has power and Wi-Fi.` : 'This box hasn’t connected to this server yet.'];
  if (!b.state || !b.mode) return ['Connecting…', 'Waiting for the first status from the box.'];
  if (b.mode !== 'idle') {
    const job = JOBS[b.mode] ?? 'Working';
    if (b.state === 'paused') return [`${job}: paused`, b.blocker ?? 'You can continue now.'];
    if (b.state === 'blocked') return [`${job}: blocked`, 'Something stops the drum from turning.'];
    return [`${job}…`, 'This takes a minute or two.'];
  }
  if (b.cat_inside) return ['Cat inside', 'Cleaning has to wait until the cat has left.'];
  if (b.problems.length) return ['Needs attention', ''];
  if (b.cat_near) return ['Cat nearby', 'Cleaning has to wait until the cat has moved away.'];
  return ['Ready', b.last_cleaned ? `Last cleaned: ${when(b.last_cleaned)}` : 'No cleaning recorded yet.'];
}

export function StatusCard({ box }: { box: Box }) {
  const { when } = useDates();
  const [title, text] = headline(box, when);
  return (
    <section className="grid items-center gap-x-7 gap-y-4 rounded-2xl border border-line bg-surface p-5 sm:grid-cols-[13rem_1fr]">
      <BoxPicture box={box} />
      <div className="grid gap-3.5">
        <div role="status"><h1>{title}</h1>{text && <p className="text-muted">{text}</p>}</div>
        {box.problems.map((p) => <p key={p} className="problem">{p}</p>)}
        <Actions><Controls box={box} /></Actions>
      </div>
    </section>
  );
}

function Controls({ box }: { box: Box }) {
  const openDialog = useOpenDialog();
  const [emptying, setEmptying] = useState(false);
  // Pausing never waits for another command.
  const pause = useSend((job: Job) => api.operate(box.sn, job, 'pause'));
  const job = useSend(({ action, step = 'start' }: { action: Job; step?: string }) => api.operate(box.sn, action, step, action === 'empty' && step === 'start'));
  const off = !box.online || !!box.blocker || job.isPending;
  if (!box.last_seen) return <Button variant="primary" onClick={() => openDialog('pair')}>Pair the box</Button>;
  if (box.mode && box.mode !== 'idle') {
    if (box.mode === 'reset' || box.mode === 'unknown') return null;
    const action = box.mode;
    return box.state === 'running'
      ? <Button variant="primary" disabled={pause.isPending} onClick={() => pause.mutate(action)}>Pause</Button>
      : <Button variant="primary" disabled={off} onClick={() => job.mutate({ action, step: 'resume' })}>Continue</Button>;
  }
  return (
    <>
      <Button variant="primary" disabled={off} onClick={() => job.mutate({ action: 'clean' })}>Clean now</Button>
      <Button disabled={off} onClick={() => job.mutate({ action: 'flatten' })}>Flatten litter</Button>
      <Button variant="danger" disabled={off} onClick={() => setEmptying(true)}>Empty litter…</Button>
      {emptying && (
        <ConfirmDialog title="Empty all the litter?" yes="Empty litter" onClose={() => setEmptying(false)} onYes={() => job.mutateAsync({ action: 'empty' }).catch(() => undefined)}>
          The box turns out all of its litter, not just the clumps. Make sure the waste bin has room and no cat is nearby.
        </ConfirmDialog>
      )}
    </>
  );
}
