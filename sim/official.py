"""A simulated manufacturer's cloud, for the demo and the tests. Shares no code with the server.

It checks requests as strictly as we know the real one does. Account: demo@example.com, password: demo
"""
import hashlib
import json
import random
import struct
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

APP, SN = "970010026", "FAE001UBT2OFFICIAL"
ACCOUNT, PASSWORD = "demo@example.com", hashlib.md5(b"demo").hexdigest()
HOST = "http://official:8070"
PAGE = 30          # the real server ignores the requested size
DAY = 86400
rng = random.Random(7)
state = {"key": "simulated-key", "token": None, "logins": [], "writes": 0, "calls": 0, "fail_after": None}


def png(r, g, b):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    line = b"\0" + bytes((r, g, b)) * 64
    return b"\x89PNG\r\n\x1a\n" + b"".join((
        chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)), chunk(b"IDAT", zlib.compress(line * 64)), chunk(b"IEND", b"")))


def cat(cid, name, weight, born, breed, icon):
    return {"catInfoId": cid, "nickname": name, "weight": weight, "baseWeight": weight, "birthday": born, "breed": "370" if breed else breed,
            "catBreed": {"id": 370, "breed": breed} if breed else None,
            "gender": 1, "icon": icon, "isSure": 1, "userId": 555, "catStatus": 0, "lastWeigthTimestamp": None}


CATS = [cat(9001, "Mia", 3.9, "2020-05-04", "British Shorthair", HOST + "/img/mia.png"),
        cat(9002, "Leo", 5.6, "2018-09-02 00:00:00", None, "http://127.0.0.1:8080/icon.svg"),   # must not be fetched
        cat(9003, "<b>Zoë</b>", None, None, "Siamese Cat", None)]
VISITS, DEVICE = [], []
today = int(time.time()) // DAY * DAY
for back in range(120, 0, -1):
    for c, kg in ((9001, 3.9), (9002, 5.6)):
        for _ in range(rng.choice((2, 3, 3, 4))):
            ts = (today - back * DAY + rng.randint(5 * 3600, 22 * 3600)) * 1000
            known = rng.random() > .04
            VISITS.append({"eventTime": ts, "eventType": 3 if known else 21, "catInfoId": c if known else 0, "type": 0,
                           "costTime": rng.randint(40, 210), "weight": round(kg + rng.uniform(-.08, .08), 2)})
            DEVICE.append({"eventTime": ts + 700_000, "eventType": 31, "catInfoId": 0, "type": 1, "costTime": 0, "weight": 0})
VISITS.append({"eventTime": (today - 130 * DAY) * 1000, "eventType": 3, "catInfoId": 7777, "type": 0, "costTime": 80, "weight": 4.4})  # deleted cat
DEVICE.append({"eventTime": (today - 3 * DAY) * 1000, "eventType": 12, "content": "Waste bin is full", "type": 1})
for i, r in enumerate(VISITS + DEVICE):
    r.update(recordId=i + 1, serialNumber=SN, confirmed=0, status=1, timeStr="", userId=555)
for list_ in (VISITS, DEVICE):
    list_.sort(key=lambda r: -r["eventTime"])

CONFIG = {
    "serialNumber": SN, "sensorSwitch": 1, "lazyTime": 900, "controlBoardSwitch": 1, "litterType": 0, "wifiName": "Home",
    "disturbTimeConfigList": [{"disturbTimeConfigId": 4, "openSwitch": 1, "startTimeHour": 23, "startTimeMinute": 30, "endTimeHour": 6, "endTimeMinute": 15}],
    "lightTimeConfigList": [], "notifyConfigList": [{"type": 4, "openSwitch": 1, "period": 127}],
    "taskConfigList": [{"timeTaskConfigId": 1, "openSwitch": 1, "timeHour": 9, "timeMinute": 5},
                       {"timeTaskConfigId": 2, "openSwitch": 0, "timeHour": 18, "timeMinute": 0}]}


class Error(Exception):
    pass


