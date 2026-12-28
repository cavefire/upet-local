import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../api/client';
import { useSend } from '../api/hooks';
import { Button } from '../ui/basics';
import { Dialog, DialogActions } from '../ui/dialog';
import { Field } from '../ui/fields';

/** What the user enters in Home Assistant. */
export function LinkDialog({ onClose }: { onClose: () => void }) {
  const { data, error } = useQuery({ queryKey: ['link'], queryFn: api.linkDetails, gcTime: 0 });
  const [asking, setAsking] = useState(false);
  const replace = useSend(api.replaceLinkKey, 'The old key no longer works.');
  const select = (e: { currentTarget: HTMLInputElement }) => e.currentTarget.select();
  return (
    <Dialog title="Connection details" onClose={onClose}>
      <p>Enter these in Home Assistant when you add the UPET Local integration. Anyone with the key can control the box, so keep it private.</p>
      {error && <p role="alert" className="font-medium text-bad">{error.message}</p>}
      {data && (
        <>
          <Field label="Address" readOnly value={data.host} placeholder="The IP address of this server" onFocus={select} />
          <Field label="Port" readOnly value={data.port} onFocus={select} />
          <Field label="Key" readOnly value={data.key} onFocus={select} />
        </>
      )}
      {asking ? (
        <div className="hint grid gap-2.5">
          <p>Home Assistant is disconnected until you enter the new key there.</p>
          <div className="flex gap-2.5"><Button onClick={() => setAsking(false)}>Keep the key</Button><Button variant="danger" onClick={() => { setAsking(false); replace.mutate(); }}>Replace it</Button></div>
        </div>
      ) : <div><Button variant="quiet" onClick={() => setAsking(true)}>Create a new key…</Button></div>}
      <DialogActions><Button variant="primary" onClick={onClose}>Done</Button></DialogActions>
    </Dialog>
  );
}
