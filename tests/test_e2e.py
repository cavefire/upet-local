"""The whole stack: simulated box <-> cloud replacement and Mosquitto <-> web API."""
import asyncio
import base64
import io
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import aiohttp
import paho.mqtt.client as paho
import pytest

import ha_client
from box import SimBox

WEB, BOX_URL, MQTT = "http://app:8080", "https://app:8443", "app"
AFTER_RESTART = os.environ.get("PHASE") == "after-restart"
first = pytest.mark.skipif(AFTER_RESTART, reason="first phase")
second = pytest.mark.skipif(not AFTER_RESTART, reason="after the restart")


def api(method, path, body=None, headers=None):
    # The web interface only answers to IP addresses and known names.
    h = {"X-Upet": "1", "Host": "localhost", **(headers or {})}
    req = urllib.request.Request(WEB + path, method=method, headers=h,
                                 data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def state(sn):
    return next((b for b in api("GET", "/api/state")[1]["boxes"] if b["sn"] == sn), None)


def until(check, timeout=15, what="condition"):
    end = time.time() + timeout
    while time.time() < end:
        value = check()
        if value:
            return value
        time.sleep(.1)
    pytest.fail(f"timed out waiting for {what}")


def ble(box, text):
    out = box.bluetooth(len(text.encode()).to_bytes(2, "big") + text.encode())
    return out and out[2:].decode()


def pair(box):
    assert ble(box, f"WIFI:T:WPA2\fS:Home\fP:secret\fURL:{BOX_URL}\f") == f"WIFI:C:0\fSN:{box.sn}\f"
    assert ble(box, "BIND:U:100001\f").startswith("BIND:C:0\fAC:")
    assert ble(box, "NOTIFY:U:100001\fC:0\f") == "NOTIFY:C:0\f"


@pytest.fixture(scope="module")
def box():
    b = SimBox(speed=30, resend=1.5, mqtt_host=MQTT)
    b.start()
    if AFTER_RESTART:
        b.url, b.owner = BOX_URL, 100001
        b.boot()
    else:
        pair(b)
    until(lambda: (s := state(b.sn)) and s["online"], what="box online")
    until(lambda: b.config and not state(b.sn)["sync_pending"], what="settings sync")
    yield b
    b.stop()


@pytest.fixture(autouse=True)
def no_violations(request):
    yield
    if "box" in request.fixturenames:
        assert request.getfixturevalue("box").violations == []


def act(box, action, step="start", **extra):
    return api("POST", f"/api/boxes/{box.sn}/action", {"action": action, "step": step, **extra})


def idle(box):
    until(lambda: state(box.sn)["mode"] == "idle", what="idle")


@first
def test_starts_empty_and_pairs():
    assert api("GET", "/api/state")[1]["boxes"] == []


@first
def test_box_logs_in_and_gets_no_updates(box):
    assert box.active and box.check_update() == []
    assert state(box.sn)["mode"] == "idle"


@first
def test_cats_reach_the_box(box):
    for name, kg in (("Mia", 3.9), ("Leo", 5.6)):
        assert api("POST", "/api/cats", {"name": name, "weight": kg})[0] == 200
    until(lambda: [c["nickname"] for c in box.cats] == ["Mia", "Leo"], what="cats on the box")


@first
def test_every_setting_reaches_the_box(box):
    assert api("POST", "/api/timezone", {"timezone": "Asia/Kolkata"})[0] == 200
    status, _ = api("PATCH", f"/api/boxes/{box.sn}", {
        "auto_clean": False, "clean_delay_min": 25, "child_lock": True, "shake_mode": True,
        "quiet": {"on": True, "start": "23:15", "end": "06:45"}, "light_off": {"on": True, "start": "21:00", "end": "08:30"},
        "schedule": [{"on": True, "time": "18:30"}, {"on": False, "time": "07:05"}]})
    assert status == 200
    c = until(lambda: box.config.get("lazyTime") == 1500 and box.config, what="new settings")
    assert (c["sensorSwitch"], c["controlBoardSwitch"], c["litterType"]) == (0, 1, 1)
    assert (box.offset, c["gmtTimezone"], c["dst"]) == (19800, "GMT+05:30", 0)
    q = c["disturbTimeConfigList"][0]
    assert (q["openSwitch"], q["startTimeHour"], q["startTimeMinute"], q["endTimeHour"], q["endTimeMinute"]) == (1, 23, 15, 6, 45)
    assert [(t["timeHour"], t["timeMinute"], t["openSwitch"]) for t in c["taskConfigList"]] == [(7, 5, 0), (18, 30, 1)]
    until(lambda: not state(box.sn)["sync_pending"], what="sync flag")


@first
def test_child_lock_changed_on_the_box_shows_up(box):
    box.press_child_lock(False)
    until(lambda: state(box.sn)["config"]["child_lock"] is False)


def last_job():
    done = [e for e in api("GET", "/api/events")[1]["events"] if e["job"]]
    return done and (done[0]["kind"], done[0]["job"])


@first
def test_clean_pause_resume_finish(box):
    assert act(box, "clean")[0] == 200
    until(lambda: state(box.sn)["state"] == "running")
    assert act(box, "clean")[0] == 409, "a second start is refused"
    assert act(box, "flatten", "pause")[0] == 409, "pausing a different job is refused"
    assert act(box, "clean", "pause")[0] == 200
    until(lambda: state(box.sn)["state"] == "paused")
    time.sleep(.5)
    assert state(box.sn)["state"] == "paused"
    assert act(box, "clean", "resume")[0] == 200
    idle(box)
    until(lambda: state(box.sn)["last_cleaned"], what="cleaning in the history")
    assert last_job() == ("cleaned", "manual")


@first
def test_flatten(box):
    assert act(box, "flatten")[0] == 200
    until(lambda: state(box.sn)["mode"] == "flatten")
    idle(box)
    until(lambda: last_job() == ("other", "flattened"))


@first
def test_emptying_needs_confirmation(box):
    assert act(box, "empty")[0] == 400
    assert box.state["w_mode"] == 0
    assert act(box, "empty", confirm=True)[0] == 200
    until(lambda: state(box.sn)["mode"] == "empty")
    idle(box)
    until(lambda: last_job() == ("other", "emptied"))


@first
@pytest.mark.parametrize("sensor", ["toilet_state", "foreign_state", "weigh_state", "lid_state", "box_state", "motor_state"])
def test_nothing_starts_while_something_is_in_the_way(box, sensor):
    box.set(**{sensor: 1})
    for action in ("clean", "flatten", "empty"):
        status, body = act(box, action, confirm=True)
        assert status == 409 and body["error"]
    assert box.state["w_mode"] == 0
    box.set(**{sensor: 0})


@first
def test_current_sensor_is_checked_not_the_remembered_one(box):
    box.state["toilet_state"] = 1    # changed without telling the server
    status, body = act(box, "clean")
    assert (status, body["error"]) == (409, "A cat is in the box.")
    box.set(toilet_state=0)


@first
@pytest.mark.parametrize("reply", ["empty", "refused"])
def test_no_start_without_a_real_sensor_report(box, reply):
    box.bad_status = reply
    try:
        assert act(box, "clean")[0] == 409
        assert box.state["w_mode"] == 0
    finally:
        box.bad_status = None


@first
def test_start_that_arrives_late_is_paused(box):
    real, box.held = box._command, None

    def hold_start(env, frame):   # the status check still works, then the connection stalls
        if frame.cmd == 1019 and box.held is None:
            box.held = []
            late.append((env, frame))
        else:
            real(env, frame)
    late = []
    box._command = hold_start
    status, answer = act(box, "flatten")
    assert status == 409 and "paused automatically" in answer["error"]
    held, box.held, box._command = box.held, None, real
    real(*late[0])
    for message in held:
        box._safely(message)
    until(lambda: box.state["w_state"] == 3, what="automatic pause")
    until(lambda: state(box.sn)["online"] and state(box.sn)["state"] == "paused", what="paused in the interface")
    assert act(box, "flatten", "resume")[0] == 200
    idle(box)


@first
def test_cat_entering_pauses_the_drum(box):
    assert act(box, "clean")[0] == 200
    box.cat_enters()
    until(lambda: (s := state(box.sn))["state"] == "paused" and s["cat_inside"])
    assert act(box, "clean", "resume")[0] == 409
    box.set(toilet_state=0, weigh_state=0)
    assert act(box, "clean", "resume")[0] == 200
    idle(box)


@first
def test_visits_are_stored_once_even_when_receipts_get_lost(box):
    box.lose_receipts = 2
    before = box.sent_count
    box.cat_enters()
    assert box.cat_leaves(3.95, 80) == 1
    until(lambda: not box.events, what="receipt")
    assert box.sent_count - before == 3
    mia, leo = api("GET", "/api/state")[1]["cats"]
    assert (mia["today"], mia["last"]["weight"], mia["last"]["duration"], leo["today"]) == (1, 3.95, 80, 0)
    assert state(box.sn)["bin"]["count"] == 1


@first
def test_unidentified_visit_can_be_assigned(box):
    box.cat_enters()
    assert box.cat_leaves(1.2, 30) == 0
    visit = until(lambda: next((e for e in api("GET", "/api/events")[1]["events"] if e["event_type"] == 21), None))
    assert api("PATCH", f"/api/events/{visit['id']}", {"cat_id": 2})[0] == 200
    assert api("GET", "/api/state")[1]["cats"][1]["today"] == 1


@first
def test_weight_follows_the_cat_when_enabled(box):
    api("PATCH", "/api/cats/2", {"follow": True})
    box.cat_enters()
    box.cat_leaves(5.8, 60)
    until(lambda: abs(api("GET", "/api/state")[1]["cats"][1]["weight"] - 5.64) < .001, what="weight update")
    until(lambda: any(abs(c["weight"] - 5.64) < .001 for c in box.cats), what="weight on the box")


@first
def test_auto_clean_runs_after_a_visit(box):
    api("PATCH", f"/api/boxes/{box.sn}", {"auto_clean": True, "clean_delay_min": 1})
    until(lambda: box.config.get("sensorSwitch") == 1)
    box.cat_enters()
    box.cat_leaves(4.0, 60)
    until(lambda: state(box.sn)["mode"] == "clean", what="auto clean")
    idle(box)


@first
def test_bin_counter_resets(box):
    assert state(box.sn)["bin"]["count"] > 0
    api("POST", f"/api/boxes/{box.sn}/bin-emptied")
    assert state(box.sn)["bin"]["count"] == 0


@first
def test_largest_possible_replies_still_fit_the_box(box):
    for _ in range(8):
        assert api("POST", "/api/cats", {"name": "ÄÖÜ猫" * 6, "weight": 19.99, "notes": "x" * 500})[0] == 200
    assert api("POST", "/api/cats", {"name": "one more", "weight": 4})[0] == 400
    until(lambda: len(box.cats) == 10, what="ten cats")
    ids = [c["catInfoId"] for c in box.cats][2:]
    api("PATCH", f"/api/boxes/{box.sn}", {"name": "猫" * 24, "schedule": [{"on": True, "time": f"{h:02d}:59"} for h in range(10, 20)]})
    until(lambda: len(box.config["taskConfigList"]) == 10, what="ten schedule entries")
    for i in ids:
        assert api("DELETE", f"/api/cats/{i}")[0] == 200
    until(lambda: len(box.cats) == 2)


@first
@pytest.mark.parametrize("path,method,body", [
    ("/api/cats", "POST", {"name": "", "weight": 4}), ("/api/cats", "POST", {"name": "A", "weight": "4"}),
    ("/api/cats", "POST", {"name": "A", "weight": 99}), ("/api/cats", "POST", {"name": "A", "weight": 4, "birthday": "soon"}),
    ("/api/timezone", "POST", {"timezone": "../etc/passwd"}), ("/api/pairing", "POST", {"host": "localhost"}),
    ("/api/pairing", "POST", {"host": "127.0.0.1"}), ("/api/events?days=x", "GET", None)])
def test_bad_input_is_explained(path, method, body):
    status, answer = api(method, path, body)
    assert status == 400 and answer["error"]


@first
@pytest.mark.parametrize("change", [{"quiet": {"on": True, "start": "25:00", "end": "06:00"}}, {"clean_delay_min": 0},
                                    {"nope": 1}, {"child_lock": 1}, {"schedule": [{"on": True, "time": "07:00"}] * 2}])
def test_bad_settings_are_refused(box, change):
    assert api("PATCH", f"/api/boxes/{box.sn}", change)[0] == 400


@first
def test_other_websites_cannot_send_commands(box):
    assert api("POST", f"/api/boxes/{box.sn}/action", {"action": "clean"}, {"X-Upet": ""})[0] == 403
    assert api("GET", "/api/state", headers={"Host": "evil.example"})[0] == 403


@first
def test_files_outside_the_web_folder_stay_private():
    for path in ("/../upet/config.py", "/%2e%2e/upet/config.py", "/etc/passwd"):
        assert api("GET", path)[0] == 404


@first
def test_pairing_check_finds_wrong_addresses():
    status, answer = api("POST", "/api/pairing", {"host": socket.gethostbyname("official")})
    assert status == 409 and "8443" in answer["error"]


@first
def test_mqtt_needs_the_right_password_and_keeps_boxes_apart(box):
    def connect(user, password, client_id):
        c, got = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id=client_id), {}
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        c.tls_set_context(ctx)
        c.username_pw_set(user, password)
        c.on_connect = lambda *a: got.update(rc=a[3])
        c.on_message = lambda *a: got.update(message=True)
        c.connect(MQTT, 21000)
        c.loop_start()
        until(lambda: "rc" in got)
        return c, got
    c, got = connect("box", "wrong", "X1")
    assert got["rc"].is_failure
    c.loop_stop()
    password = json.loads(Path("/mqtt/credentials.json").read_text())["box"]
    c, got = connect("box", password, "OTHERBOX1")
    assert not got["rc"].is_failure
    c.subscribe(f"upet/{box.sn}/down")
    c.subscribe("#")
    time.sleep(2.5)   # the server asks the box for its status every 2 seconds
    assert "message" not in got
    c.disconnect()
    c.loop_stop()


