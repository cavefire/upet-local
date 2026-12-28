import { useRef, useState } from 'react';
import { api, links } from '../api/client';
import { useSend } from '../api/hooks';
import { ConfirmDialog } from '../dialogs/ConfirmDialog';
import { Actions, Button, Card, LinkButton } from '../ui/basics';

export function DataCard() {
  const input = useRef<HTMLInputElement>(null), [file, setFile] = useState<File | null>(null);
  const restore = useSend(api.restore, 'The backup was restored.');
  return (
    <Card title="Backup">
      <p className="text-muted">One file with your cats, photos, history and settings. Use it to move to another server too.</p>
      <Actions>
        <LinkButton href={links.backup} download>Download a backup</LinkButton>
        <Button onClick={() => input.current?.click()}>Restore a backup…</Button>
      </Actions>
      <input ref={input} type="file" accept=".db" hidden aria-label="Backup file" onChange={(e) => { setFile(e.target.files?.[0] ?? null); e.target.value = ''; }} />
      {file && (
        <ConfirmDialog title="Restore this backup?" yes="Replace everything" onClose={() => setFile(null)} onYes={() => restore.mutateAsync(file).catch(() => undefined)}>
          Everything on this server is replaced with the contents of {file.name}. If it comes from another server, stop that one first, then pair the box again here.
        </ConfirmDialog>
      )}
    </Card>
  );
}
