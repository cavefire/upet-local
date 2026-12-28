"""Runs Mosquitto, the MQTT server the box connects to, and creates its certificate, passwords and settings."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import subprocess

from .config import BOX_MQTT_PORT, BROKER_FILES, BROKER_PORT

log = logging.getLogger("upet.broker")
CONFIG = f"""# Written on every start.
persistence false
log_dest stdout
log_type error
log_type warning
log_type notice
allow_anonymous false
password_file {BROKER_FILES}/passwords
acl_file {BROKER_FILES}/acl

# Only for this server
listener {BROKER_PORT} 127.0.0.1

# The litter box
listener {BOX_MQTT_PORT}
certfile {BROKER_FILES}/server.crt
keyfile {BROKER_FILES}/server.key
tls_version tlsv1.2
max_connections 50
"""

ACL = """user server
topic readwrite upet/#

# A box may only use the topics below its own client ID.
pattern readwrite upet/%c/#
"""


def password_line(user: str, password: str) -> str:
    """Mosquitto's PBKDF2-SHA512 password format."""
    salt, rounds = secrets.token_bytes(12), 1000
    digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, rounds)
    return f"{user}:$7${rounds}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}\n"


def write(name: str, text: str) -> None:
    path = BROKER_FILES / name
    tmp = path.with_suffix(".tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(text)
    tmp.replace(path)


def prepare() -> dict[str, str]:
    """Creates whatever is missing. Returns the password of each user."""
    BROKER_FILES.mkdir(parents=True, exist_ok=True)
    creds, key, cert = (BROKER_FILES / name for name in ("credentials.json", "server.key", "server.crt"))
    if not creds.exists():
        write("credentials.json", json.dumps({"server": secrets.token_urlsafe(24), "box": secrets.token_urlsafe(18)}))
    if not cert.exists():
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-nodes", "-days", "7300",
                        "-subj", "/CN=Litter box server", "-keyout", str(key), "-out", str(cert)],
                       check=True, capture_output=True)
        key.chmod(0o600)
    passwords = json.loads(creds.read_text())
    write("passwords", "".join(password_line(u, p) for u, p in passwords.items()))
    write("acl", ACL)
    write("mosquitto.conf", CONFIG)
    return passwords


async def run() -> None:
    """Keeps Mosquitto running."""
    while True:
        process = await asyncio.create_subprocess_exec("mosquitto", "-c", str(BROKER_FILES / "mosquitto.conf"))
        try:
            code = await process.wait()
        finally:
            if process.returncode is None:
                process.terminate()
                await process.wait()
        log.error("Mosquitto stopped with code %s, starting it again", code)
        await asyncio.sleep(2)
