"""Checks before pairing that the box will reach this server.

The Bluetooth part runs in the browser. The Wi-Fi password never comes here.
"""
from __future__ import annotations

import asyncio
import ipaddress
import ssl

from . import config
from .forms import Invalid


def address(data: dict) -> str:
    try:
        ip = ipaddress.IPv4Address(data.get("host", ""))
    except ValueError:
        raise Invalid("Enter the server's IP address, for example 192.168.1.20.") from None
    if ip.is_loopback or ip.is_unspecified or ip.is_multicast:
        raise Invalid("The box can't use that address. Enter the server's address in your network.")
    return str(ip)


async def problem(host: str, box_port: int, instance: str) -> str | None:
    """Why the box couldn't use this address, or None if everything answers."""
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE   # our own self-signed certificate
    for port in (box_port, config.BOX_MQTT_PORT):
        writer = None
        try:
            async with asyncio.timeout(4):
                reader, writer = await asyncio.open_connection(host, port, ssl=ctx)
                if port == box_port:
                    writer.write(f"GET /health HTTP/1.1\r\nHost: {host}\r\n\r\n".encode())
                    if instance.encode() not in await reader.read(4096):
                        return f"A different server answers at {host}:{port}."
        except (OSError, TimeoutError):
            return f"Nothing answers at {host}, port {port}. Check the address and the firewall."
        finally:
            if writer:
                writer.close()
    return None
