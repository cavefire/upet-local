"""The WebSocket to the UPET Local app. docs/protocol.md in the repository describes the messages."""
from __future__ import annotations

import asyncio
import base64
import binascii
from collections.abc import Callable
from typing import Any

import aiohttp

PROTOCOL = 1
TIMEOUT = 20


class CannotConnect(Exception):
    """Nothing answers there."""


class WrongKey(Exception):
    """The app doesn't know the key, or a different server answers."""


class Unsupported(Exception):
    """The app and this component don't fit together."""


class CommandFailed(Exception):
    """Carries the app's explanation."""


def split_key(key: str) -> tuple[str, aiohttp.Fingerprint]:
    """The key holds a token (32 characters) and the fingerprint of the app's own certificate."""
    token, fingerprint = key.strip()[:32], key.strip()[32:]
    try:
        return token, aiohttp.Fingerprint(base64.urlsafe_b64decode(fingerprint + "="))
    except (binascii.Error, ValueError) as err:
        raise WrongKey from err


class Client:
    """One connection. Create a new one after it ended."""

    def __init__(self, socket: aiohttp.ClientWebSocketResponse, state: dict[str, Any]) -> None:
        self._socket = socket
        self._number = 0
        self._waiting: dict[int, asyncio.Future] = {}
        self.state = state

    @classmethod
    async def connect(cls, session: aiohttp.ClientSession, host: str, port: int, key: str) -> Client:
        """Connects and waits for the first state."""
        token, fingerprint = split_key(key)
        socket = None
        try:
            async with asyncio.timeout(TIMEOUT):
                socket = await session.ws_connect(
                    f"https://{host}:{port}/homeassistant", ssl=fingerprint, heartbeat=30, max_msg_size=0,
                    headers={"Authorization": f"Bearer {token}"})
                state = await socket.receive_json()
        except aiohttp.ServerFingerprintMismatch as err:
            raise WrongKey from err
        except aiohttp.WSServerHandshakeError as err:
            raise (WrongKey if err.status == 401 else CannotConnect) from err
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError, TypeError) as err:
            if socket:
                await socket.close()
            raise CannotConnect from err
        if state.get("protocol") != PROTOCOL:
            await socket.close()
            raise Unsupported
        return cls(socket, state)

    async def listen(self, on_state: Callable[[dict[str, Any]], None]) -> None:
        """Returns when the connection ends."""
        try:
            async for message in self._socket:
                if message.type is not aiohttp.WSMsgType.TEXT:
                    continue
                data = message.json()
                if data["type"] == "state":
                    self.state = data
                    on_state(data)
                elif data["type"] == "result" and (waiting := self._waiting.get(data["id"])) and not waiting.done():
                    waiting.set_result(data)
        finally:
            for waiting in self._waiting.values():
                waiting.cancel()
            await self._socket.close()

    async def send(self, command: str, **values: Any) -> Any:
        """Sends a command and returns the answer. Raises CommandFailed with the reason if it was refused."""
        self._number += 1
        number = self._number
        waiting = self._waiting[number] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(TIMEOUT):
                await self._socket.send_json({"id": number, "command": command, **values})
                await asyncio.wait({waiting})
        except TimeoutError as err:
            await self._socket.close()   # nothing may arrive late and start the drum then
            raise CommandFailed("The app didn't answer.") from err
        except ConnectionError as err:
            raise CommandFailed("The connection to the app was lost.") from err
        finally:
            del self._waiting[number]
        if waiting.cancelled():
            raise CommandFailed("The connection to the app was lost.")
        answer = waiting.result()
        if "error" in answer:
            raise CommandFailed(answer["error"])
        return answer.get("data")

    async def close(self) -> None:
        await self._socket.close()
