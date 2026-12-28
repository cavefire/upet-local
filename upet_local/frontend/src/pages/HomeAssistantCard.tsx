import { useState } from 'react';
import { useServer } from '../api/hooks';
import { LinkDialog } from '../dialogs/LinkDialog';
import { Actions, Button, Card, Dot } from '../ui/basics';

export function HomeAssistantCard() {
  const { homeassistant_connected: connected, embedded } = useServer();
  const [open, setOpen] = useState(false);
  return (
    <Card title="Home Assistant">
      <p role="status">
        {connected ? <><Dot on /> Connected. Your box and cats are in Home Assistant under Devices.</> : (
          <span className="text-muted">
            Install the UPET Local integration in Home Assistant to see your box and cats there. {embedded
              ? 'It then finds this app by itself: look under Settings > Devices & services.'
              : 'Then add it under Settings > Devices & services, with the connection details from here.'}
          </span>
        )}
      </p>
      <Actions><Button onClick={() => setOpen(true)}>Show connection details…</Button></Actions>
      {open && <LinkDialog onClose={() => setOpen(false)} />}
    </Card>
  );
}
