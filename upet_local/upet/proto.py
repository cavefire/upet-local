"""Wire formats: a small protobuf codec, RISP frames and the IM envelope.

MQTT payload = Message{ content = Any(BytesValue(Command{protype=1, data=RISP})) }
RISP frame   = 0xDB | header length | header | crc8 | payload | crc8
Field numbers come from the schemas embedded in the C10 firmware (v1.1.0.4).
"""
from __future__ import annotations

import random
import struct
import time
from dataclasses import dataclass

BYTES_VALUE = "type.googleapis.com/google.protobuf.BytesValue"
RECEIPT = "type.googleapis.com/rosa.im.protobuf.ReceiptNotification"

DEV_MAIN = 2
CMD_OPERATE = 1019
CMD_ALL_STATE = 1021
CMD_STATE_PUSH = 1024
CMD_EVENT = 1025
CMD_CONFIG_CHANGED = 2535
ATTR_REQUEST, ATTR_ACK = 1, 2

STATE_FIELDS = {
    1: "mode", 2: "state", 3: "cause", 4: "toilet", 5: "foreign", 6: "weigh", 7: "lid",
    8: "motor", 9: "key", 10: "object", 11: "camera", 12: "image_ctrl", 13: "pic_ctrl",
    14: "update", 15: "hall", 16: "infrared", 17: "box", 18: "timestamp", 19: "weigh_sensor",
}
EVENT_FIELDS = {
    1: "sn", 2: "ts", 3: "type", 4: "event_type", 5: "user_id",
    6: "cat_id", 7: "duration", 8: "weight", 9: "version",
}


class ProtoError(ValueError):
    pass


# -- protobuf primitives ----------------------------------------------------

def varint(n: int) -> bytes:
    if n < 0:
        n += 1 << 64
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def zigzag(n: int) -> int:
    return (n << 1) ^ (n >> 63)


def unzigzag(n: int) -> int:
    return (n >> 1) ^ -(n & 1)


def f_int(tag: int, n: int) -> bytes:
    return varint(tag << 3) + varint(n) if n else b""


def f_bytes(tag: int, data: bytes | str) -> bytes:
    if isinstance(data, str):
        data = data.encode()
    return varint(tag << 3 | 2) + varint(len(data)) + data if data else b""


def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    n = shift = 0
    while True:
        if i >= len(buf) or shift > 63:
            raise ProtoError("bad varint")
        b = buf[i]
        i += 1
        n |= (b & 0x7F) << shift
        if not b & 0x80:
            return n, i
        shift += 7


def parse(buf: bytes) -> dict[int, object]:
    """Decode one message into {field number: value}; the last value wins."""
    out: dict[int, object] = {}
    i = 0
    while i < len(buf):
        key, i = _read_varint(buf, i)
        tag, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _read_varint(buf, i)
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            value, i = buf[i:i + size], i + size
        elif wire == 2:
            size, i = _read_varint(buf, i)
            value, i = buf[i:i + size], i + size
        else:
            raise ProtoError(f"unsupported wire type {wire}")
        if tag == 0 or i > len(buf):
            raise ProtoError("truncated message")
        out[tag] = value
    return out


def _bytes(msg: dict, tag: int) -> bytes:
    v = msg.get(tag, b"")
    if not isinstance(v, bytes):
        raise ProtoError(f"field {tag} is not length-delimited")
    return v


def _int(msg: dict, tag: int) -> int:
    v = msg.get(tag, 0)
    if not isinstance(v, int):
        raise ProtoError(f"field {tag} is not an integer")
    return v


def _text(msg: dict, tag: int) -> str:
    return _bytes(msg, tag).decode("utf-8", "replace")


# -- RISP -------------------------------------------------------------------

