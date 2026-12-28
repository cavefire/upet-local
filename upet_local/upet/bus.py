"""Connection to Mosquitto."""
from __future__ import annotations

import asyncio
import logging

import aiomqtt

from . import config

log = logging.getLogger("upet.mqtt")


def topics(sn: str) -> tuple[str, str]:
    """(topic the box publishes to, topic the box listens on)"""
    return f"upet/{sn}/up", f"upet/{sn}/down"


class Bus:
    def __init__(self, password: str, on_message, on_lost, on_ready):
        self.password, self.on_message = password, on_message
        self.on_lost, self.on_ready = on_lost, on_ready
        self.client: aiomqtt.Client | None = None

    async def run(self) -> None:
        while True:
            try:
                async with aiomqtt.Client("127.0.0.1", config.BROKER_PORT, username="server",
                                          password=self.password, identifier="upet-server", keepalive=15) as client:
                    await client.subscribe("upet/+/up", qos=1)
                    self.client = client
                    log.info("connected to Mosquitto")
                    self.on_ready()
                    async for m in client.messages:
                        self.on_message(m.topic.value.split("/")[1], bytes(m.payload))
            except aiomqtt.MqttError as err:
                log.warning("Mosquitto isn't reachable: %s", err)
            finally:
                self.client = None
                self.on_lost()
            await asyncio.sleep(2)

    async def send(self, sn: str, payload: bytes, qos: int = 1) -> bool:
        if not self.client:
            return False
        try:
            await self.client.publish(topics(sn)[1], payload, qos=qos, timeout=5)
            return True
        except aiomqtt.MqttError:
            return False
