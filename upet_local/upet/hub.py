"""Keeps track of each box: live state, commands, events and settings sync."""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from contextlib import contextmanager

from . import config, forms, proto
from .bus import Bus
from .events import IDENTIFIED
from .store import Store

log = logging.getLogger("upet.hub")

# Mode and state values the C10 v1.1.0.4 firmware accepts. Everything else is refused here.
ACTIONS = {"clean": 1, "empty": 2, "flatten": 3}
STEPS = {"start": 1, "pause": 2, "resume": 3}
WORK_MODES = {0: "idle", 1: "reset", 2: "clean", 3: "flatten", 4: "empty"}
WORK_STATES = {0: "idle", 1: "running", 2: "blocked", 3: "paused"}
RUNNING = 1
CONFIG, NOTIFY, CATS = 0, 1, 2   # settings-sync types in the firmware
LOCAL_SETTINGS = {"name", "bin_capacity"}   # of no interest to the box
ACK_TIMEOUT = 8


class CommandError(Exception):
    pass


class Live:
    """In-memory state for one box."""

    def __init__(self):
        self.online = False
        self.state: dict | None = None
        self.seq = secrets.randbelow(20000)
        self.waiting: dict[int, tuple[int, asyncio.Future]] = {}
        self.wanted = {CONFIG: 1, NOTIFY: 1, CATS: 1}   # version we want the box to have
        self.served = {CONFIG: 0, NOTIFY: 0, CATS: 0}   # version it last downloaded
        self.syncing = False
        self.missed = 0
        self.waking = False
        self.login_at = 0.0
        self.unconfirmed: str | None = None   # a start the box never confirmed


