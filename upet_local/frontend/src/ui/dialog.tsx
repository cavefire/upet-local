import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react';
import { Button } from './basics';

interface DialogProps { title: string; onClose: () => void; locked?: boolean; children: ReactNode }

/** Open as long as it is rendered. locked: can't be closed with the Escape key. */
export function Dialog({ title, onClose, locked, children }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null), id = useId();
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); if (!locked) onClose(); }}
      className="m-auto max-h-[calc(100dvh-2rem)] w-[min(30rem,calc(100vw-2rem))] overflow-auto rounded-2xl bg-surface p-6 text-ink backdrop:bg-black/55">
      <div className="grid gap-4"><h2 id={id}>{title}</h2>{children}</div>
    </dialog>
  );
}

export const DialogActions = ({ children }: { children: ReactNode }) => <div className="flex flex-wrap justify-end gap-2.5">{children}</div>;

interface FormDialogProps extends Omit<DialogProps, 'locked'> {
  submit?: string; // text of the main button. Without it there is only a button to close.
  busyText?: string;
  danger?: boolean;
  disabled?: boolean;
  onSubmit: (fields: FormData) => Promise<unknown>;
}

/** Shows an error from onSubmit in the dialog, so the form can be sent again. */
export function FormDialog({ submit, busyText, danger, disabled, onSubmit, onClose, children, ...dialog }: FormDialogProps) {
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const send = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await onSubmit(new FormData(e.currentTarget));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog {...dialog} onClose={onClose}>
      <form onSubmit={send} className="grid gap-4">
        {children}
        <p role="alert" className="font-medium text-bad empty:hidden">{error}</p>
        <DialogActions>
          <Button onClick={onClose}>{submit ? 'Cancel' : 'Close'}</Button>
          {submit && <Button type="submit" variant={danger ? 'danger-primary' : 'primary'} disabled={busy || disabled}>{busy ? busyText ?? submit : submit}</Button>}
        </DialogActions>
      </form>
    </Dialog>
  );
}
