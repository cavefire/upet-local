"""Simulated C10 litter box.

Behaves like firmware v1.1.0.4 where it matters to a server: same requests, same reply
parsing and size limits, resends events until they are confirmed, and deactivates itself
when its owner is missing. It shares no code with the server: messages go through Google's
protobuf library and the schemas embedded in the official app (sim/vendor, MIT license).
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "vendor"))
import paho.mqtt.client as paho  # noqa: E402
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory  # noqa: E402

from protocol import messages, risp  # noqa: E402

SERVER_ID = "110103"
REPLY_BUFFER = 3072
JOB_SECONDS = {2: 90, 3: 50, 4: 120}
OP_TO_MODE = {1: 2, 2: 4, 3: 3}


def _event_class():
    f = descriptor_pb2.FileDescriptorProto(name="ev.proto", package="sim", syntax="proto3")
    m = f.message_type.add(name="WorkEvent")
    kinds = [("sn", 9), ("timestamp", 4), ("type", 13), ("event_type", 13), ("user_id", 13),
             ("cat_id", 13), ("duration", 13), ("weight", 2), ("version", 9)]
    for i, (name, kind) in enumerate(kinds, 1):
        m.field.add(name=name, number=i, type=kind, label=1)
    pool = descriptor_pool.DescriptorPool()
    pool.Add(f)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName("sim.WorkEvent"))


WorkEvent = _event_class()


def cint(obj: dict, key: str, default=None):
    """cJSON valueint: numbers only, saturated to 32 bits."""
    v = obj.get(key, default) if isinstance(obj, dict) else default
    if isinstance(v, bool):
        return int(v)
    return max(min(int(v), 2 ** 31 - 1), -2 ** 31) if isinstance(v, (int, float)) else default


class SimBox:
    def __init__(self, sn="FAE001UBT2C0FFEEX", speed=1.0, log=print, resend=60.0, mqtt_host=None):
        self.sn, self.speed, self.log = sn, speed, log
        self.resend, self.mqtt_host = resend, mqtt_host   # mqtt_host: tests only
        self.url = ""
        self.owner = self.new_owner = 0
        self.im_id = 0
        self.token = ""
        self.active = True
        self.config: dict = {}
        self.cats: list[dict] = []
        self.offset = 0
        self.violations: list[str] = []       # what the real box couldn't cope with
        self.requests: list[str] = []
        self.events: dict[str, list] = {}     # cid -> [payload, last sent]
        self.sent_count = self.last_ts = 0
        self.lose_receipts = 0
        self.bad_status = None      # tests: "empty" or "refused" status replies
        self.held = None            # tests: a list collects messages instead of handling them
        self.state = {"w_mode": 0, "w_state": 0, "toilet_state": 0, "foreign_state": 0, "weigh_state": 0,
                      "lid_state": 0, "motor_state": 0, "box_state": 0, "weigh_sensor": 0}
        self.job_left = 0.0
        self.lock = threading.RLock()
        self.client = None
        self.connected = threading.Event()
        self.stopping = threading.Event()
        self.tls = ssl._create_unverified_context()   # the firmware doesn't check certificates
        self.tls.maximum_version = ssl.TLSVersion.TLSv1_2      # and its TLS library ends at 1.2
        self.auto_clean_at = None
        self.auto_job = False       # the running cleaning was started by the box itself

    def bad(self, text: str) -> None:
        self.violations.append(text)
        self.log(f"VIOLATION: {text}")

    # -- web requests -----------------------------------------------------
    def http(self, path: str, query="", body=None, auth=False, product=False) -> str:
        ts = str(int(time.time()))
        headers = {"X-UBT-DeviceId": self.sn, "Accept": "*/*", "Content-Type": "application/json;charset=UTF-8",
                   "X-UBT-Sign": hashlib.md5(ts.encode()).hexdigest() + f" {ts} 0123456789 v2",
                   "User-Agent": "ESP32 HTTP Client/1.0"}
        if body is not None:
            headers["X-UBT-AppId"] = "970010010"
        if auth:
            headers["authorization"] = self.token
        if product:
            headers["product"] = "97001"
        self.requests.append(path)
        req = urllib.request.Request(self.url + path + query, headers=headers,
                                     data=None if body is None else body.encode())
        with urllib.request.urlopen(req, timeout=5, context=self.tls) as res:
            raw = res.read()
        if len(raw) >= REPLY_BUFFER:
            self.bad(f"{path}: reply of {len(raw)} bytes doesn't fit the {REPLY_BUFFER}-byte buffer")
        return raw.decode()

    def boot(self) -> None:
        """Start-up: time, login, member list, MQTT. Retries like the firmware until it works."""
        while not self.stopping.is_set() and self.url:
            try:
                return self._boot()
            except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as err:
                self.log(f"start-up failed, trying again: {err!r}")
                self.stopping.wait(3)

    def _boot(self) -> None:
        now = cint(json.loads(self.http("/v1/client-auth-service/api/timestamp")), "timestamp", 0)
        if abs(now - time.time()) > 5:
            self.bad(f"clock set to {now}")
        raw = self.http("/user-service-rest/v2/robot-login")
        login = json.loads(raw)
        if not isinstance(login.get("token"), str) or "user" not in login:
            self.bad("login reply without token/user")
        if not re.search(r'"expireAt":\d{10}', raw):
            self.bad('login reply without literal "expireAt":<10 digits>')
        self.token, self.im_id = login["token"], cint(login["user"], "userId", 0)
        self.check_members()
        self.mqtt_login()

    def check_members(self) -> None:
        """Part of every login, also while pairing. A failed request or a list without an admin fails the login."""
        members = json.loads(self.http("/user-service-rest/v2/robot/common/queryMemberList",
                                       f"?serialNumber={self.sn}", auth=True, product=True))
        admin = [cint(m, "userId", 0) for m in members or [] if cint(m, "isAdmin")]
        if admin:
            self.owner = admin[0]
            return
        self.bad("no owner in the member list, box deactivated itself")
        self.active = False
        if members:
            raise ValueError("device not bound")
        self.owner = 0

    def mqtt_login(self) -> None:
        d = json.loads(self.http("/v1/ubtechinc-im-manager/im/login", body='{"loginType": "IM","type": 1}', auth=True))["data"]
        for key in ("pubTopic", "subTopic", "clientId", "mqttUserName", "mqttPassword", "refreshToken"):
            if not isinstance(d.get(key), str) or not d[key]:
                self.bad(f"MQTT login without {key}")
        self.topics = d["pubTopic"], d["subTopic"]
        if self.client:
            self.client.disconnect()
            self.client.loop_stop()
            self.connected.clear()
        host = self.url.split("://", 1)[1].split(":")[0].split("/")[0]
        c = self.client = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id=d["clientId"], clean_session=True)
        c.username_pw_set(d["mqttUserName"], d["mqttPassword"])
        c.tls_set_context(self.tls)
        c.on_connect = lambda cl, u, f, rc, p=None: cl.subscribe(self.topics[1], qos=1)
        c.on_subscribe = lambda *a: self._online()
        c.on_disconnect = lambda *a: self.connected.clear()
        c.on_message = lambda cl, u, m: self._safely(m.payload)
        c.reconnect_delay_set(1, 5)
        c.connect_async(self.mqtt_host or host, 21000, keepalive=30)
        c.loop_start()

    def _online(self) -> None:
        self.connected.set()
        for kind in (0, 1, 2):
            threading.Thread(target=self._sync, args=(kind,), daemon=True).start()

    def _sync(self, kind: int) -> None:
        try:
            if kind == 0:
                d = json.loads(self.http("/catbox-server/app/box/config", f"?serialNumber={self.sn}&userId={self.owner}"))["data"]
                for key in ("configId", "controlBoardSwitch", "sensorSwitch", "lazyTime", "litterType", "offsetSeconds"):
                    if cint(d, key) is None:
                        self.bad(f"box config without number {key}")
                for lst, keys in (("lightTimeConfigList", ("openSwitch", "startTimeHour", "endTimeMinute")),
                                  ("disturbTimeConfigList", ("openSwitch", "startTimeHour", "endTimeMinute", "disturbTimeConfigId")),
                                  ("taskConfigList", ("openSwitch", "timeHour", "timeMinute", "timeTaskConfigId"))):
                    for item in d[lst]:
                        if any(cint(item, k) is None for k in keys):
                            self.bad(f"incomplete entry in {lst}")
                self.config, self.offset = d, cint(d, "offsetSeconds", 0)
            elif kind == 1:
                json.loads(self.http("/catbox-server/app/notify/config", f"?serialNumber={self.sn}"))["data"]
            else:
                cats = json.loads(self.http("/catbox-server/app/cat/info", f"?serialNumber={self.sn}&userId={self.owner}"))["data"]
                for c in cats:
                    if cint(c, "catInfoId") is None or not isinstance(c.get("weight"), (int, float)) or not isinstance(c.get("nickname"), str):
                        self.bad("incomplete cat entry")
                self.cats = cats
        except (urllib.error.URLError, OSError) as err:
            self.log(f"sync {kind} failed: {err}")

    def check_update(self) -> list:
        return json.loads(self.http("/v1/upgrade-rest/version/upgradable",
                                    "?productName=C10&moduleNames=main,ctrl&versionNames=v1.1.0.4,v1.1.0.4"))

    # -- MQTT -------------------------------------------------------------
    def _safely(self, payload: bytes) -> None:
        if self.held is not None:
            self.held.append(payload)
            return
        try:
            self._incoming(payload)
        except Exception as err:  # noqa: BLE001
            self.bad(f"unreadable message: {err!r}")

    def _incoming(self, payload: bytes) -> None:
        m = messages.parse(messages.IM_MESSAGE, payload)
        content = m.message_content
        for value, size, what in ((m.cid, 32, "cid"), (getattr(m, "from"), 16, "from"), (m.to, 16, "to"),
                                  (content.content_type, 16, "content_type"), (content.content.type_url, 64, "type_url"),
                                  (content.content.value, 257, "value")):
            if len(value) >= size:
                self.bad(f"{what} doesn't fit its {size}-byte buffer")
        if content.content_type == "receipt":
            r = messages.message_class("rosa.im.protobuf.ReceiptNotification")()
            r.ParseFromString(content.content.value)
            if content.content.type_url != "type.googleapis.com/rosa.im.protobuf.ReceiptNotification":
                self.bad("receipt with wrong type")
            with self.lock:
                if self.lose_receipts and m.cid in self.events:
                    self.lose_receipts -= 1
                    return
                self.events.pop(m.cid, None)
            return
        env, frame = risp.decode_mqtt_payload(payload)
        if frame is None:
            return
        raw = messages.parse(messages.COMMAND, env.body).data
        if not risp.verify_frame(frame, raw, risp.crc8):
            self.bad("wrong checksum")
            return
        self._command(env, frame)

    def _command(self, env, frame) -> None:
        ack, body = 0, b""
        if frame.cmd == 157:
            self.bad("server asked for a firmware update")
        elif frame.key == (2, 1021):
            body = b"" if self.bad_status else self._state_bytes()
            ack = 3 if self.bad_status == "refused" else 0
        elif frame.key == (2, 2535):
            kind = messages.parse(messages.COMMANDS[(2, 2535)]["rq"], frame.payload).config_type
            if kind <= 2:
                threading.Thread(target=self._sync, args=(kind,), daemon=True).start()
        elif frame.key == (2, 1019):
            rq = messages.parse(messages.COMMANDS[(2, 1019)]["rq"], frame.payload)
            ack = 0 if self.operate(rq.op_mode, rq.op_state) else 6
        else:
            return
        self._send(env.sender, risp.encode_frame(risp.RispFrame(
            dev=frame.dev, cmd=frame.cmd, attr=risp.Attr.REQACK, seq=frame.seq, payload=body, ack=ack), risp.crc8))
        if frame.key == (2, 1019) and not ack:
            self.push_state()

    def _send(self, to: str, frame: bytes, cid: str | None = None) -> None:
        command = messages.message_class(messages.COMMAND)(protype=1, data=frame).SerializeToString()
        if self.client:
            self.client.publish(self.topics[0], risp.encode_envelope(str(self.im_id), to, command, cid), qos=0)

    def _state_bytes(self) -> bytes:
        with self.lock:
            return messages.message_class(messages.COMMANDS[(2, 1021)]["ra"])(
                timestamp=int(time.time()), **self.state).SerializeToString()

    def push_state(self) -> None:
        self._send(str(self.owner), risp.encode_frame(risp.RispFrame(
            dev=2, cmd=1024, attr=risp.Attr.PUSH, seq=random.randrange(1, 9999), payload=self._state_bytes()), risp.crc8))

    # -- behaviour --------------------------------------------------------
    def blocked(self) -> bool:
        s = self.state
        return bool(s["toilet_state"] or s["foreign_state"] or s["lid_state"] or s["box_state"] or s["motor_state"])

    def operate(self, op: int, step: int) -> bool:
        with self.lock:
            s, mode = self.state, OP_TO_MODE.get(op)
            if mode is None or step not in (1, 2, 3):
                self.bad(f"unsupported command {op}/{step}")
                return False
            if step == 1:
                if s["w_mode"] or self.blocked():
                    return False
                s["w_mode"], s["w_state"], self.job_left = mode, 1, JOB_SECONDS[mode]
            elif s["w_mode"] != mode:
                return False
            elif step == 2:
                s["w_state"] = 3
            else:
                if self.blocked():
                    return False
                s["w_state"] = 1
            return True

    def set(self, **changes) -> None:
        with self.lock:
            self.state.update(changes)
            if self.blocked() and self.state["w_mode"] and self.state["w_state"] == 1:
                self.state["w_state"] = 3   # the drum stops by itself
        self.push_state()

    def cat_enters(self) -> None:
        self.auto_clean_at = None
        self.set(toilet_state=1, weigh_state=1)

    def cat_leaves(self, weight: float, duration: int) -> int:
        self.set(toilet_state=0, weigh_state=0)
        near = [c for c in self.cats if abs(c["weight"] - weight) <= 0.4]
        cat = min(near, key=lambda c: abs(c["weight"] - weight))["catInfoId"] if near else 0
        self.event(3 if cat else 21, cat_id=cat, duration=duration, weight=weight)
        if self.config.get("sensorSwitch"):
            self.auto_clean_at = time.time() + self.config["lazyTime"] / self.speed
        return cat

    def event(self, event_type: int, cat_id=0, duration=0, weight=0.0, ts=None, kind=0) -> str:
        if not ts:   # the clock has one-second steps; two events never share one
            ts = self.last_ts = max(int(time.time()) * 1000, self.last_ts + 1000)
        body = WorkEvent(sn=self.sn, timestamp=ts, type=kind, event_type=event_type, user_id=self.owner, cat_id=cat_id,
                         duration=duration, weight=weight, version="main_v1.1.0.4").SerializeToString()
        cid = f"{ts:013d}+{random.randrange(10 ** 6):06d}"
        frame = risp.encode_frame(risp.RispFrame(dev=2, cmd=1025, attr=risp.Attr.PUSH, seq=random.randrange(1, 9999), payload=body), risp.crc8)
        with self.lock:
            self.events[cid] = [frame, 0.0]
        self._resend()
        return cid

    def _resend(self) -> None:
        if not self.connected.is_set():
            return
        with self.lock:
            due = [(cid, e) for cid, e in self.events.items() if time.time() - e[1] >= self.resend]
            for _, e in due:
                e[1] = time.time()
        for cid, e in due:
            self.sent_count += 1
            self._send(SERVER_ID, e[0], cid)

    def press_child_lock(self, on: bool) -> None:
        self.http("/catbox-server/box/config/switch/board/update", body=json.dumps(
            {"serialNumber": self.sn, "configId": 1, "controlBoardSwitch": int(on)}))

    def tick(self, dt: float) -> None:
        self._resend()
        done = None
        with self.lock:
            if self.state["w_mode"] and self.state["w_state"] == 1:
                self.job_left -= dt * self.speed
                if self.job_left <= 0:
                    done, self.state["w_mode"], self.state["w_state"] = self.state["w_mode"], 0, 0
            start = self.auto_clean_at and time.time() >= self.auto_clean_at
        if done:
            self.push_state()
            self.event({2: 31 if self.auto_job else 47, 3: 51, 4: 49}[done])
            self.auto_job = False
        if start:
            self.auto_clean_at = None
            if self.operate(1, 1):
                self.auto_job = True
                self.push_state()

    # -- Bluetooth pairing ------------------------------------------------
    def bluetooth(self, write: bytes) -> bytes | None:
        """One characteristic write in, one notification out.

        The firmware looks at each write on its own and never joins split messages, so
        anything that isn't a complete message is dropped without an answer.
        """
        text = write[2:].decode("utf-8", "replace")
        if len(write) > 182:
            self.bad("Bluetooth write is longer than one packet can be on every phone or computer")
        if not text.startswith(("WIFI:T:", "BIND:U:", "NOTIFY:U:")):
            return None
        if int.from_bytes(write[:2], "big") != len(write) - 2:
            self.bad("wrong Bluetooth length prefix")
        try:
            if text.startswith("WIFI"):
                return self._pair_wifi(text)
            if text.startswith("BIND"):
                self.new_owner = int(text[7:].strip("\f"))
                access = json.loads(self.http("/user-service-rest/v2/robot/common/bind/accessId",
                                              f"?bindUserId={self.new_owner}"))["data"]
                return self._ble(f"BIND:C:0\fAC:{access}\f")
        except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as err:
            self.log(f"pairing failed: {err!r}")
            return self._ble(text.split(":")[0] + ":C:1\f")
        result = re.fullmatch(r"NOTIFY:U:(\d+)\fC:(\d+)\f", text)
        if result and result[2] == "0":
            self.owner, self.active = int(result[1]), True
        return self._ble(f"NOTIFY:C:{result[2] if result else 1}\f")

    def _pair_wifi(self, text: str) -> bytes:
        f = re.fullmatch(r"WIFI:T:([^\f]*)\fS:([^\f]+)\fP:([^\f]*)\fURL:([^\f]+)\f", text)
        if not f:
            return self._ble("WIFI:C:1\f")
        old, self.url = self.url, f[4]
        try:   # the box logs in to the new server before it answers: owner list and MQTT details included
            self._boot()
        except Exception:
            self.url = old
            raise
        return self._ble(f"WIFI:C:0\fSN:{self.sn}\f")

    @staticmethod
    def _ble(text: str) -> bytes:
        return len(text.encode()).to_bytes(2, "big") + text.encode()

    # -- life cycle -------------------------------------------------------
    def run(self) -> None:
        last = time.time()
        while not self.stopping.wait(0.1):
            now = time.time()
            self.tick(now - last)
            last = now

    def start(self) -> None:
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self) -> None:
        self.stopping.set()
        if self.client:
            self.client.disconnect()
            self.client.loop_stop()