class Hub:
    def __init__(self, store: Store, mqtt_password: str = ""):
        self.store = store
        self.live: dict[str, Live] = {}
        self.bus = Bus(mqtt_password, self._message, self._all_offline, self._bus_ready)
        self.listeners: set[asyncio.Queue] = set()
        self.tasks: set[asyncio.Task] = set()

    def spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def get(self, sn: str) -> Live:
        return self.live.setdefault(sn, Live())

    def mode(self, sn: str) -> str | None:
        state = self.get(sn).state
        return WORK_MODES.get(state["mode"], "unknown") if state else None

    @contextmanager
    def listener(self):
        """A queue that gets an entry whenever something changed."""
        queue = asyncio.Queue()
        self.listeners.add(queue)
        try:
            yield queue
        finally:
            self.listeners.discard(queue)

    def changed(self) -> None:
        for q in self.listeners:
            if q.empty():
                q.put_nowait(True)

    # -- connection -------------------------------------------------------
    # Mosquitto doesn't tell us who is connected, so a box counts as online while it answers.
    def _online(self, sn: str) -> None:
        live = self.get(sn)
        live.missed = 0
        if not live.online:
            log.info("%s is online", sn)
            live.online = True
            self.spawn(self._greet(sn))
            self.changed()

    def _offline(self, sn: str) -> None:
        live = self.get(sn)
        for _, future in live.waiting.values():
            if not future.done():
                future.set_exception(CommandError("The box went offline."))
        if live.online:
            log.info("%s is offline", sn)
            live.online, live.state = False, None   # old readings would be misleading
            self.changed()

    def _all_offline(self) -> None:
        for sn in self.live:
            self._offline(sn)

    def _bus_ready(self) -> None:
        for box in self.store.boxes():
            self.spawn(self.poll(box["sn"]))

    async def poll(self, sn: str) -> None:
        live = self.get(sn)
        try:
            await self.refresh(sn, timeout=min(ACK_TIMEOUT, 2 * config.POLL_SECONDS))
        except CommandError:
            live.missed += 1
            if live.missed >= 2:
                self._offline(sn)

    def wake(self, sn: str) -> None:
        """The box just asked for its MQTT login, so it will be listening any moment."""
        self.get(sn).login_at = time.time()
        self.spawn(self._wake(sn))

    async def _wake(self, sn: str) -> None:
        live = self.get(sn)
        if live.waking:
            return
        live.waking = True
        try:
            for wait in (1, 1, 2, 3, 5, 8):
                await asyncio.sleep(wait)
                try:
                    await self.refresh(sn, timeout=2)
                    break
                except CommandError:
                    pass
        finally:
            live.waking = False

    async def _greet(self, sn: str) -> None:
        if not self.get(sn).state:
            await self.poll(sn)
        await self._sync(sn)

    # -- incoming ---------------------------------------------------------
    def _message(self, sn: str, payload: bytes) -> None:
        try:
            if not self.store.box(sn):
                return
            env = proto.decode_envelope(payload)
            if env.content_type != "custom":
                return
            frame = proto.unwrap_frame(env)
            if frame:
                self._frame(sn, frame)
            self.store.update_box(sn, last_seen=time.time())
        except Exception as err:   # one bad message must never stop the others
            # No receipt: the box keeps the message and tries again.
            log.warning("unreadable message from %s: %s", sn, err)
            return
        self._online(sn)
        if env.cid and len(env.to) <= 15 and len(env.sender) <= 15:
            self.spawn(self.bus.send(sn, proto.receipt(env.to or "110103", env.sender, env.cid)))

    def _frame(self, sn: str, frame: proto.Frame) -> None:
        live = self.get(sn)
        if frame.dev != proto.DEV_MAIN:
            return
        if frame.cmd == proto.CMD_STATE_PUSH or (frame.cmd == proto.CMD_ALL_STATE and frame.ack == 0):
            if frame.payload:   # an empty report would read as "idle, no cat"
                live.state = proto.decode_state(frame.payload)
                self._stop_late_start(sn, reply=frame.cmd == proto.CMD_ALL_STATE)
                self.changed()
        elif frame.cmd == proto.CMD_EVENT:
            self._event(sn, proto.decode_event(frame.payload))
        waiting = live.waiting.get(frame.seq)
        if waiting and waiting[0] == frame.cmd and frame.attr == proto.ATTR_ACK and not waiting[1].done():
            waiting[1].set_result(frame)

    def _stop_late_start(self, sn: str, reply: bool) -> None:
        """A start that timed out may still arrive later, long after the sensors were checked."""
        live = self.get(sn)
        if not live.unconfirmed:
            return
        if self.mode(sn) == live.unconfirmed:
            if live.state["state"] == RUNNING:
                log.warning("%s started late, pausing it", sn)
                self.spawn(self._pause_late_start(sn, live.unconfirmed))
        elif reply:   # messages arrive in order, so the start didn't take effect
            live.unconfirmed = None

    async def _pause_late_start(self, sn: str, action: str) -> None:
        try:
            await self.request(sn, proto.CMD_OPERATE, proto.operate(ACTIONS[action], STEPS["pause"]))
            self.get(sn).unconfirmed = None
        except CommandError as err:
            log.warning("couldn't pause %s, trying again with its next status: %s", sn, err)

    def _event(self, sn: str, event: dict) -> None:
        if event["version"]:
            self.store.update_box(sn, version=event["version"])
        if not self.store.add_event(sn, event):
            return
        if event["event_type"] == IDENTIFIED and event["type"] == 0 and event["cat_id"]:
            cat = self.store.one("SELECT * FROM cats WHERE id=?", event["cat_id"])
            if cat and cat["follow"] and event["weight"] > 0:
                self.store.update_cat(cat["id"], weight=round(cat["weight"] * .8 + event["weight"] * .2, 2))
                self.invalidate(CATS)
        self.changed()

    # -- outgoing ---------------------------------------------------------
    async def request(self, sn: str, cmd: int, payload: bytes = b"",
                      timeout: float = ACK_TIMEOUT) -> proto.Frame:
        box, live = self.store.box(sn), self.get(sn)
        live.seq = live.seq % 30000 + 1
        seq = live.seq
        frame = proto.Frame(proto.DEV_MAIN, cmd, proto.ATTR_REQUEST, seq, payload)
        sender = str(box["owner_id"] or 0)
        future = asyncio.get_running_loop().create_future()
        live.waiting[seq] = (cmd, future)
        try:
            # QoS 0 for jobs: a broker must never store a start and deliver it later.
            if not await self.bus.send(sn, proto.wrap_frame(sender, str(box["im_id"]), frame),
                                       qos=0 if cmd == proto.CMD_OPERATE else 1):
                raise CommandError("The MQTT server isn't reachable.")
            return await asyncio.wait_for(future, timeout)
        except TimeoutError:
            raise CommandError("The box didn't answer in time.") from None
        finally:
            live.waiting.pop(seq, None)

    async def refresh(self, sn: str, timeout: float = ACK_TIMEOUT) -> None:
        answer = await self.request(sn, proto.CMD_ALL_STATE, timeout=timeout)
        if answer.ack or not answer.payload:
            raise CommandError("The box didn't report its sensors.")

    async def operate(self, sn: str, action: str, step: str) -> None:
        live = self.get(sn)
        if not live.online:
            raise CommandError("The box is offline.")
        if step in ("start", "resume"):
            await self.refresh(sn)   # decide on the current state, not a remembered one
            reason = blocker(live.state)
            if reason:
                raise CommandError(reason)
        mode = self.mode(sn)
        if step == "start" and mode != "idle":
            raise CommandError("The box is already busy.")
        if step != "start" and mode != action:
            raise CommandError("That job is no longer running.")
        if step == "resume" and live.state["state"] == RUNNING:
            raise CommandError("That job is already running.")
        live.unconfirmed = action if step != "pause" else None
        try:
            answer = await self.request(sn, proto.CMD_OPERATE, proto.operate(ACTIONS[action], STEPS[step]))
        except CommandError as err:
            if step == "pause":
                raise
            raise CommandError(f"{err} If the job starts late, it is paused automatically.") from None
        live.unconfirmed = None
        if answer.ack:
            raise CommandError("The box refused the command. Check its status and try again.")

    # -- settings sync ----------------------------------------------------
    def change_settings(self, box: dict, data: dict) -> None:
        name = forms.text(data, "name", 24, True) if "name" in data else box["name"]
        settings = forms.box_settings(box["config"], {k: v for k, v in data.items() if k != "name"})
        self.store.update_box(box["sn"], name=name, config=settings)
        if set(data) - LOCAL_SETTINGS:
            self.invalidate(CONFIG, box["sn"])
        self.changed()

    def reset(self) -> None:
        """After a restore: asks every box for its state again, which also sends its settings."""
        self._all_offline()
        self.live.clear()
        self._bus_ready()

    def invalidate(self, kind: int, sn: str | None = None) -> None:
        for box in self.store.boxes():
            if sn in (None, box["sn"]):
                live = self.get(box["sn"])
                live.wanted[kind] += 1
                if live.online:
                    self.spawn(self._sync(box["sn"]))
        self.changed()

    def mark_served(self, sn: str, kind: int, version: int) -> None:
        self.get(sn).served[kind] = version
        self.changed()

    def pending(self, sn: str) -> bool:
        live = self.get(sn)
        return any(live.served[k] < live.wanted[k] for k in (CONFIG, CATS))

    async def _sync(self, sn: str) -> None:
        """Tell the box which settings changed until it has downloaded them."""
        live = self.get(sn)
        if live.syncing:
            return
        live.syncing = True
        try:
            for wait in (1, 2, 4, 8, 16):
                stale = [k for k in live.wanted if live.served[k] < live.wanted[k]]
                if not stale or not live.online:
                    return
                for kind in stale:
                    await self.request(sn, proto.CMD_CONFIG_CHANGED, proto.f_int(1, kind))
                await asyncio.sleep(wait)
        except CommandError as err:
            log.info("settings sync with %s will be retried: %s", sn, err)
        finally:
            live.syncing = False

    async def housekeeping(self) -> None:
        offset = self.store.utc_offset()
        while True:
            await asyncio.sleep(config.POLL_SECONDS)
            try:
                if self.store.utc_offset() != offset:   # daylight saving time changed
                    offset = self.store.utc_offset()
                    self.invalidate(CONFIG)
                if self.bus.client:
                    await asyncio.gather(*(self._check(b["sn"]) for b in self.store.boxes()))
            except Exception:
                log.exception("check failed, trying again")

    async def _check(self, sn: str) -> None:
        await self.poll(sn)
        if self.get(sn).online:
            await self._sync(sn)


