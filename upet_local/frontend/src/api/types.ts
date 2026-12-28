export interface Period { on: boolean; start: string; end: string }
export interface CleaningTime { on: boolean; time: string }

export interface BoxConfig {
  auto_clean: boolean;
  clean_delay_min: number;
  child_lock: boolean;
  shake_mode: boolean;
  bin_capacity: number;
  schedule: CleaningTime[];
  quiet: Period;
  light_off: Period;
}

export type Job = 'clean' | 'flatten' | 'empty';

export interface Box {
  sn: string;
  name: string;
  version: string;
  online: boolean;
  last_seen: number;
  login_at: number;
  mode: 'idle' | 'reset' | Job | 'unknown' | null;
  state: 'idle' | 'running' | 'blocked' | 'paused' | 'unknown' | null;
  cat_inside: boolean;
  cat_near: boolean;
  blocker: string | null;
  problems: string[];
  raw: Record<string, number> | null;
  config: BoxConfig;
  sync_pending: boolean;
  bin: { count: number; capacity: number; since: number };
  last_cleaned: number | null;
}

export interface CatDetails { name: string; weight: number; follow: boolean; birthday: string; notes: string }

export interface Cat extends CatDetails {
  id: number;
  color: number;
  photo: boolean;
  last: { ts: number; weight: number; duration: number } | null;
  today: number;
  week_visits: number;
  week_weight: number | null;
}

export interface ServerState {
  version: string;
  boxes: Box[];
  cats: Cat[];
  unknown_week: number;
  homeassistant_connected: boolean;
  mqtt_connected: boolean;
  now: number;
  timezone: string | null;
  archive: boolean;
  simulated: boolean;
  cloud_simulated: boolean;
  import_possible: boolean; // the app key is set
  embedded: boolean; // shown inside Home Assistant
  web_tls_port: number | null;
  host: string;
}

export interface BoxEvent {
  id: number;
  ts: number;
  kind: 'visit' | 'cleaned' | 'other';
  job: string | null;
  event_type: number;
  cat_id: number;
  weight: number;
  duration: number;
}

export interface Month { month: string; visits: number; weight: number | null; duration: number | null }

export interface FoundCat {
  name: string;
  weight: number | null;
  known: boolean;
  photo: boolean;
  totals: { period: string; count: number; first: string | null }[];
}
export interface FoundBox {
  sn: string;
  name: string;
  visits: number;
  cleanings: number;
  first: number | null;
  settings: boolean;
  in_use: boolean;
}
export type ImportStatus =
  | { stage: 'none' }
  | { stage: 'loading'; text: string; count: number }
  | { stage: 'error'; text: string }
  | { stage: 'ready'; id: string; boxes: FoundBox[]; cats: FoundCat[]; missing: string[] };

export interface ImportResult {
  cats: number;
  visits: number;
  cleanings: number;
  other: number;
  known: number;
  months: number;
  skipped_cats: string[];
}

/** What Home Assistant needs to connect to this server. */
export interface LinkDetails { host: string; port: number; key: string }
