import type { ReactNode } from 'react';
import { FormDialog } from '../ui/dialog';

export function ConfirmDialog({ title, yes, onYes, onClose, children }: { title: string; yes: string; onYes: () => unknown; onClose: () => void; children: ReactNode }) {
  return <FormDialog title={title} submit={yes} danger onClose={onClose} onSubmit={async () => { onClose(); await onYes(); }}><p>{children}</p></FormDialog>;
}