@first
def test_garbage_messages_do_not_stop_the_server(box):
    for junk in (b"", b"\x00", b"\xff" * 400, b"{}"):
        box.client.publish(box.topics[0], junk, qos=1)
    box.set(lid_state=1)
    until(lambda: state(box.sn)["problems"], what="the next status")
    box.set(lid_state=0)
    until(lambda: not state(box.sn)["problems"])


@first
def test_offline_box_is_noticed_and_catches_up(box):
    box.client.disconnect()
    box.client.loop_stop()
    box.connected.clear()
    box.event(3, cat_id=1, duration=50, weight=3.9, ts=int(time.time() - 3600) * 1000)
    until(lambda: not state(box.sn)["online"], 40, "offline")
    assert act(box, "clean") == (409, {"error": "The box is offline."})
    api("PATCH", f"/api/boxes/{box.sn}", {"clean_delay_min": 33})
    assert state(box.sn)["sync_pending"]
    n = len(api("GET", "/api/events")[1]["events"])
    box.boot()
    until(lambda: state(box.sn)["online"], what="back online")
    until(lambda: box.config["lazyTime"] == 33 * 60, what="settings changed while offline")
    until(lambda: len(api("GET", "/api/events")[1]["events"]) == n + 1, what="stored visit")


# -- import from the (simulated) official cloud ---------------------------------
OFFICIAL = "http://official:8070/control"
LOGIN = {"account": "demo@example.com", "password": "demo", "country": "DE", "region": "eu"}
SN = "FAE001UBT2OFFICIAL"