class Handler(BaseHTTPRequestHandler):
    def handle_any(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/img/mia.png":
            if query.get("signature") != "valid":   # private storage, like the real one
                return self.answer(403, b"<Error/>", "application/xml")
            return self.answer(200, png(214, 120, 60), "image/png")
        if url.path == "/control":   # tests look at and change the simulation here
            state.update(json.loads(body or b"{}"))
            return self.answer(200, json.dumps(state).encode())
        state["calls"] += 1
        try:
            data = self.route(url.path, query, json.loads(body) if body else {})
        except Error as err:
            status, code = err.args
            return self.answer(status, json.dumps({"code": code, "message": "no"}).encode())
        self.answer(200, json.dumps(data).encode())

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = handle_any

    def route(self, path, query, body):
        sign, stamp, nonce, version = (self.headers.get("X-UBT-Sign", "") + "   ").split(" ")[:4]
        want = hashlib.md5((stamp + state["key"] + nonce + self.headers.get("X-UBT-DeviceId", "")).encode()).hexdigest()
        if sign != want or version != "v2" or abs(int(stamp) - time.time()) > 300 or self.headers.get("X-UBT-AppId") != APP:
            raise Error(403, 1003)
        call = (self.command, path)
        if call == ("PUT", "/user-service-rest/v2/user/login"):
            state["logins"].append(body.get("accountType"))
            if body.get("accountType") != 0 or body.get("account") != ACCOUNT:   # makes the client try a second type
                raise Error(400, 2004)
            if body.get("password") != PASSWORD:
                raise Error(400, 2002)
            state["token"] = hashlib.md5(str(time.time_ns()).encode()).hexdigest()
            return {"token": {"token": state["token"], "expireAt": int(time.time() * 1000) + 10 ** 9}, "user": {"userId": 555}}
        if not state["token"] or self.headers.get("authorization") != state["token"] or self.headers.get("product") != "97001":
            raise Error(401, 401)
        if state["fail_after"] is not None:
            if state["fail_after"] <= 0:
                raise Error(401, 401)
            state["fail_after"] -= 1
        return {"code": 0, "message": "success", "data": self.read(call, query, body)}

    def read(self, call, query, body):
        mine = query.get("serialNumber", query.get("sn", body.get("serialNumber"))) == SN
        match call:
            case ("GET", "/user-service-rest/v2/robot/common/device/list"):
                return [{"serialNumber": "VACUUM1", "deviceName": "Vacuum"}, {"serialNumber": SN, "deviceName": "Bathroom", "shareFlag": 0}]
            case ("GET", "/catbox-server/web/cat/info"):
                return CATS
            case ("GET", "/v2/file-service-rest/private/download"):
                if (query["pName"], query["cloudType"], query["validTime"]) != ("airpet", "2", "3600"):
                    raise Error(400, 400)
                url = query["urls"]
                return [url + "?signature=valid" if url.startswith(HOST) else url]
            case ("GET", "/catbox-server/web/cat/image"):
                return [HOST + "/img/mia.png"] if query["catId"] == "9001" else None
            case ("POST", "/catbox-server/web/cat/health/history"):
                if body["catInfoId"] == 9001 and body["startId"] == 0:
                    return {"list": [{"id": 5, "catInfoId": 9001, "alertDate": "2026-10-01", "alertMsg": "Weight dropped"}], "nextStartId": 5}
                return {"list": [], "nextStartId": 0}
            case ("GET", "/catbox-server/box/config/allConfig") if mine:
                return CONFIG
            case ("GET", "/catbox-server/box/config/box-use-times") if mine:
                return {"boxUseTimes": 12, "boxFullMax": 60, "boxFullAlert": 45, "boxUseTimesResetTime": (today - 2 * DAY) * 1000}
            case ("GET", "/catbox-server/box/config/device/capabilities") if mine:
                return []
            case ("POST", "/catbox-server/web/box/record/new") if mine:
                end = body.get("eventTime", int(time.time() * 1000))   # a page covers a week, so gaps give empty pages
                records = [r for r in (VISITS, DEVICE)[body["messageType"]] if end - 7 * DAY * 1000 <= r["eventTime"] < end]
                return {"records": records[:PAGE], "size": PAGE, "total": len(records)}
            case ("POST", "/catbox-server/web/box/record/statistic") if body["catInfoId"] == 9001:
                return [{"dateVal": f"2024-{m:02}", "periodType": body["periodType"], "number": 3, "weight": 3.9,
                         "costTime": 90.5, "eventTime": 0} for m in range(1, 13)] if body["periodType"] == 3 else []
            case ("POST", "/catbox-server/web/box/record/statistic"):
                return None
            case ("GET", "/catbox-server/web/cat/report"):
                return {"number": 3, "numberMsg": 0, "costTime": 90, "costTimeMsg": 0, "weight": 3.9, "weightMsg": 0}
        if self.command != "GET":
            state["writes"] += 1   # the import must never change anything
        raise Error(400, 3001)

    def answer(self, status, body, kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8070), Handler).serve_forever()
