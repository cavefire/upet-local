<img src="upet_local/logo.png" alt="UPET Local" width="250">

Runs a UBPet **C10** litter box (also sold as UCAT C10) in your own network, without the manufacturer's cloud. The box, its web interface and Home Assistant only talk to a small server at your home.

> [!WARNING]
> **This project is vibe coded.** An AI (Claude) wrote all of the code, the tests and this text. A human directed it and tried it with their own litter box, but nobody has reviewed the code line by line. It controls a motor that a cat climbs into. Read [what has been tested](#what-has-been-tested), stay next to the box when you try something for the first time, and use it at your own risk.

This is a private hobby project. It isn't affiliated with, or supported by, UBTECH, UBPet or Home Assistant.

![Overview page with a simulated box](docs/images/overview.png)

## What it does

- **Web interface:** live status, clean, flatten, empty, pause and resume, all settings of the box, cleaning schedule, history
- **Cats:** recognized by weight, with charts for weight, visits and duration
- **Home Assistant:** an integration with the box as a device and each cat as a part of it
- **Pairing:** connects the box over Bluetooth from the browser, without the official app
- **Import:** copies cats, photos and history from your official account, as long as the manufacturer's cloud still runs ([needs a key](#import-from-the-official-app))

![A cat's page with simulated data](docs/images/cat.png)

## How it works

```mermaid
flowchart LR
  box["Litter box"] -- "HTTPS, port 8443<br>login, settings, cats" --> app
  box <-- "MQTT, port 21000<br>commands, status, visits" --> app
  app["UPET Local<br>(one container)"] <-- "WebSocket, port 8443" --> ha["Home Assistant<br>integration"]
  browser["Browser"] <-- "Web interface" --> app
```

The box is built to ask the manufacturer's server for its settings, then to wait for commands over MQTT. While pairing, the official app tells it over Bluetooth which server that is. UPET Local does the same pairing, but gives the box the address of your own server. That server then answers the way the box expects. The firmware isn't changed.

The formats were worked out from the box's firmware and the official Android app. [docs/protocol.md](docs/protocol.md) describes them.

There are two parts:

| Part | Folder | What it is |
|---|---|---|
| **App** | [`upet_local/`](upet_local/) | The server with the web interface and an MQTT server for the box. Runs inside Home Assistant or with Docker Compose |
| **Integration** | [`custom_components/upet_local/`](custom_components/upet_local/) | Optional. Shows the box and cats in Home Assistant, wherever the app runs |

## Install

You need a computer that is always on, in the same network as the box, with an address that never changes. Reserve one in your router, because the box stores it.

### As an app in Home Assistant

This needs Home Assistant OS, which can install apps.

1. Add the app repository `https://github.com/cavefire/home-assistant-apps`, with this button or under **Settings > Apps > App store**, in the menu under **Repositories**.

   [![Add the app repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fcavefire%2Fhome-assistant-apps)
2. Install **UPET Local** and start it.
3. Open **Litter box** in the sidebar.

### With Docker Compose

```bash
git clone https://github.com/cavefire/upet-local.git
```

```bash
cd upet-local && docker compose up -d --build
```

Then open `http://<address of that computer>:8080`. To change ports or preset the address, copy `.env.example` to `.env`.

| Port | Used by |
|---|---|
| 8080 | Web interface |
| 8444 | Web interface over HTTPS, needed for pairing from another device |
| 8443 | The box and Home Assistant |
| 21000 | The box (MQTT). The firmware always uses this port |

[`compose.coolify.yaml`](compose.coolify.yaml) is a variant for Coolify or another reverse proxy. It doesn't publish the web interface, because the proxy has to restrict who can open it.

### Pair the box

1. Open the web interface in **Chrome or Edge** on a computer or Android phone with Bluetooth, next to the box. iPhones, Safari and Firefox can't do this.
2. Browsers only allow Bluetooth on secure pages. Use `https://<address>:8444` and accept the certificate warning, or `http://localhost:8080` on the computer the app runs on. Inside Home Assistant, the app gives you a link.
3. Choose **Pair the box** and follow the steps.

The box then stops working with the official app. As long as the manufacturer's cloud still runs, pairing it there again should bring it back.

## Home Assistant integration

Needs Home Assistant 2026.12 or newer.

1. Add this repository to [HACS](https://hacs.xyz) as an **Integration**, with this button or in the menu under **Custom repositories**. Install **UPET Local** and restart Home Assistant. Without HACS, copy `custom_components/upet_local` into the folder `custom_components` of your configuration.

   [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=cavefire&repository=upet-local&category=integration)
2. If the app runs in Home Assistant, it is found by itself: go to **Settings > Devices & services** and confirm it.
3. If the app runs somewhere else, add the integration **UPET Local** there. The app shows the address, port and key under **Settings > Home Assistant**.

| Device | Entities |
|---|---|
| **Box** | Status, cat inside, cat nearby, problem, connection, last cleaned, last visit, visits since emptying the bin, waste bin full. Buttons to clean, flatten, pause, resume and confirm the emptied bin. Automatic cleaning, waiting time, child lock and shaking |
| **Each cat** | Photo, weight, visits today, time and duration of the last visit |

Changes arrive immediately. Emptying all of the litter isn't offered, because one wrong tap or automation would be enough.

## Import from the official app

Do this before the manufacturer shuts down its cloud. Choose **Import from the official app** in the web interface and sign in to your UPET account.

**The import needs the key of the official app.** The cloud only answers requests signed with it. It belongs to the manufacturer, so it isn't included here and you'd have to get it yourself. Set it as `UPET_CLOUD_KEY` in `.env`, or as `cloud_key` in the app's configuration in Home Assistant. Everything else works without it.

- **What you get:** cats with photos, single visits from about the last two weeks, and monthly totals for the last twelve months. In the author's account, the cloud had nothing older.
- **Your password** is used for one sign-in to the manufacturer and is neither stored nor logged.
- **The original data** is saved as a ZIP file you can download. It can contain your Wi-Fi name and serial number, so keep it private.

## Security

- **The web interface has no login** with Docker Compose. Everyone in your network can use it. Never open its ports to the internet. Inside Home Assistant, you need to be signed in there.
- **The integration needs the key** from the app. It also makes sure that it talks to the right server.
- **The box doesn't check certificates.** Another device in your network could pretend to be this server. That is how the firmware works.
- **Before each job** the server asks the box for its sensors, and refuses if a cat is inside or nearby or the cover is open. This doesn't replace the box's own safety sensors.
- **Firmware updates** are never offered to the box.

## What has been tested

| | Real C10 (firmware 1.1.0.4) | Simulated box |
|---|---|---|
| Pairing, live status, settings, cat list, visits | Yes, with the version before 1.0 | Yes |
| Cleaning | Yes, with the version before 1.0 | Yes |
| Pause, resume, flatten, empty | **No** | Yes |
| Recovery after a power cut | **No** | Yes |
| Version 1.0: new web server, interface and integration | **Not yet** | Yes |

The integration is tested against a real Home Assistant with a simulated box. The app's behavior inside Home Assistant is tested with a simulated Supervisor. Other models and firmware versions are unknown. If you try one, please [open an issue](https://github.com/cavefire/upet-local/issues).

## Backup

- **In Home Assistant:** part of its normal backups. The app stops briefly for that.
- **With Docker Compose:** back up the volume `upet_data`. The app writes a clean copy of its database there every hour, as `upet-copy.db`.
- **By hand:** **Settings > Backup** downloads a backup and restores it, also on another server.

## Development

```bash
docker compose -f compose.yaml -f compose.demo.yaml up -d --build
```

This starts a demo with a simulated box and cloud at `http://localhost:8080`. To test the import, sign in as `demo@example.com` with the password `demo`.

```bash
./test.sh
```

This runs all tests in their own containers. `./test.sh --home-assistant` adds a test in a real Home Assistant.

| Path | What it does |
|---|---|
| `upet_local/upet/cloud.py` | Answers the box's requests |
| `upet_local/upet/hub.py` | State of each box, commands with their safety check, settings |
| `upet_local/upet/bus.py`, `proto.py`, `broker.py` | MQTT messages and the MQTT server |
| `upet_local/upet/webapi.py`, `reports.py`, `forms.py` | API for the interface, the numbers shown, and checks of everything entered |
| `upet_local/upet/link.py` | WebSocket for Home Assistant |
| `upet_local/upet/official/` | Import from the manufacturer's cloud |
| `upet_local/frontend/` | Web interface: React, TypeScript, Vite, Tailwind |
| `sim/`, `tests/` | Simulated box, cloud and Supervisor, and the tests |

### Releases

1. Set the new version in `upet_local/config.yaml` and `custom_components/upet_local/manifest.json`, and describe it in `upet_local/CHANGELOG.md`.
2. Each push to `main` prepares a draft release with notes from the commit messages (`feat:`, `fix:`, `docs:` and so on).
3. Publishing the draft builds the app's images. HACS then offers the integration, and the [app repository](https://github.com/cavefire/home-assistant-apps) picks up the app within a few hours.

## License

[MIT](LICENSE). `sim/vendor` contains code from [vividmoo-ha](https://github.com/edied2002/vividmoo-ha), also under the MIT license. Only the simulated box and the tests use it. UBTECH, UBPet, UCAT and UPET are names of their owners.