def crc8(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc ^ 0x55


@dataclass
class Frame:
    dev: int
    cmd: int
    attr: int
    seq: int = 0
    payload: bytes = b""
    ack: int = 0
    id: int = 0

    def encode(self) -> bytes:
        head = (f_int(1, self.dev) + f_int(2, self.cmd) + f_int(3, self.id)
                + f_int(4, len(self.payload)) + f_int(5, self.attr)
                + f_int(6, zigzag(self.ack)) + f_int(7, self.seq))
        out = bytes([0xDB, len(head)]) + head + bytes([crc8(head)])
        return out + self.payload + bytes([crc8(self.payload)]) if self.payload else out

    @classmethod
    def decode(cls, data: bytes) -> Frame:
        if len(data) < 3 or data[0] != 0xDB:
            raise ProtoError("not a RISP frame")
        end = 2 + data[1]
        if len(data) <= end or crc8(data[2:end]) != data[end]:
            raise ProtoError("bad RISP header")
        h = parse(data[2:end])
        size, payload = _int(h, 4), b""
        if size:
            payload = data[end + 1:end + 1 + size]
            if len(data) < end + 2 + size or crc8(payload) != data[end + 1 + size]:
                raise ProtoError("bad RISP payload")
        return cls(_int(h, 1), _int(h, 2), _int(h, 5), _int(h, 7), payload,
                   unzigzag(_int(h, 6)), _int(h, 3))


# -- IM envelope ------------------------------------------------------------

@dataclass
class Envelope:
    cid: str
    sender: str
    to: str
    content_type: str
    type_url: str
    body: bytes


def new_cid() -> str:
    return f"{int(time.time() * 1000):013d}+{random.randrange(1_000_000):06d}"


def encode_envelope(sender: str, to: str, content_type: str, type_url: str,
                    value: bytes, cid: str | None = None) -> bytes:
    # The firmware stores both IDs in 16-byte buffers, including the terminator.
    if len(sender) > 15 or len(to) > 15:
        raise ProtoError("IM ids are limited to 15 characters")
    content = f_bytes(1, content_type) + f_bytes(2, f_bytes(1, type_url) + f_bytes(2, value))
    return (f_bytes(1, cid or new_cid()) + f_int(3, int(time.time() * 1000))
            + f_bytes(4, sender) + f_bytes(5, to) + f_bytes(7, content) + f_bytes(8, "1.0.1"))


def decode_envelope(data: bytes) -> Envelope:
    m = parse(data)
    content = parse(_bytes(m, 7))
    any_msg = parse(_bytes(content, 2))
    return Envelope(_text(m, 1), _text(m, 4), _text(m, 5), _text(content, 1),
                    _text(any_msg, 1), _bytes(any_msg, 2))


def wrap_frame(sender: str, to: str, frame: Frame) -> bytes:
    command = f_int(1, zigzag(1)) + f_bytes(2, frame.encode())
    return encode_envelope(sender, to, "custom", BYTES_VALUE, f_bytes(1, command))


def unwrap_frame(env: Envelope) -> Frame | None:
    if env.content_type != "custom" or env.type_url != BYTES_VALUE:
        return None
    command = parse(_bytes(parse(env.body), 1))
    if unzigzag(_int(command, 1)) != 1:
        return None
    return Frame.decode(_bytes(command, 2))


def receipt(sender: str, to: str, cid: str) -> bytes:
    """Confirms a message by its id. Without it the box keeps resending events."""
    return encode_envelope(sender, to, "receipt", RECEIPT, f_bytes(1, "success"), cid)


# -- payloads ---------------------------------------------------------------

def decode_state(payload: bytes) -> dict[str, int]:
    m = parse(payload)
    return {name: _int(m, tag) for tag, name in STATE_FIELDS.items()}


def decode_event(payload: bytes) -> dict:
    m = parse(payload)
    out: dict = {}
    for tag, name in EVENT_FIELDS.items():
        if name in ("sn", "version"):
            out[name] = _text(m, tag)
        elif name == "weight":
            raw = m.get(tag, b"\0\0\0\0")
            if not isinstance(raw, bytes) or len(raw) != 4:
                raise ProtoError("bad weight")
            out[name] = round(struct.unpack("<f", raw)[0], 3)
        else:
            out[name] = _int(m, tag)
    return out


def operate(mode: int, state: int) -> bytes:
    return f_int(1, mode) + f_int(2, state)