def blocker(state: dict | None) -> str | None:
    """Why the drum must not start turning now, if anything speaks against it."""
    if not state:
        return "The box hasn't reported its status yet."
    # Any value other than 0 counts, in case the firmware uses more than we know of.
    if state["toilet"]:
        return "A cat is in the box."
    if state["foreign"]:
        return "A cat is right next to the box."
    if state["weigh"]:
        return "There's a load on the scale. A cat may be in the box."
    if state["lid"]:
        return "The cover is open."
    if state["box"]:
        return "The drum isn't in place."
    if state["motor"]:
        return "The drum is stuck. Free it first."
    if state["update"]:
        return "The box is updating."
    return None


def problems(state: dict | None) -> list[str]:
    if not state:
        return []
    out = []
    if state["lid"] == 1:
        out.append("The cover is open.")
    if state["box"] == 1:
        out.append("The drum isn't in place.")
    if state["motor"]:
        out.append({1: "The drum is stuck at the start position.", 2: "The drum is stuck in the litter area.",
                    3: "The drum is stuck in the rotating section.",
                    4: "The drum is stuck at the waste bin."}.get(state["motor"], "The drum is stuck."))
    if state["weigh_sensor"] == 1:
        out.append("The scale is faulty. Visits aren't recorded and auto clean is off.")
    elif state["weigh"] == 1 and state["toilet"] != 1:
        out.append("There's an unusual load on the scale.")
    return out
