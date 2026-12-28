import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { Button, LinkButton } from '../ui/basics';
import { Dialog, DialogActions } from '../ui/dialog';
import type { AppDialog } from './context';

/** Inside Home Assistant, browsers allow neither Bluetooth nor an encrypted form, so these steps get a page of their own. */
export function DirectPage({ dialog, title, onClose }: { dialog: AppDialog; title: string; onClose: () => void }) {
  const link = useQuery({ queryKey: ['direct-link'], queryFn: api.directLink, gcTime: 0 });
  return (
    <Dialog title={title} onClose={onClose}>
      <p>This continues on a page of its own, because {dialog === 'pair' ? 'browsers don’t allow Bluetooth inside Home Assistant' : 'your password should only be sent encrypted'}.</p>
      {dialog === 'pair' && <p>Use Chrome or Edge on a computer or Android phone with Bluetooth, close to the box. iPhones, Safari and Firefox don’t support it.</p>}
      <p className="hint">Your browser warns about the certificate, because this app made it itself. Choose to continue anyway. The link works for 30 minutes.</p>
      {link.error && <p role="alert" className="font-medium text-bad">{link.error.message}</p>}
      <DialogActions>
        <Button onClick={onClose}>Close</Button>
        {link.data && <LinkButton variant="primary" href={`${link.data.url}#${dialog}`} target="_blank" rel="noreferrer">Open the page</LinkButton>}
      </DialogActions>
    </Dialog>
  );
}
