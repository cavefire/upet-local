import { useSyncExternalStore } from 'react';

let text = '', timer: ReturnType<typeof setTimeout>;
const listeners = new Set<() => void>();
const set = (value: string) => { text = value; listeners.forEach((l) => l()); };

/** A short message at the bottom of the page. */
export function toast(message: string): void {
  set(message);
  clearTimeout(timer);
  timer = setTimeout(() => set(''), 5000);
}

export function Toaster() {
  const message = useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => text);
  return (
    <div role="status" className="pointer-events-none fixed inset-x-4 bottom-5 z-10 flex justify-center">
      {message && <p className="max-w-lg rounded-xl bg-ink px-4.5 py-3 font-medium text-page">{message}</p>}
    </div>
  );
}
