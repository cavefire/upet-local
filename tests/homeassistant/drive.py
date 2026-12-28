"""Sets up the component in a real Home Assistant and uses it."""
import asyncio
import json
import sys
import time

import aiohttp

sys.path[:0] = ["/sim", "/tests"]
from box import SimBox  # noqa: E402

HA, APP = "http://ha:8123", "http://app:8080"
CLIENT = HA + "/"


def ble(box, text):
    return box.bluetooth(len(text.encode()).to_bytes(2, "big") + text.encode())


async def until(check, what, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if value := await check():
                print("ok:", what)
                return value
        except (aiohttp.ClientError, KeyError, StopIteration, TypeError):
            pass
        await asyncio.sleep(.2)
    raise SystemExit(f"FAILED: {what}")


def expect(condition, what):
    if not condition:
        raise SystemExit(f"FAILED: {what}")
    print("ok:", what)


class Test:
    async def app(self, method, path, body=None):
        async with self.http.request(method, APP + path, json=body, headers={"X-Upet": "1", "Host": "localhost"}) as r:
            return await r.json()

    async def ha(self, method, path, body=None, form=None):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        async with self.http.request(method, HA + path, json=body, data=form, headers=headers) as r:
            text = await r.text()
            try:
                return r.status, json.loads(text)
            except ValueError:
                return r.status, text

    async def ws(self, **message):
        async with self.http.ws_connect(HA + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": self.token})
            await ws.receive_json()
            await ws.send_json({"id": 1, **message})
            answer = await ws.receive_json()
            return answer["result"] if answer["success"] else answer["error"]["message"]

    async def state(self, name):
        states = {s["attributes"].get("friendly_name"): s for s in (await self.ha("GET", "/api/states"))[1]}
        return states[name]

    async def has(self, name, value):
        return (await self.state(name))["state"] == value

    async def call(self, service, name, **data):
        domain, action = service.split(".")
        entity = (await self.state(name))["entity_id"]
        return await self.ws(type="call_service", domain=domain, service=action, service_data={"entity_id": entity, **data})

    async def devices(self):
        return {d["name"]: d for d in await self.ws(type="config/device_registry/list")
                if any(i[0] == "upet_local" for i in d["identifiers"])}

    async def entry(self):
        return next((e for e in await self.ws(type="config_entries/get") if e["domain"] == "upet_local"), None)

    async def flow(self, body, path=""):
        return (await self.ha("POST", "/api/config/config_entries/flow" + path, body))[1]

    async def waiting_flow(self, source):
        flows = await self.ws(type="config_entries/flow/progress")
        return next((f for f in flows if f["handler"] == "upet_local" and f["context"]["source"] == source), None)

    async def photo(self):
        entity = await self.state("Mia Photo")
        async with self.http.get(HA + entity["attributes"]["entity_picture"]) as r:
            return await r.read() if r.status == 200 else None

    async def run(self):
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as self.http:
            await self.steps()

    async def steps(self):
        self.token = None
        box = SimBox(speed=20, resend=2, mqtt_host="app", log=lambda *a: None)
        box.start()
        for text in ("WIFI:T:WPA2\fS:H\fP:secretsecret\fURL:https://app:8443\f", "BIND:U:100001\f", "NOTIFY:U:100001\fC:0\f"):
            ble(box, text)
        await self.app("POST", "/api/cats", {"name": "Mia", "weight": 4.2})
        await self.app("POST", "/api/import", {"account": "demo@example.com", "password": "demo", "country": "DE", "region": "eu"})

        async def loaded():
            s = await self.app("GET", "/api/import")
            return s if s["stage"] not in ("loading", "idle") else None
        await self.app("POST", "/api/import/apply", {"id": (await until(loaded, "import"))["id"], "settings": False})
        sn = box.sn   # the import brings a second box
        await self.app("PATCH", f"/api/boxes/{sn}", {"name": "Test box"})

        async def ready():
            return (await self.ha("GET", "/api/onboarding"))[0] == 200
        await until(ready, "Home Assistant started", 90)
        code = (await self.ha("POST", "/api/onboarding/users", {
            "client_id": CLIENT, "name": "t", "username": "t", "password": "throwaway-test", "language": "en"}))[1]["auth_code"]
        self.token = (await self.ha("POST", "/auth/token", form={
            "grant_type": "authorization_code", "code": code, "client_id": CLIENT}))[1]["access_token"]

        # -- setup by hand
        link = await self.app("GET", "/api/homeassistant")
        details = {"host": "app", "port": 8443, "key": link["key"]}
        flow = await self.flow({"handler": "upet_local"})
        wrong = await self.flow({**details, "key": "x" * len(link["key"])}, "/" + flow["flow_id"])
        expect(wrong.get("errors") == {"base": "wrong_key"}, "a wrong key is explained")
        wrong = await self.flow({**details, "port": 1}, "/" + flow["flow_id"])
        expect(wrong.get("errors") == {"base": "cannot_connect"}, "a wrong address is explained")
        done = await self.flow(details, "/" + flow["flow_id"])
        expect(done.get("type") == "create_entry", "set up by hand")

        # -- devices
        async def cats():
            d = await self.devices()
            return d if "Mia" in d else None
        devices = await until(cats, "devices")
        box_device = next(d for d in devices.values() if d.get("serial_number") == sn)
        b = box_device["name"]
        parent = devices["Mia"].get("parent_device_id") or devices["Mia"].get("via_device_id")
        expect(parent == box_device["id"], "the cat is part of the box")
        for s in sorted((await self.ha("GET", "/api/states"))[1], key=lambda s: s["entity_id"]):
            if b in s["attributes"].get("friendly_name", "") or "Mia" in s["attributes"].get("friendly_name", ""):
                print(f"   {s['entity_id']:58} {s['state'][:32]:32} {s['attributes']['friendly_name']}")
        await until(lambda: self.has(f"{b} Status", "idle"), "status")
        expect(float((await self.state("Mia Weight"))["state"]) > 2, "weight of the cat")

        # -- control
        await self.call("button.press", f"{b} Clean")
        await until(lambda: self.has(f"{b} Status", "cleaning"), "cleaning")
        await self.call("button.press", f"{b} Pause")
        await until(lambda: self.has(f"{b} Status", "paused"), "paused")
        await self.call("button.press", f"{b} Resume")
        await until(lambda: self.has(f"{b} Status", "idle"), "finished")
        box.set(toilet_state=1)
        await until(lambda: self.has(f"{b} Cat inside", "on"), "cat inside")
        refused = await self.call("button.press", f"{b} Clean")
        expect("A cat is in the box" in str(refused) and box.state["w_mode"] == 0, "a cleaning with a cat inside is refused, with the reason")
        box.set(toilet_state=0)
        await until(lambda: self.has(f"{b} Cat inside", "off"), "cat gone")
        await self.call("switch.turn_on", f"{b} Child lock")
        await until(lambda: self.has(f"{b} Child lock", "on"), "child lock")
        await self.call("number.set_value", f"{b} Wait before cleaning", value=17)
        await until(lambda: self.has(f"{b} Wait before cleaning", "17"), "delay")
        expect(next(x for x in (await self.app("GET", "/api/state"))["boxes"] if x["sn"] == sn)["config"]["clean_delay_min"] == 17, "saved in the app")

        # -- photo, also over the restarts below
        async with self.http.get(APP + "/api/cats/1/photo", headers={"Host": "localhost"}) as r:
            original = await r.read()

        async def same_photo():
            return await self.photo() == original
        await until(same_photo, "photo")

        # -- cats come, change and go
        guest = await self.app("POST", "/api/cats", {"name": "Guest", "weight": 6})
        guest = next(c["id"] for c in (await self.app("GET", "/api/state"))["cats"] if c["name"] == "Guest")

        async def known(name, there=True):
            return (name in await self.devices()) == there
        await until(lambda: known("Guest"), "new cat")
        await self.app("PATCH", f"/api/cats/{guest}", {"name": "Visitor"})
        await until(lambda: known("Visitor"), "renamed cat")
        await self.app("DELETE", f"/api/cats/{guest}")
        await until(lambda: known("Visitor", False), "deleted cat")

        # -- interruptions
        async with self.http.get(APP + "/api/backup", headers={"Host": "localhost"}) as r:
            copy = await r.read()
        async with self.http.post(APP + "/api/backup", data=copy, headers={"Host": "localhost", "X-Upet": "1"}) as r:
            expect(r.status == 200, "restored a backup, which ends the connection")
        await until(lambda: self.has(f"{b} Status", "idle"), "connected again by itself")
        await self.app("POST", "/api/homeassistant/key")
        flow = await until(lambda: self.waiting_flow("reauth"), "a new key makes Home Assistant ask for it")
        details["key"] = (await self.app("GET", "/api/homeassistant"))["key"]
        done = await self.flow(details, "/" + flow["flow_id"])
        expect(done.get("reason") == "reauth_successful", "new key entered")
        await until(lambda: self.has(f"{b} Status", "idle"), "connected with the new key")
        await until(same_photo, "photo after that")

        entry = await self.entry()
        report = json.dumps((await self.ha("GET", f"/api/diagnostics/config_entry/{entry['entry_id']}"))[1]["data"])
        expect(not [x for x in (sn, details["key"], "Mia") if x in report], "nothing private in the diagnostics")

        # -- found by itself, as an app in Home Assistant
        await self.ha("DELETE", f"/api/config/config_entries/entry/{entry['entry_id']}")
        await until(lambda: known(b, False), "removed")
        await self.ha("POST", "/api/services/upet_test_helper/discover", details)
        flow = await until(lambda: self.waiting_flow("hassio"), "found by itself")
        done = await self.flow({}, "/" + flow["flow_id"])
        expect(done.get("type") == "create_entry", "set up with one click")
        await until(lambda: self.has(f"{b} Status", "idle"), "connected")

        await self.ha("POST", "/api/services/homeassistant/restart", {})
        await asyncio.sleep(5)
        await until(lambda: self.has(f"{b} Status", "idle"), "still there after a restart of Home Assistant", 90)
        await until(same_photo, "photo after the restart")
        box.set(toilet_state=0)
        box.stop()
        await until(lambda: self.has(f"{b} Status", "unavailable"), "an offline box shows no old status", 60)
        expect((await self.state(f"{b} Connection"))["state"] == "off", "and is shown as disconnected")
        await self.app("DELETE", f"/api/boxes/{sn}")
        await until(lambda: known(b, False), "removed box")
        other = (await self.devices())["Litter box"]["id"]

        async def moved():
            return (await self.devices())["Mia"]["parent_device_id"] == other
        await until(moved, "its cats are part of the other box now")
        await until(lambda: self.state("Mia Weight"), "with their entities")
        print("DONE")


asyncio.run(Test().run())