def control(**change):
    with urllib.request.urlopen(urllib.request.Request(OFFICIAL, data=json.dumps(change).encode()), timeout=10) as r:
        return json.loads(r.read())


def load(**change):
    status, answer = api("POST", "/api/import", {**LOGIN, **change})
    assert status == 200, answer
    return until(lambda: (s := api("GET", "/api/import")[1])["stage"] != "loading" and s, 30, "import")


def everything():
    return api("GET", "/api/events?days=730")[1]["events"]


@first
@pytest.mark.parametrize("change,message", [
    ({"password": "wrong"}, "password is wrong"), ({"account": "a@b.c"}, "No account")])
def test_import_explains_a_failed_sign_in(change, message):
    control(logins=[])
    before = api("GET", "/api/state")[1]["cats"]
    s = load(**change)
    assert s["stage"] == "error" and message in s["text"]
    if "password" in change:   # one real attempt only, so the account isn't locked
        assert control()["logins"] == [1, 0]
    assert api("GET", "/api/state")[1]["cats"] == before


@first
def test_import_explains_a_changed_app_key():
    control(key="a new one")
    s = load()
    control(key="simulated-key")
    assert s["stage"] == "error" and "app key" in s["text"]


@first
@pytest.mark.parametrize("change", [{"region": "moon"}, {"country": "Germany"}, {"password": ""}, {"account": ""}])
def test_import_checks_the_form(change):
    assert api("POST", "/api/import", {**LOGIN, **change})[0] == 400


