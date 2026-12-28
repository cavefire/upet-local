import { expect, test } from 'vitest';
import { PairingError, checkWifi, connectBluetooth, frame, pairBox } from '../src/lib/pairing';

const settings = { ssid: 'Heimnetz Büro', password: 'geheim: 12,3"', url: 'https://192.168.178.100:8443', ownerId: 100001 };

/** A Web Bluetooth stand-in with the box's service and characteristics. */
function fakeBluetooth(answer: (text: string, device: EventTarget) => string | null, split = 0) {
  const device = Object.assign(new EventTarget(), { gatt: {} }), log = { writes: [] as string[], notifying: false, disconnected: false };
  const notify = Object.assign(new EventTarget(), { value: null as DataView | null, startNotifications: async () => { log.notifying = true; } });
  const write = {
    async writeValueWithResponse(bytes: Uint8Array) {
      expect(log.notifying, 'notifications must be on before the first write').toBe(true);
      expect((bytes[0]! << 8) | bytes[1]!).toBe(bytes.length - 2);
      const text = new TextDecoder().decode(bytes.subarray(2));
      log.writes.push(text);
      const reply = answer(text, device);
      if (!reply) return;
      const out = frame(reply);
      for (const part of split ? [out.subarray(0, split), out.subarray(split)] : [out]) {
        notify.value = new DataView(part.buffer, part.byteOffset, part.byteLength);
        notify.dispatchEvent(new Event('characteristicvaluechanged'));
      }
    },
  };
  const characteristics: Record<string, unknown> = { '0000c306-0000-1000-8000-00805f9b34fb': notify, '0000c302-0000-1000-8000-00805f9b34fb': write };
  device.gatt = {
    connect: async () => ({
      getPrimaryService: async (id: string) => {
        expect(id).toBe('0000a002-0000-1000-8000-00805f9b34fb');
        return { getCharacteristic: async (c: string) => characteristics[c] };
      },
    }),
    disconnect: () => { log.disconnected = true; },
  };
  return { log, bluetooth: { requestDevice: async () => device } as unknown as Bluetooth };
}

const box = (text: string) =>
  text.startsWith('WIFI') ? 'WIFI:C:0\fSN:FAE001UBT2C0FFEEX\f' : text.startsWith('BIND') ? 'BIND:C:0\fAC:abc\f' : 'NOTIFY:C:0\f';

test.each([0, 1, 5])('pairs with the exact messages of the official app (reply split at %i)', async (split) => {
  const { log, bluetooth } = fakeBluetooth(box, split), steps: string[] = [];
  expect(await pairBox(await connectBluetooth(bluetooth), settings, (s) => steps.push(s))).toBe('FAE001UBT2C0FFEEX');
  expect(log.writes).toEqual([
    'WIFI:T:WPA2\fS:Heimnetz Büro\fP:geheim: 12,3"\fURL:https://192.168.178.100:8443\f', 'BIND:U:100001\f', 'NOTIFY:U:100001\fC:0\f']);
  expect(steps).toEqual(['wifi', 'bind', 'confirm']);
});

test('the longest Wi-Fi name and password still fit into one write', () => {
  const [ssid, password] = ['x'.repeat(32), 'y'.repeat(63)];
  expect(checkWifi({ ssid, password })).toBeNull();
  expect(frame(`WIFI:T:WPA2\fS:${ssid}\fP:${password}\fURL:https://255.255.255.255:65535\f`).length).toBeLessThanOrEqual(182);
});

test.each([['', 'x'.repeat(8)], ['ü'.repeat(17), 'x'.repeat(8)], ['a', 'short'], ['a\fb', 'x'.repeat(8)]])('unusable Wi-Fi details are caught: %j %j', (ssid, password) => {
  expect(checkWifi({ ssid, password })).toBeTruthy();
});

test('an open Wi-Fi needs no password', () => expect(checkWifi({ ssid: 'open network', password: '' })).toBeNull());

test('a refusal stops the pairing', async () => {
  const { log, bluetooth } = fakeBluetooth(() => 'WIFI:C:1\f');
  await expect(pairBox(await connectBluetooth(bluetooth), settings)).rejects.toThrow(PairingError);
  expect(log.writes).toHaveLength(1);
});

test('a lost connection is reported', async () => {
  const { bluetooth } = fakeBluetooth((_, device) => { device.dispatchEvent(new Event('gattserverdisconnected')); return null; });
  await expect(pairBox(await connectBluetooth(bluetooth), settings)).rejects.toThrow('connection was lost');
});

test('silence ends in a timeout', async () => {
  const link = await connectBluetooth(fakeBluetooth(() => null).bluetooth);
  await expect(link.exchange(frame('BIND:U:1\f'), 30)).rejects.toThrow('in time');
});
