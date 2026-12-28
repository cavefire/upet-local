// Bluetooth pairing, spoken directly from the browser to the box.
// The box handles each write on its own and never joins split messages,
// so every message has to fit into a single write.
const uuid = (short: string) => `0000${short}-0000-1000-8000-00805f9b34fb`;
const SERVICE = uuid('a002'), WRITE = uuid('c302'), NOTIFY = uuid('c306');
const MAX_WRITE = 182; // fits the packet size every phone and computer negotiates

export class PairingError extends Error {}

export interface Link {
  exchange(message: Uint8Array<ArrayBuffer>, timeout: number): Promise<Uint8Array>;
  close(): void;
}
export interface Wifi { ssid: string; password: string }
export type Step = 'wifi' | 'bind' | 'confirm';

export function frame(text: string): Uint8Array<ArrayBuffer> {
  const body = new TextEncoder().encode(text);
  if (body.length + 2 > MAX_WRITE) throw new PairingError('The Wi-Fi name and password are too long for the box.');
  const out = new Uint8Array(body.length + 2);
  out[0] = body.length >> 8;
  out[1] = body.length & 255;
  out.set(body, 2);
  return out;
}

function parseReply(bytes: Uint8Array, kind: string): Record<string, string> {
  const text = new TextDecoder().decode(bytes.subarray(2));
  if (!text.startsWith(`${kind}:`)) throw new PairingError('The box gave an unexpected answer. Try again.');
  const fields: Record<string, string> = {};
  for (const part of text.slice(kind.length + 1).split('\f')) {
    const i = part.indexOf(':');
    if (i > 0) fields[part.slice(0, i)] = part.slice(i + 1);
  }
  return fields;
}

/** What is wrong with the Wi-Fi details, or null. */
export function checkWifi({ ssid, password }: Wifi): string | null {
  const size = (s: string) => new TextEncoder().encode(s).length;
  if (!ssid) return 'Enter the name of your Wi-Fi.';
  if (/[\f\0]/.test(ssid + password)) return 'The Wi-Fi name or password contains a character the box can’t handle.';
  if (size(ssid) > 32) return 'A Wi-Fi name can have up to 32 characters.';
  if (password && (size(password) < 8 || size(password) > 63)) return 'A Wi-Fi password has 8 to 63 characters.';
  return null;
}

/** Returns the box's serial number. */
export async function pairBox(link: Link, { ssid, password, url, ownerId }: Wifi & { url: string; ownerId: number }, onStep: (step: Step) => void = () => {}): Promise<string> {
  const ask = async (kind: string, text: string, timeout: number, failure: string) => {
    const reply = parseReply(await link.exchange(frame(text), timeout), kind);
    if (reply.C !== '0') throw new PairingError(`${failure} (code ${reply.C ?? 'missing'})`);
    return reply;
  };
  onStep('wifi');
  const { SN = '' } = await ask('WIFI', `WIFI:T:${password ? 'WPA2' : 'OPEN'}\fS:${ssid}\fP:${password}\fURL:${url}\f`, 120_000,
    'The box couldn’t join the Wi-Fi or reach this server. Check the password, and that the Wi-Fi uses 2.4 GHz.');
  onStep('bind');
  await ask('BIND', `BIND:U:${ownerId}\f`, 30_000, 'The box reached this server but couldn’t register.');
  onStep('confirm');
  await ask('NOTIFY', `NOTIFY:U:${ownerId}\fC:0\f`, 15_000, 'The box didn’t save the pairing.');
  return SN;
}

/** Opens the browser's device chooser. Must be called directly from a click. */
export async function connectBluetooth(bluetooth: Pick<Bluetooth, 'requestDevice'> = navigator.bluetooth): Promise<Link> {
  const device = await bluetooth.requestDevice({
    filters: [{ services: [SERVICE] }, { namePrefix: 'FAE' }],
    optionalServices: [SERVICE],
  });
  const gatt = device.gatt!;
  try {
    const service = await (await gatt.connect()).getPrimaryService(SERVICE);
    const write = await service.getCharacteristic(WRITE);
    const notify = await service.getCharacteristic(NOTIFY);
    let received: number[] = [];
    let waiting: PromiseWithResolvers<Uint8Array> | null = null;
    notify.addEventListener('characteristicvaluechanged', () => {
      const v = notify.value!;
      received.push(...new Uint8Array(v.buffer, v.byteOffset, v.byteLength));
      if (received.length < 2 || received.length < 2 + ((received[0]! << 8) | received[1]!)) return;
      waiting?.resolve(new Uint8Array(received));
      received = [];
    });
    device.addEventListener('gattserverdisconnected', () => waiting?.reject(new PairingError('The Bluetooth connection was lost. Try again.')));
    await notify.startNotifications();
    return {
      async exchange(message, timeout) {
        received = [];
        const reply = (waiting = Promise.withResolvers<Uint8Array>());
        reply.promise.catch(() => {}); // it can fail before anyone waits for it
        const timer = setTimeout(() => reply.reject(new PairingError('The box didn’t answer in time. Try again.')), timeout);
        try {
          await write.writeValueWithResponse(message);
          return await reply.promise;
        } finally {
          clearTimeout(timer);
          waiting = null;
        }
      },
      close: () => gatt.disconnect(),
    };
  } catch (err) {
    gatt.disconnect();
    throw err;
  }
}

/** Demo only: talks to the simulated box. */
export const simulatedLink: Link = {
  async exchange(message) {
    const res = await fetch('api/sim/ble', { method: 'POST', headers: { 'X-Upet': '1' }, body: message });
    if (res.status !== 200) throw new PairingError('The simulated box didn’t answer.');
    return new Uint8Array(await res.arrayBuffer());
  },
  close() {},
};