@first
def test_import_that_loses_its_session_changes_nothing():
    n = len(everything())
    control(fail_after=9)
    s = load()
    control(fail_after=None)
    assert s["stage"] == "error" and "ended the session" in s["text"]
    assert len(everything()) == n and api("POST", "/api/import/apply", {"id": s.get("id"), "settings": True})[0] == 409


@first
def test_import_copies_everything_once(box):
    local, own = api("GET", "/api/state")[1]["cats"], len(everything())
    s = load()
    assert s["stage"] == "ready", s
    assert [(c["name"], c["known"], c["photo"]) for c in s["cats"]] == [
        ("Mia", True, True), ("Leo", True, False), ("<b>Zoë</b>", False, False)]
    assert s["cats"][2]["weight"] is None   # shown as missing, not made up
    found = s["boxes"][0]
    assert len(s["boxes"]) == 1 and found["sn"] == SN and not found["in_use"] and found["visits"] > 600
    assert "device Vacuum" in s["missing"] and "photo of Leo" in s["missing"] and "deodorizer" in s["missing"]
    assert time.time() - found["first"] / 1000 > 128 * 86400   # found behind a gap of several days
    assert s["cats"][0]["totals"] == [{"period": "year", "count": 12, "first": "2024-01"}] and s["cats"][1]["totals"] == []
    assert len(everything()) == own   # nothing saved before the user agrees

    status, r = api("POST", "/api/import/apply", {"id": s["id"], "settings": True})
    assert status == 200 and r["cats"] == 1 and r["visits"] == found["visits"] and r["cleanings"] == found["cleanings"]
    assert r["other"] == 1 and r["known"] == 0 and r["skipped_cats"] == []
    now = api("GET", "/api/state")[1]
    assert now["boxes"][0]["sn"] == box.sn   # the working box stays in front
    assert len(everything()) == own + r["visits"] + r["cleanings"] + 1
    cats = {c["name"]: c for c in now["cats"]}
    assert cats["Mia"]["id"] == local[0]["id"] and cats["Mia"]["weight"] == local[0]["weight"]
    assert cats["Mia"]["birthday"] == "2020-05-04" and cats["Leo"]["birthday"] == "2018-09-02"
    assert cats["<b>Zoë</b>"]["notes"] == "Breed: Siamese Cat"
    mine = [e for e in everything() if e["sn"] == SN]
    assert {e["cat_id"] for e in mine if e["kind"] == "visit"} == {cats["Mia"]["id"], cats["Leo"]["id"], 0}
    assert all(4.8 < e["weight"] < 6.2 for e in mine if e["cat_id"] == cats["Leo"]["id"])

    c = state(SN)["config"]
    assert (c["auto_clean"], c["clean_delay_min"], c["child_lock"], c["shake_mode"], c["bin_capacity"]) == (True, 15, True, False, 45)
    assert c["quiet"] == {"on": True, "start": "23:30", "end": "06:15"} and not c["light_off"]["on"]
    assert c["schedule"] == [{"on": True, "time": "09:05"}, {"on": False, "time": "18:00"}] and state(SN)["name"] == "Bathroom"

    months = api("GET", f"/api/cats/{cats['Mia']['id']}/months")[1]["months"]
    assert r["months"] == 12 and months[0] == {"month": "2024-01", "visits": 3, "weight": 3.9, "duration": 90.5}
    counted = [e for e in everything() if e["cat_id"] == cats["Mia"]["id"] and e["kind"] == "visit"]
    assert sum(m["visits"] for m in months[12:]) == len(counted) and all(3.6 < m["weight"] < 4.3 for m in months[12:])

    again = load()
    assert all(x["known"] for x in again["cats"])
    status, r2 = api("POST", "/api/import/apply", {"id": again["id"], "settings": False})
    assert (r2["cats"], r2["visits"], r2["cleanings"]) == (0, 0, 0) and r2["known"] == len(mine)
    assert control()["writes"] == 0
    until(lambda: len(box.cats) == 3, what="imported cat on the box")


