import type { ImportResult, ImportStatus, BoxEvent, LinkDetails, Month, ServerState } from './types';

/** Addresses are relative, because Home Assistant shows the interface below a changing path. */
async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`api/${path}`, {
      method,
      headers: { 'X-Upet': '1' },
      body: body instanceof Blob ? body : body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error('The server can’t be reached.');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error ?? 'That didn’t work. Try again.');
  return data;
}

type Data = Record<string, unknown>;

export const api = {
  state: () => request<ServerState>('GET', 'state'),
  events: (days: number, cat?: number) => request<{ events: BoxEvent[] }>('GET', `events?days=${days}${cat ? `&cat=${cat}` : ''}`).then((r) => r.events),
  months: (cat: number) => request<{ months: Month[] }>('GET', `cats/${cat}/months`).then((r) => r.months),

  operate: (sn: string, action: string, step: string, confirm = false) => request('POST', `boxes/${sn}/action`, { action, step, confirm }),
  changeBox: (sn: string, change: Data) => request('PATCH', `boxes/${sn}`, change),
  removeBox: (sn: string) => request('DELETE', `boxes/${sn}`),
  binEmptied: (sn: string) => request('POST', `boxes/${sn}/bin-emptied`),

  saveCat: (id: number | null, cat: object) => (id ? request('PATCH', `cats/${id}`, cat) : request('POST', 'cats', cat)),
  removeCat: (id: number) => request('DELETE', `cats/${id}`),
  assignVisit: (id: number, cat_id: number) => request('PATCH', `events/${id}`, { cat_id }),

  setTimezone: (timezone: string) => request('POST', 'timezone', { timezone }),
  linkDetails: () => request<LinkDetails>('GET', 'homeassistant'),
  replaceLinkKey: () => request('POST', 'homeassistant/key'),

  startPairing: (host: string, skip_check: boolean) => request<{ url: string; owner_id: number }>('POST', 'pairing', { host, skip_check }),
  directLink: () => request<{ url: string }>('POST', 'direct-link'),

  startImport: (account: Data) => request('POST', 'import', account),
  importStatus: () => request<ImportStatus>('GET', 'import'),
  applyImport: (id: string, settings: boolean) => request<ImportResult>('POST', 'import/apply', { id, settings }),
  cancelImport: () => request('DELETE', 'import'),
  restore: (file: File) => request('POST', 'backup', file),

  simulate: (action: string, cat?: string) => request('POST', 'sim/action', { do: action, cat }),
};

export const links = {
  photo: (cat: number) => `api/cats/${cat}/photo`,
  archive: 'api/import/archive',
  backup: 'api/backup',
};
