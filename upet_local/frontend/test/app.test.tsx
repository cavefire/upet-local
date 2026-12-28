import { QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, test, vi } from 'vitest';
import { App } from '../src/App';
import { queryClient } from '../src/api/hooks';
import type { Box, ServerState } from '../src/api/types';

const box: Box = {
  sn: 'FAE001UBT2C0FFEEX', name: 'Bathroom', version: '1', online: true, last_seen: 1, login_at: 1, mode: 'idle', state: 'idle', cat_inside: false, cat_near: false,
  blocker: null, problems: [], raw: null, sync_pending: false, bin: { count: 3, capacity: 30, since: 1 }, last_cleaned: null,
  config: { auto_clean: true, clean_delay_min: 10, child_lock: false, shake_mode: false, bin_capacity: 30, schedule: [{ on: true, time: '08:00' }],
    quiet: { on: false, start: '22:00', end: '07:00' }, light_off: { on: false, start: '22:00', end: '07:00' } },
};
const mia = { id: 1, name: 'Mia', weight: 4.2, follow: true, birthday: '', notes: '', color: 0, photo: false, last: null, today: 2, week_visits: 7, week_weight: 4.1 };

let state: ServerState, sent: [string, string, unknown][], refuse: string | null, stream: { onmessage?: () => void };

beforeEach(() => {
  queryClient.clear();
  location.hash = '';
  sent = [];
  refuse = null;
  state = { version: '1', boxes: [box], cats: [mia], unknown_week: 0, homeassistant_connected: false, mqtt_connected: true, now: 1, timezone: 'UTC', archive: false,
    simulated: false, cloud_simulated: false, import_possible: true, embedded: false, web_tls_port: 8444, host: '192.168.1.20' };
  vi.stubGlobal('EventSource', class { static CLOSED = 2; onmessage?: () => void; constructor() { stream = this; } close() {} });
  vi.stubGlobal('fetch', async (path: string, { method, body }: { method: string; body?: string }) => {
    if (method !== 'GET') {
      sent.push([method, path, body && JSON.parse(body)]);
      return refuse ? Response.json({ error: refuse }, { status: 409 }) : Response.json({ ok: true });
    }
    if (path === 'api/state') return Response.json(state);
    if (path === 'api/homeassistant') return Response.json({ host: '192.168.1.20', port: 8443, key: 'secret-key' });
    return Response.json({ events: [], months: [] });
  });
});

async function open(page = 'overview') {
  location.hash = page;
  render(<QueryClientProvider client={queryClient}><App /></QueryClientProvider>);
  act(() => stream.onmessage?.());
  await screen.findByRole('navigation');
  return userEvent.setup();
}

test('shows the state and cleans on request', async () => {
  const user = await open();
  expect(screen.getByRole('heading', { name: 'Ready' })).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Clean now' }));
  expect(sent).toEqual([['POST', `api/boxes/${box.sn}/action`, { action: 'clean', step: 'start', confirm: false }]]);
});

test('emptying needs a second yes', async () => {
  const user = await open();
  await user.click(screen.getByRole('button', { name: 'Empty litter…' }));
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }));
  expect(sent).toEqual([]);
  await user.click(screen.getByRole('button', { name: 'Empty litter…' }));
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Empty litter' }));
  expect(sent[0]![2]).toEqual({ action: 'empty', step: 'start', confirm: true });
});

test('explains why the server refused', async () => {
  refuse = 'A cat is in the box.';
  const user = await open();
  await user.click(screen.getByRole('button', { name: 'Clean now' }));
  await screen.findByText('A cat is in the box.');
});

test('nothing can be started while something is in the way', async () => {
  state.boxes = [{ ...box, cat_inside: true, blocker: 'A cat is in the box.' }];
  await open();
  for (const name of ['Clean now', 'Flatten litter', 'Empty litter…']) expect(screen.getByRole<HTMLButtonElement>('button', { name }).disabled).toBe(true);
});

test('a running job can be paused', async () => {
  state.boxes = [{ ...box, mode: 'clean', state: 'running' }];
  const user = await open();
  await user.click(screen.getByRole('button', { name: 'Pause' }));
  expect(sent[0]![2]).toMatchObject({ action: 'clean', step: 'pause' });
});

test('settings are saved when the field is left, and impossible values never', async () => {
  const user = await open('settings');
  const delay = screen.getByLabelText<HTMLInputElement>(/Wait before cleaning/);
  await user.clear(delay);
  await user.type(delay, '15');
  expect(sent).toEqual([]);
  await user.tab();
  await waitFor(() => expect(sent).toEqual([['PATCH', `api/boxes/${box.sn}`, { clean_delay_min: 15 }]]));
  await user.clear(delay);
  await user.type(delay, '99{Enter}');
  await screen.findByText(/isn’t possible/);
  expect(sent).toHaveLength(1);
  expect(delay.value).toBe('10');
});

test('a switch shows the saved value again when saving failed', async () => {
  refuse = 'No.';
  const user = await open('settings'), lock = screen.getByRole<HTMLInputElement>('switch', { name: /Child lock/ });
  await user.click(lock);
  await screen.findByText('No.');
  await waitFor(() => expect(lock.checked).toBe(false));
});

test('a new cleaning time is added to the saved ones', async () => {
  const user = await open('settings');
  await user.click(screen.getByRole('button', { name: 'Add a time' }));
  expect(sent[0]![2]).toEqual({ schedule: [{ on: true, time: '08:00' }, { on: true, time: '09:00' }] });
});

test('shows what Home Assistant needs', async () => {
  const user = await open('settings');
  await user.click(screen.getByRole('button', { name: /connection details/ }));
  expect((await screen.findByLabelText<HTMLInputElement>('Key')).value).toBe('secret-key');
});

test('without the app key, the import explains what is missing', async () => {
  state.import_possible = false;
  await open('import');
  await screen.findByRole('dialog', { name: 'The import needs the app key' });
});

test('names are never treated as HTML', async () => {
  state.cats = [{ ...mia, name: '<img src=x>' }];
  await open('cats');
  expect(screen.getByRole('heading', { name: '<img src=x>' })).toBeTruthy();
});