@first
def test_imported_photo_and_original_data():
    mia, leo = api("GET", "/api/state")[1]["cats"][:2]
    with urllib.request.urlopen(urllib.request.Request(f"{WEB}/api/cats/{mia['id']}/photo", headers={"Host": "localhost"})) as r:
        assert r.headers["Content-Type"] == "image/png" and r.read(4) == b"\x89PNG"
    assert api("GET", f"/api/cats/{leo['id']}/photo")[0] == 404
    with urllib.request.urlopen(urllib.request.Request(f"{WEB}/api/import/archive", headers={"Host": "localhost"})) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    raw = z.read("official-data.json").decode()
    data = json.loads(raw)
    assert {"photos/cat-9001-profile.png", "photos/cat-9001-1.png"} < set(z.namelist())
    assert len(data["boxes"][SN]["visits"]) > 600 and data["cat_details"]["9001"]["health"][0]["alertMsg"] == "Weight dropped"
    assert len(data["cat_details"]["9001"]["statistics"]["year statistics"]) == 12
    assert data["cat_details"]["9001"]["averages"]["week averages"]["number"] == 3 and data["boxes"][SN]["visits reported"]["size"]
    assert control()["token"] not in raw and LOGIN["account"] not in raw and "simulated-key" not in raw


@first
def test_import_can_be_cancelled():
    s = load()
    assert api("DELETE", "/api/import")[0] == 200
    assert api("GET", "/api/import")[1] == {"stage": "none"}
    assert api("POST", "/api/import/apply", {"id": s["id"], "settings": True})[0] == 409


