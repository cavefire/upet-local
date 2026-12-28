"""Our codec against the app's own schemas (Google protobuf), byte by byte where it matters."""
import json
import random
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from protocol import messages, risp
from upet import config, proto
from upet.official.importer import save_months
from upet.reports import Reports
from upet.store import Store


def test_frames_match_the_reference_codec():
    rnd = random.Random(1)
    for _ in range(300):
        payload = rnd.randbytes(rnd.choice((0, 1, 5, 130)))
        args = {"dev": 2, "cmd": rnd.randrange(1, 3000), "seq": rnd.randrange(1, 40000)}
        ours = proto.Frame(attr=1, payload=payload, ack=rnd.choice((0, 6, -3)), **args)
        ref = risp.encode_frame(risp.RispFrame(attr=1, payload=payload, ack=ours.ack, **args), risp.crc8)
        assert ours.encode() == ref
        assert proto.Frame.decode(ref) == ours


def test_envelope_reads_both_ways():
    data = proto.wrap_frame("100001", "200001", proto.Frame(2, 1019, 1, 7, proto.operate(1, 1)))
    env, frame = risp.decode_mqtt_payload(data)
    assert (env.sender, env.recipient, frame.cmd, frame.seq) == ("100001", "200001", 1019, 7)
    rq = messages.parse(messages.COMMANDS[(2, 1019)]["rq"], frame.payload)
    assert (rq.op_mode, rq.op_state) == (1, 1)


def test_damaged_input_is_rejected_not_crashing():
    good = proto.wrap_frame("1", "2", proto.Frame(2, 1024, 6, 1, b"\x08\x02\x10\x01"))
    rnd = random.Random(2)
    for _ in range(3000):
        bad = bytearray(good[:rnd.randrange(len(good) + 1)])
        for _ in range(rnd.randrange(4)):
            if bad:
                bad[rnd.randrange(len(bad))] = rnd.randrange(256)
        try:
            env = proto.decode_envelope(bytes(bad))
            frame = proto.unwrap_frame(env)
            if frame:
                proto.decode_state(frame.payload)
        except proto.ProtoError:
            pass


def test_ids_that_overflow_the_firmware_buffer_are_refused():
    with pytest.raises(proto.ProtoError):
        proto.encode_envelope("1" * 16, "2", "custom", proto.BYTES_VALUE, b"")


def test_monthly_totals_add_later_visits():
    def ms(*date):
        return int(datetime(*date, tzinfo=UTC).timestamp() * 1000)
    raw = {"downloaded_at": ms(2026, 12, 26), "cat_details": {"77": {"statistics": {"year statistics": [
        {"dateVal": "2026-01", "number": 20, "weight": 4.1, "costTime": 86.0}, {"dateVal": "2026-11", "number": 0, "weight": 0, "costTime": 0},
        {"dateVal": "2026-12", "number": 23, "weight": 4.4, "costTime": 94.0}, {"dateVal": "bad", "number": 5}]}}, "99": {"statistics": None}}}
    s = Store(":memory:")
    assert save_months(s, SimpleNamespace(raw=raw), {77: 1, 99: 2}) == 2
    for ts in (ms(2026, 12, 20), ms(2026, 12, 27), ms(2027, 1, 2)):   # the first one is part of the 23
        s.add_event("x", {"ts": ts, "type": 0, "event_type": 3, "cat_id": 1, "duration": 94, "weight": 4.4})
    got = Reports(SimpleNamespace(store=s)).months(1)
    assert [(m["month"], m["visits"]) for m in got] == [("2026-01", 20), ("2026-12", 24), ("2027-01", 1)]
    assert got[0]["weight"] == 4.1 and abs(got[1]["weight"] - 4.4) < 1e-9


def test_a_transaction_saves_everything_or_nothing():
    s = Store(":memory:")
    with pytest.raises(RuntimeError), s.transaction():
        s.add_cat(name="Mia", weight=4)
        s.set("x", 1)
        raise RuntimeError
    assert s.cats() == [] and s.get("x") is None
    s.add_cat(name="Mia", weight=4)
    s.db.rollback()   # saved at once outside of a transaction
    assert [c["name"] for c in s.cats()] == ["Mia"]


def test_database_copy_is_complete_and_can_be_restored(tmp_path):
    live = Store(tmp_path / "upet.db")
    copy = tmp_path / "upet-copy.db"
    for n in range(1, 4):   # later copies replace earlier ones
        live.run("INSERT INTO events (sn,ts,type,event_type,cat_id,duration,weight) VALUES ('x',?,0,3,1,60,4.4)", n)
        live.set("n", n)
        live.save_copy(copy)
    live.run("INSERT INTO cats (name,weight,color) VALUES ('later',4,0)")
    restored = tmp_path / "restored"
    restored.mkdir()
    (restored / "upet.db").write_bytes(copy.read_bytes())   # only this one file
    s = Store(restored / "upet.db")
    assert len(s.rows("SELECT * FROM events")) == 3 and s.get("n") == 3 and s.cats() == []
    assert sorted(f.name for f in tmp_path.iterdir() if "copy" in f.name) == ["upet-copy.db"]

    live.db.close()
    before = copy.read_bytes()
    with pytest.raises(sqlite3.Error):
        live.save_copy(copy)
    assert copy.read_bytes() == before, "a failed copy keeps the last good one"


def test_the_app_and_the_component_have_the_same_version():
    manifest = json.loads((Path(__file__).parent / "manifest.json").read_text())
    assert manifest["version"] == config.VERSION
