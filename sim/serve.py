"""Runs the simulated box with a tiny HTTP control interface for the demo."""
import json
import os
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from box import SimBox

STATE = Path("/state/box.json")
box = SimBox(speed=float(os.environ.get("SIM_SPEED", 1)), resend=10)


def save() -> None:
    STATE.write_text(json.dumps({"url": box.url, "owner": box.owner}))


def visit(data: dict) -> dict:
    if box.state["toilet_state"]:
        raise ValueError("A cat is already inside.")
    cats = box.cats
    if data.get("cat") == "unknown" or not cats:
        weight = round(random.uniform(1.0, 1.6), 2)
    else:
        weight = round(random.choice(cats)["weight"] + random.uniform(-.12, .12), 2)

    def go():
        box.cat_enters()
        time.sleep(8)
        box.cat_leaves(weight, random.randint(45, 200))
    threading.Thread(target=go, daemon=True).start()
    return {"weight": weight}


def history(_: dict) -> dict:
    """A box that was offline delivers what it stored; use that to fill the charts."""
    n, day = 0, 86400
    today = int(time.time()) // day * day
    for back in range(30, 0, -1):
        for i, cat in enumerate(box.cats):
            trend = cat["weight"] * (1 - .0012 * back * (-1) ** i)
            for _ in range(random.choice((2, 3, 3, 4, 5))):
                ts = today - back * day + random.randint(5 * 3600, 22 * 3600)
                known = random.random() > .04
                box.event(3 if known else 21, cat_id=cat["catInfoId"] if known else 0, duration=random.randint(40, 210),
                          weight=round(trend + random.uniform(-.06, .06), 2), ts=ts * 1000)
                box.event(31, ts=(ts + 700) * 1000)
                n += 1
    return {"visits": n}


def toggle(name: str):
    def run(_: dict) -> dict:
        box.set(**{name: 0 if box.state[name] else 1})
        return {name: box.state[name]}
    return run


ACTIONS = {"visit": visit, "history": history, "cover": toggle("lid_state"), "stuck": toggle("motor_state")}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            if self.path == "/ble":
                out = box.bluetooth(body)
                save()
                return self.answer(200 if out else 204, out or b"")
            data = json.loads(body or b"{}")
            if self.path != "/action" or data.get("do") not in ACTIONS:
                return self.answer(404, b"{}")
            if not box.connected.is_set():
                raise ValueError("The simulated box isn't connected. Pair it first.")
            self.answer(200, json.dumps(ACTIONS[data["do"]](data)).encode())
        except ValueError as err:
            self.answer(409, json.dumps({"error": str(err)}).encode())

    def do_GET(self):
        self.answer(200, json.dumps({"connected": box.connected.is_set(), "violations": box.violations, "cats": box.cats,
                                     "config": box.config, "state": box.state, "unconfirmed": len(box.events)}).encode())

    def answer(self, status, body):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if STATE.exists():
        saved = json.loads(STATE.read_text())
        box.url, box.owner = saved["url"], saved["owner"]
        if box.owner:
            threading.Thread(target=box.boot, daemon=True).start()
    box.start()
    print("Simulated box is waiting to be paired." if not box.owner else "Simulated box is starting.", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