@first
def test_paired_a_second_time(box):
    pair(box)
    until(lambda: box.connected.is_set() and state(box.sn)["online"])
    assert [b["sn"] for b in api("GET", "/api/state")[1]["boxes"]] == [box.sn, SN]


@first
def test_split_bluetooth_messages_are_ignored_by_the_box(box):
    assert box.bluetooth(b"\x00\x40WIFI:T") is None


class Component:
    """The client of the Home Assistant component, in a thread of its own."""

    def __init__(self, key, host="app"):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.state = self.ended = None
        self.run(self._connect(host, key))

    def run(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(30)

    async def _connect(self, host, key):
        self.session = aiohttp.ClientSession()
        try:
            self.client = await ha_client.Client.connect(self.session, host, 8443, key)
        except Exception:
            await self.session.close()
            raise
        self.state = self.client.state
        self.ended = self.loop.create_task(self.client.listen(lambda s: setattr(self, "state", s)))

    def box(self, sn):
        return next(b for b in self.state["boxes"] if b["sn"] == sn)

    def cat(self, name):
        return next((c for c in self.state["cats"] if c["name"] == name), None)

    def send(self, command, **values):
        return self.run(self.client.send(command, **values))

    def close(self):
        self.run(self.client.close())
        self.run(self.session.close())


def link():
    return api("GET", "/api/homeassistant")[1]


@first
def test_home_assistant_needs_the_key():
    key = link()["key"]
    token, fingerprint = key[:32], key[32:]
    other = base64.urlsafe_b64encode(bytes(32)).decode().rstrip("=")
    for wrong in ("x" * 32 + fingerprint, token + other, token, ""):   # another token, another server, incomplete
        with pytest.raises(ha_client.WrongKey):
            Component(wrong)
    assert key not in json.dumps(api("GET", "/api/state")[1])
    assert not api("GET", "/api/state")[1]["homeassistant_connected"]


@first
def test_home_assistant(box):
    ha = Component(link()["key"])
    until(lambda: api("GET", "/api/state")[1]["homeassistant_connected"])
    mia, leo = ha.cat("Mia"), ha.cat("Leo")
    assert mia["photo"] and not leo["photo"]
    photo = ha.send("photo", cat=mia["id"])
    assert photo["type"] == "image/png" and base64.b64decode(photo["content"])[1:4] == b"PNG"
    with pytest.raises(ha_client.CommandFailed, match="no photo"):
        ha.send("photo", cat=leo["id"])

    until(lambda: ha.box(box.sn)["online"] and ha.box(box.sn)["mode"] == "idle")
    ha.send("clean", sn=box.sn)
    until(lambda: ha.box(box.sn)["mode"] == "clean" and ha.box(box.sn)["state"] == "running")
    ha.send("pause", sn=box.sn)
    until(lambda: ha.box(box.sn)["state"] == "paused")
    ha.send("resume", sn=box.sn)
    until(lambda: ha.box(box.sn)["state"] == "running")
    idle(box)
    until(lambda: ha.box(box.sn)["mode"] == "idle")
    with pytest.raises(ha_client.CommandFailed, match="Nothing is running"):
        ha.send("pause", sn=box.sn)

    box.set(toilet_state=1)
    until(lambda: ha.box(box.sn)["cat_inside"])
    with pytest.raises(ha_client.CommandFailed, match="A cat is in the box"):
        ha.send("clean", sn=box.sn)
    assert box.state["w_mode"] == 0, "never starts with a cat inside"
    box.set(toilet_state=0)
    until(lambda: not ha.box(box.sn)["cat_inside"])

    before = state(box.sn)["config"]
    ha.send("settings", sn=box.sn, change={"child_lock": not before["child_lock"], "clean_delay_min": 17})
    until(lambda: bool(box.config["controlBoardSwitch"]) != before["child_lock"], what="child lock in the box")
    until(lambda: ha.box(box.sn)["config"]["clean_delay_min"] == 17)
    ha.send("settings", sn=box.sn, change={k: before[k] for k in ("child_lock", "clean_delay_min")})
    until(lambda: state(box.sn)["config"] == before and not state(box.sn)["sync_pending"])

    for command, values in (("empty", {"sn": box.sn}), ("clean", {"sn": "nobody"}), ("clean", {}), ("settings", {"sn": box.sn, "change": 5}),
                            ("settings", {"sn": box.sn, "change": {"clean_delay_min": "x"}}),
                            ("settings", {"sn": box.sn, "change": {"name": "x"}}), ([], {"sn": box.sn})):
        with pytest.raises(ha_client.CommandFailed):
            ha.send(command, **values)
    assert box.state["w_mode"] == 0 and state(box.sn)["config"] == before

    api("POST", "/api/cats", {"name": "Guest", "weight": 9.0})
    guest = until(lambda: ha.cat("Guest"))
    api("DELETE", f"/api/cats/{guest['id']}")
    until(lambda: not ha.cat("Guest"))
    ha.close()
    until(lambda: not api("GET", "/api/state")[1]["homeassistant_connected"])


@first
def test_a_new_key_ends_the_old_one():
    old = link()["key"]
    ha = Component(old)
    assert api("POST", "/api/homeassistant/key")[0] == 200
    until(lambda: ha.ended.done(), what="the end of the connection")
    ha.run(ha.session.close())
    with pytest.raises(ha_client.WrongKey):
        Component(old)
    Component(link()["key"]).close()


def raw(method, path, body=None):
    req = urllib.request.Request(WEB + path, method=method, data=body, headers={"X-Upet": "1", "Host": "localhost"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


@first
def test_backup_and_restore(box):
    before = api("GET", "/api/state")[1]
    events, key = everything(), link()["key"]
    status, copy = raw("GET", "/api/backup")
    assert status == 200 and copy.startswith(b"SQLite format 3")
    for junk in (b"", b"nonsense", copy[:5000], copy[:4096] + bytes(len(copy) - 4096)):
        status, answer = raw("POST", "/api/backup", junk)
        assert status == 400 and b"Nothing was changed" in answer
    assert everything() == events

    api("DELETE", f"/api/cats/{before['cats'][0]['id']}")
    api("PATCH", f"/api/boxes/{box.sn}", {"name": "Changed"})
    assert raw("POST", "/api/backup", copy)[0] == 200
    after = api("GET", "/api/state")[1]
    assert [c["name"] for c in after["cats"]] == [c["name"] for c in before["cats"]] and after["cats"][0]["photo"]
    assert everything() == events and link()["key"] == key and state(box.sn)["name"] == before["boxes"][0]["name"]
    until(lambda: state(box.sn)["online"] and not state(box.sn)["sync_pending"], what="the box after the restore")
    assert act(box, "clean")[0] == 200
    idle(box)


@first
def test_health_and_security_headers():
    with urllib.request.urlopen(f"{WEB}/health") as r:
        assert json.loads(r.read())["ok"]
    req = urllib.request.Request(WEB + "/", headers={"Host": "localhost"})
    with urllib.request.urlopen(req) as r:
        page, policy = r.read().decode(), r.headers["Content-Security-Policy"]
    assert "default-src 'self'" in policy and "frame-ancestors 'none'" in policy
    script = re.search(r'src="\./(assets/[^"]+\.js)"', page)[1]
    with urllib.request.urlopen(urllib.request.Request(f"{WEB}/{script}", headers={"Host": "localhost"})) as r:
        assert "immutable" in r.headers["Cache-Control"] and "javascript" in r.headers["Content-Type"]


@second
def test_everything_survived_the_restart(box):
    Component(link()["key"]).close()
    s = api("GET", "/api/state")[1]
    assert [c["name"] for c in s["cats"]] == ["Mia", "Leo", "<b>Zoë</b>"] and s["cats"][0]["photo"] and s["archive"]
    assert state(box.sn)["config"]["clean_delay_min"] == 33 and box.config["lazyTime"] == 33 * 60
    assert len(api("GET", "/api/events")[1]["events"]) > 5
    assert act(box, "clean")[0] == 200
    idle(box)


@second
def test_box_can_be_removed_once_offline(box):
    assert api("DELETE", f"/api/boxes/{box.sn}")[0] == 409
    box.stop()
    until(lambda: not state(box.sn)["online"], 40, "offline")
    assert api("DELETE", f"/api/boxes/{box.sn}")[0] == 200
    assert [b["sn"] for b in api("GET", "/api/state")[1]["boxes"]] == [SN]
