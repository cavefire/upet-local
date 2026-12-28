import { useSyncExternalStore } from 'react';

export const PAGES = { overview: 'Overview', cats: 'Cats', history: 'History', settings: 'Settings' } as const;
export type Page = keyof typeof PAGES;

const subscribe = (changed: () => void) => {
  addEventListener('hashchange', changed);
  return () => removeEventListener('hashchange', changed);
};

/** The page from the address: #cats/1 is the page "cats" with ID 1. #pair and #import open that dialog. */
export function useRoute(): { page: Page; id?: number; dialog?: 'pair' | 'import' } {
  const hash = useSyncExternalStore(subscribe, () => location.hash.slice(1));
  const [name = '', id] = hash.split('/');
  if (name === 'pair' || name === 'import') return { page: 'overview', dialog: name };
  return { page: name in PAGES ? (name as Page) : 'overview', id: Number(id) || undefined };
}

export const go = (to: string) => { location.hash = to; };
