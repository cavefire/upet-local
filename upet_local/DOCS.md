# UPET Local

## Before you start

- **Vibe coded:** an AI wrote this app, directed by a human. It controls a motor that a cat climbs into, so stay next to the box when you try something for the first time. The [project page](https://github.com/cavefire/upet-local#what-has-been-tested) lists what has been tested.
- **Fixed address:** reserve an IP address for Home Assistant in your router. The box stores it.

## Pair the box

1. Start the app and open **Litter box** in the sidebar.
2. Choose **Pair the box**. Browsers only allow Bluetooth on secure pages, so the app gives you a link to one. Open it in Chrome or Edge on a computer or Android phone with Bluetooth, next to the box, and accept the certificate warning.
3. Follow the steps. The box then no longer works with the official app.

The link works for 30 minutes and only for whoever has it. The page needs no Home Assistant login, so don't share it.

## Add the box and cats to Home Assistant

This app is only the server. For devices and entities, install the integration **UPET Local** too, from the same repository. The [project page](https://github.com/cavefire/upet-local#home-assistant-integration) explains how. The integration then finds this app by itself.

## Configuration

- **Log level:** leave it at `info` unless you look for a problem.
- **Key of the official app:** only needed to import from the manufacturer's cloud. It belongs to the manufacturer and isn't included.

## Network

- **8443 and 21000** are used by the box. Don't change 21000, because the firmware always uses it. If you change 8443, pair the box again.
- **8444** is the page for pairing and the import. You can switch it off afterwards.

Never open these ports to the internet.

## Problems

- **The box doesn't connect after pairing:** it only works with 2.4 GHz Wi-Fi and must be able to reach Home Assistant's address. Guest networks often prevent that.
- **The app doesn't start:** another app may already use port 8443, 8444 or 21000. The log shows it.
