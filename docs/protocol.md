# Protocol

Worked out from the C10's firmware (`main_v1.1.0.4`) and the official Android app (2.1.16). The code is the precise reference; this is the overview.

## Pairing (Bluetooth)

`upet_local/frontend/src/lib/pairing.ts`

Service `a002`, write to characteristic `c302`, answers arrive on `c306`. Each message is a length (2 bytes, big endian) followed by text. Fields end with a form feed, written `\f` here.

| Browser sends | Box answers |
|---|---|
| `WIFI:T:WPA2\fS:<name>\fP:<password>\fURL:<server>\f` | `WIFI:C:0\fSN:<serial number>\f` |
| `BIND:U:<owner ID>\f` | `BIND:C:0\fAC:<code>\f` |
| `NOTIFY:U:<owner ID>\fC:0\f` | `NOTIFY:C:0\f` |

`C:0` means success. The box stores the server's address and uses it from then on.

## Web requests of the box (HTTPS, port 8443)

`upet_local/upet/cloud.py`

The box logs in, and gets the MQTT server's address, a user name and a password. It then loads its settings, the list of cats with their weights, and asks for firmware updates. It accepts any certificate. This server always answers that there is no update.

## Commands and status (MQTT over TLS, port 21000)

`upet_local/upet/proto.py`, `hub.py`

Each message has three layers: a protobuf envelope, a command inside it, and a frame in the manufacturer's RISP format.

```
RISP = 0xDB | header length | header | CRC-8 | payload | CRC-8
```

| Command | Direction | Meaning |
|---|---|---|
| 1019 | to the box | Start, pause, resume or stop a job |
| 1021 | to the box | Ask for all sensors |
| 1024 | from the box | Status changed |
| 1025 | from the box | Event, such as a visit or a finished cleaning |
| 2535 | to the box | Settings or cats changed, load them again |

## Home Assistant (WebSocket, port 8443)

`upet_local/upet/link.py`, `custom_components/upet_local/client.py`

The integration connects to `wss://<server>:8443/homeassistant`. The key consists of a token (32 characters) and the SHA-256 fingerprint of the server's certificate (URL-safe Base64 without padding). The integration checks the fingerprint first, and only then sends `Authorization: Bearer <token>`.

The server sends the complete state after connecting and after every change:

```json
{"type": "state", "protocol": 1, "server_id": "…", "version": "1.0.0", "boxes": [], "cats": []}
```

The integration sends commands with a number of its choice, and gets one answer for each:

```json
{"id": 1, "command": "clean", "sn": "<serial number>"}
```

```json
{"type": "result", "id": 1, "error": "A cat is in the box."}
```

| Command | Values |
|---|---|
| `clean`, `flatten`, `pause`, `resume`, `bin_emptied` | `sn` |
| `settings` | `sn`, `change` with any of `auto_clean`, `child_lock`, `shake_mode`, `clean_delay_min` |
| `photo` | `cat`. The answer's `data` has `type` and `content` (Base64) |
