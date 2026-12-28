"""Settings from the environment, and fixed ports and folders inside the container."""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = re.search(r'^version: "?([^"\s]+)', (ROOT / "config.yaml").read_text(), re.MULTILINE)[1]

# Set when this runs as an app inside Home Assistant.
SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
IN_HOME_ASSISTANT = bool(SUPERVISOR_TOKEN)

DATA = Path("/data")
_file = DATA / "options.json"   # what the user chose in Home Assistant
OPTIONS = json.loads(_file.read_text()) if _file.is_file() else {}
BROKER_FILES = Path(os.environ.get("UPET_BROKER_DIR") or DATA / "mqtt")   # certificate, passwords and settings of Mosquitto
BROKER_PORT = 1883       # only inside the container
BOX_MQTT_PORT = 21000    # fixed in the firmware
BOX_PORT = 8443
WEB_PORT = 8099 if IN_HOME_ASSISTANT else 8080
WEB_TLS_PORT = 8444

HOST_IP = os.environ.get("UPET_HOST_IP", "")
HOST_NAMES = tuple(h.strip().lower() for h in os.environ.get("UPET_HOST_NAMES", "").split(",") if h.strip())
CLOUD_KEY = (OPTIONS.get("cloud_key") or os.environ.get("UPET_CLOUD_KEY", "")).strip()   # only for the import, see README
LOG_LEVEL = (OPTIONS.get("log_level") or os.environ.get("UPET_LOG_LEVEL") or "info").upper()

# Demo and tests
SIM_URL = os.environ.get("UPET_SIM_URL", "")                    # the simulated box
CLOUD_URL = os.environ.get("UPET_CLOUD_URL", "").rstrip("/")    # a simulated official cloud
CLOUD_PAUSE = float(os.environ.get("UPET_CLOUD_PAUSE", "0.2"))
POLL_SECONDS = float(os.environ.get("UPET_POLL_SECONDS", "30"))
