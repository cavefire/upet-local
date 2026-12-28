"""Where this server can be reached from outside its container."""
from __future__ import annotations

import os
import socket
from contextlib import suppress
from dataclasses import dataclass

from . import config, supervisor


@dataclass
class Network:
    host: str = config.HOST_IP   # address in the home network
    box_port: int = int(os.environ.get("UPET_BOX_PORT") or config.BOX_PORT)
    web_tls_port: int | None = int(os.environ.get("UPET_WEB_TLS_PORT") or config.WEB_TLS_PORT)   # None: not published


async def detect() -> Network:
    network = Network()
    if config.IN_HOME_ASSISTANT:
        ports = await supervisor.ports()
        network.box_port = ports.get("8443/tcp") or config.BOX_PORT
        network.web_tls_port = ports.get("8444/tcp")
        network.host = await supervisor.host_address()
    elif config.SIM_URL and not network.host:
        with suppress(OSError):   # the simulated box reaches us through the published ports, like a real one
            network.host = socket.gethostbyname("host.docker.internal")
    return network
