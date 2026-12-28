"""The image as an app inside Home Assistant: behind its proxy, and set up by the Supervisor."""
import asyncio
import http.cookiejar
import json
import ssl
import time
import urllib.error
import urllib.request

import aiohttp
import pytest

import ha_client

INGRESS = "http://supervisor/api/hassio_ingress/some-session"
TLS = ssl._create_unverified_context()


def get(url, method="GET", body=None, opener=None):
    req = urllib.request.Request(url, method=method, headers={"X-Upet": "1"}, data=None if body is None else json.dumps(body).encode())
    try:
        with (opener or urllib.request.build_opener(urllib.request.HTTPSHandler(context=TLS))).open(req, timeout=15) as r:
            return r.status, r.read(), r
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e


def test_works_below_the_changing_path():
    status, page, res = get(INGRESS + "/")
    assert status == 200 and b'src="./assets/' in page and b'="/' not in page
    assert "frame-ancestors 'self'" in res.headers["Content-Security-Policy"]
    status, body, _ = get(INGRESS + "/api/state")
    state = json.loads(body)
    assert status == 200 and state["embedded"] and state["mqtt_connected"] and not state["import_possible"]
    assert state["host"] == "192.168.1.30", "the primary address of the computer"


def test_changes_arrive_through_the_proxy():
    with urllib.request.urlopen(INGRESS + "/api/stream", timeout=10) as stream:
        assert stream.readline() == b"data: hello\n"
        get(INGRESS + "/api/cats", "POST", {"name": "Mia", "weight": 4.2})
        start = time.time()
        while stream.readline() != b"data: changed\n":
            assert time.time() - start < 5


@pytest.mark.parametrize("url", ["http://haapp:8099/api/state", "http://haapp:8099/", "https://haapp:8444/api/state",
                                 "https://haapp:8444/open?key=wrong", "https://haapp:8444/open"])
def test_nobody_gets_around_home_assistants_sign_in(url):
    assert get(url)[0] == 403


def test_direct_page_for_bluetooth():
    link = json.loads(get(INGRESS + "/api/direct-link", "POST")[1])["url"]
    assert link.startswith("https://192.168.1.30:8444/open?key=")
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=TLS), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    status, page, res = get(link.replace("192.168.1.30", "haapp"), opener=opener)
    assert status == 200 and b"<div id=" in page and "key" not in res.url
    status, body, _ = get("https://haapp:8444/api/state", opener=opener)
    assert status == 200 and not json.loads(body)["embedded"]


def test_component_finds_the_app():
    (found,) = json.loads(get("http://supervisor/found")[1])["data"]
    assert found["service"] == "upet_local" and found["config"]["host"] == "haapp"

    async def connect():
        async with aiohttp.ClientSession() as session:
            client = await ha_client.Client.connect(session, **found["config"])
            await client.close()
            return client.state
    assert asyncio.run(connect())["cats"][0]["name"] == "Mia"
