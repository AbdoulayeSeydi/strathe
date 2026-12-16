"""
dds_reader.py -- read the fields an ingest spec names straight out of a DDS recording (an .mcap file, as eProsima's DDS
Recorder and other DDS recorders write), and put them on one uniform time grid (PROJECT_STATUS.md #102;
calibration/LOG_FORMATS.md).

Used by data_ingestion.py when an ingest spec says `source: {format: dds}`. It only reads files: it never joins a DDS
network, listens to a vehicle or sends anything. No DDS installation is needed. ROS 2 bag folders keep using
`format: rosbag`; this reader is for DDS without ROS, and for a lone .mcap with no metadata.yaml.

Columns are `<Topic>.<field>`, with `[i]` for array elements and dots into nested types:
    VehicleState.velocity.x
    ThrusterCmd.pwm[3]
    UMAA::SA::SpeedStatus::SpeedReportType.speedThroughWater      a topic name can hold :: or / or dots
DDS topics can be keyed: one topic carrying several things told apart by an @key field. Name the one you mean:
    ThrusterState[id=2].rpm                  by the key's value (an enum's name or number; bytes as hex)
    Nav[source.id=7, kind=DVL].u             several, and fields of nested types
    Nav[*].u                                 every instance together, on purpose
A topic that holds several instances and doesn't say which is refused: mixing two sensors would be silent.

Message types: a recording usually carries each topic's type (OMG IDL or ROS 2 .msg text). If it doesn't, or to use
your own, list your .idl files in `source.dds_types`; a type found there is used instead of the recording's.

Writers: DDS programs lay a few types out differently, and a message doesn't say which wrote it. The way that fits is
used; if two fit and nothing settles it, the topic is refused until `source.dds_writer` says cyclonedds or fastdds.

Time: `stamp: header` (the default) uses the message's own stamp when it has one (a `header.stamp`, or a stamp /
timestamp / timeStamp field made of seconds and nanoseconds), else the time the writer sent it (DDS's source timestamp);
`stamp: receive` uses the time the recorder logged it. All are Unix time.

The bytes are decoded by dds_cdr.py, which refuses a message that doesn't fit its type.
"""
from __future__ import annotations

import glob
import os
import re
import struct
import zlib
from typing import Optional, Sequence

import numpy as np

import dds_cdr as cdr
from rosbag_reader import series_to_grid

COLUMN_KINDS = ("scalar", "array element", "nested type", "keyed instance")   # what a column reference can name
MAGIC = b"\x89MCAP0\r\n"
MAX_CHUNK = 1 << 31                # a chunk that says it unpacks to more than this is damaged
MAX_BAD_SHARE = 0.01               # over this share of undecodable messages, the type is wrong, not a message damaged
_PART = re.compile(r"([A-Za-z_]\w*)((?:\[\d+\])*)$")
_SECONDS, _NANOS = ("sec", "seconds", "secs"), ("nanosec", "nanoseconds", "nanosecond", "nsec", "nsecs")


class DdsLogError(ValueError):
    pass


# --- the MCAP file (mcap.dev/spec) -------------------------------------------------------------------------------------
class _Buf:
    def __init__(self, b: bytes):
        self.b, self.p = b, 0

    def num(self, code: str):
        v = struct.unpack_from("<" + code, self.b, self.p)[0]
        self.p += struct.calcsize("<" + code)
        return v

    def raw(self, n: int) -> bytes:
        if self.p + n > len(self.b):
            raise struct.error("short record")
        self.p += n
        return self.b[self.p - n:self.p]

    def text(self) -> str:
        return self.raw(self.num("I")).decode("utf-8", "replace")


def _unpack(how: str, data: bytes, size: int) -> bytes:
    if how == "":
        return data
    if how == "lz4":
        import lz4.frame
        return lz4.frame.decompress(data)
    if how == "zstd":
        import zstandard
        return zstandard.ZstdDecompressor().decompress(data, max_output_size=size)
    raise DdsLogError(f"compressed with {how!r}, which isn't read (lz4, zstd or none)")


def _other_record(op: int, data: bytes) -> bool:
    """Is this a whole record of a kind that isn't read (mcap.dev/spec)? Header, footer, message index, chunk index,
    attachment and its index, statistics, metadata and its index, summary offset."""
    b = _Buf(data)
    try:
        if op == 0x01:
            b.text(), b.text()
        elif op == 0x02:
            b.raw(20)
        elif op == 0x07:
            b.raw(2)
            times = b.num("I")
            b.raw(times)
            return times % 16 == 0 and b.p == len(data)
        elif op == 0x08:
            b.raw(32)
            b.raw(b.num("I")), b.raw(8), b.text(), b.raw(16)
        elif op == 0x09:
            b.raw(16), b.text(), b.text(), b.raw(b.num("Q"))
            crc = zlib.crc32(data[:b.p])
            return b.num("I") in (0, crc)              # eProsima's recorder leaves old bytes after it
        elif op == 0x0A:
            b.raw(40), b.text(), b.text()
        elif op == 0x0B:
            b.raw(42), b.raw(b.num("I"))
        elif op == 0x0C:
            b.text(), b.raw(b.num("I"))
        elif op == 0x0D:
            b.raw(16), b.text()
        elif op == 0x0E:
            b.raw(17)
        else:
            return False
        return b.p == len(data)
    except struct.error:
        return False


def _records(f, size: int, notes: dict):
    """(opcode, bytes) for every record, chunks unpacked; stops at damage, saying so in notes."""
    while True:
        head = f.read(9)
        if len(head) < 9:
            notes["cut"] = "the log wasn't closed (the recorder was cut off?): read up to where it ends"
            return
        op, n = head[0], int.from_bytes(head[1:], "little")
        if op == 0 or n > size - f.tell():
            notes["cut"] = "the log is cut off or damaged partway: read up to there"
            return
        if op == 0x0F:                                 # the end of the data: only the index follows
            return
        if op == 0x09 and n > 1 << 26:                 # a large attachment isn't read just to check it
            f.seek(n, 1)
            continue
        data = f.read(n) if op < 0x80 else f.seek(n, 1)
        if op not in (0x03, 0x04, 0x05, 0x06):
            # nothing to read here, but it must be what it says: a block whose type byte is damaged looks like another
            # record, and its messages would go without a word
            if op >= 0x80 or not _other_record(op, data):
                notes["odd"] = notes.get("odd", 0) + 1
            continue
        if op != 0x06:
            yield op, data
            continue
        try:
            b = _Buf(data)
            b.raw(16)
            full, crc = b.num("Q"), b.num("I")
            how, inner = b.text(), b.raw(b.num("Q"))
            if full > MAX_CHUNK:
                raise ValueError("impossible size")
            inner = _unpack(how, inner, full)
            if len(inner) != full or crc and zlib.crc32(inner) != crc:
                raise ValueError("checksum")
        except DdsLogError:
            raise
        except Exception:                              # lz4 and zstandard raise their own errors for damaged data
            notes["chunks"] = notes.get("chunks", 0) + 1
            continue
        p = 0
        while p + 9 <= len(inner):
            n = int.from_bytes(inner[p + 1:p + 9], "little")
            if p + 9 + n > len(inner):
                break
            yield inner[p], inner[p + 9:p + 9 + n]
            p += 9 + n


def _read_mcap(path: str, wanted) -> tuple:
    """(topics: {name: [channel]}, messages: {channel id: [(log ns, publish ns, data)]}, schemas, notes), keeping the
    messages of the channels `wanted(topic)` says yes to."""
    schemas, channels, messages, notes, counts = {}, {}, {}, {}, {}
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        magic = f.read(8)
        if magic != MAGIC:
            if magic.startswith(b"SQLite"):
                raise DdsLogError(f"{path}: an SQLite recording (RTI Recording Service writes these), which isn't read "
                                  f"directly: export it to CSV with RTI's Converter and use a CSV template")
            raise DdsLogError(f"{path}: not an MCAP file")
        for op, data in _records(f, size, notes):
            try:
                b = _Buf(data)
                if op == 0x03:
                    i, name, enc = b.num("H"), b.text(), b.text()
                    schemas[i] = (name, enc, b.raw(b.num("I")))
                elif op == 0x04:
                    i, schema, topic, enc = b.num("H"), b.num("H"), b.text(), b.text()
                    channels[i] = (topic, schema, enc, wanted(topic))
                elif op == 0x05:
                    i = b.num("H")
                    b.num("I")
                    log, pub = b.num("Q"), b.num("Q")
                    if i not in channels:
                        notes["stray"] = notes.get("stray", 0) + 1
                        continue
                    counts[i] = counts.get(i, 0) + 1
                    if channels[i][3]:
                        messages.setdefault(i, []).append((log, pub, data[b.p:]))
            except (struct.error, UnicodeDecodeError):
                notes["stray"] = notes.get("stray", 0) + 1
    topics: dict = {}
    for i, (topic, *_) in channels.items():
        topics.setdefault(topic, []).append(i)
    return topics, channels, messages, schemas, notes


# --- naming a column ---------------------------------------------------------------------------------------------------
def split_reference(ref: str, topics: Sequence[str]) -> Optional[tuple]:
    """'Thruster[id=2].rpm[0]' -> ('Thruster', 'id=2', 'rpm[0]'), with the longest topic in the log that fits."""
    for t in sorted(topics, key=len, reverse=True):
        if not ref.startswith(t):
            continue
        rest = ref[len(t):]
        sel = None
        if rest.startswith("["):
            sel, close, rest = rest[1:].partition("]")
            if not close:
                continue
        if rest.startswith(".") and len(rest) > 1:
            return t, sel, rest[1:]
    return None


def _get(msg, path: str, ref: str):
    """The value at a dotted path; None when an optional field, or the list's element, isn't in this message."""
    v = msg
    for part in path.split("."):
        m = _PART.match(part)
        if not m:
            raise DdsLogError(f"{ref!r}: can't read the field name {part!r} (use names and [index])")
        if v is None:
            return None
        if not isinstance(v, dict) or m[1] not in v:
            if isinstance(v, dict) and "_d" in v:      # a union holding another of its cases
                return None
            raise DdsLogError(f"{ref!r}: the message has no field {m[1]!r} "
                              f"(has: {[k for k in v] if isinstance(v, dict) else 'a single value'})")
        v = v[m[1]]
        for i in re.findall(r"\d+", m[2]):
            if v is None:
                return None
            if isinstance(v, (str, dict)) or not hasattr(v, "__len__"):
                raise DdsLogError(f"{ref!r}: {m[1]} isn't a list")
            if int(i) >= len(v):
                return None
            v = v[int(i)]
    return v


def _number(v, ref: str) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (int, float)):                    # a bool or an enum is its number
        return float(v)
    kind = "a nested type" if isinstance(v, dict) else "text" if isinstance(v, str) else "a list"
    raise DdsLogError(f"{ref!r} is {kind}, not a number: name a numeric field")


def _text(v) -> str:
    """A key's value as a spec writes it."""
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, cdr.EnumValue):
        return v.name
    if isinstance(v, (bytes, tuple, list)):
        return bytes(x & 0xFF for x in v).hex() if all(isinstance(x, int) for x in v) else ",".join(map(_text, v))
    return str(v)


def _same(v, want: str) -> bool:
    if isinstance(v, (bytes, tuple, list)):
        return _text(v) == want.lower().replace("-", "").removeprefix("0x")
    return want in (_text(v), str(int(v)) if isinstance(v, int) else None)


def _selector(sel: str, ref: str) -> list:
    out = []
    for part in sel.split(","):
        k, eq, v = part.partition("=")
        if not eq or not k.strip() or not v.strip():
            raise DdsLogError(f"{ref!r}: [{sel}] isn't a way to pick an instance: use [field=value], or [*] for all")
        out.append((k.strip(), v.strip().strip("'\"")))
    return out


def _key_paths(t, prefix: str = "") -> list:
    """The @key fields' paths. A nested type marked @key is keyed by its own @key fields, or by all of them."""
    out = []
    for m in t.members:
        if not m.key:
            continue
        if isinstance(m.type, cdr.Struct):
            inner = _key_paths(m.type, f"{prefix}{m.name}.")
            out += inner or [f"{prefix}{m.name}.{x.name}" for x in m.type.members]
        else:
            out.append(prefix + m.name)
    return out


# --- types and time ----------------------------------------------------------------------------------------------------
def load_types(type_files: Sequence[str]) -> dict:
    if not type_files:
        return {}
    paths = sorted({p for pat in type_files for p in glob.glob(os.path.expanduser(pat), recursive=True)
                    if os.path.isfile(p)})
    if not paths:
        raise DdsLogError(f"no IDL files match {list(type_files)} (dds_types: your message definitions)")
    try:
        return cdr.parse_idl([(open(p, encoding="utf-8", errors="replace").read(), p) for p in paths])
    except cdr.IdlError as e:
        raise DdsLogError(str(e)) from e


def _plain_name(name: str) -> str:
    """ROS 2 over DDS names std_msgs/msg/String `std_msgs::msg::dds_::String_`; recorders write either."""
    parts = [p for p in name.replace("/", "::").split("::") if p]
    if len(parts) > 1 and parts[-2] == "dds_":
        parts = parts[:-2] + [parts[-1].removesuffix("_")]
    return "::".join(parts)


def _pick_type(name: str, types: dict):
    """The definition a recorded type name means: the same name, else the only one ending the same."""
    plain = {_plain_name(k): v for k, v in types.items()}
    n = _plain_name(name)
    if n in plain:
        return plain[n]
    last = [v for k, v in plain.items() if k.split("::")[-1] == n.split("::")[-1]]
    return last[0] if len(last) == 1 else None


def _topic_type(path: str, topic: str, schema, mine: dict):
    name, enc, text = schema if schema is not None else ("", "", b"")
    t = _pick_type(name, mine) if name and mine else None
    if t is None and text:
        if enc not in ("omgidl", "ros2idl", "ros2msg"):
            raise DdsLogError(f"{path}: {topic}'s type is given as {enc!r}, which isn't read (omgidl, ros2idl, ros2msg): "
                              f"list your .idl files in dds_types")
        try:
            body = text.decode("utf-8", "replace")
            types = (cdr.parse_msg(body, name) if enc == "ros2msg" else cdr.parse_idl([(body, f"{topic}'s own type")]))
        except cdr.IdlError as e:
            raise DdsLogError(f"{path}: can't read {topic}'s type ({name}): {e}") from e
        t = _pick_type(name, types)
    if t is None:
        raise DdsLogError(f"{path}: the log doesn't define {topic}'s type ({name or 'no name'}): list the .idl file that "
                          f"does in source.dds_types" + (f" (those given define: {sorted(mine)[:12]})" if mine else ""))
    if isinstance(t, cdr.IdlError):
        raise DdsLogError(f"{path}: can't use {topic}'s type ({name}): {t}")
    return name, t


def _seconds(v) -> Optional[float]:
    if not isinstance(v, dict):
        return None
    s = next((v[k] for k in _SECONDS if isinstance(v.get(k), (int, float))), None)
    n = next((v[k] for k in _NANOS if isinstance(v.get(k), (int, float))), None)
    if s is None or n is None or s <= 0:
        return None
    # whole numbers divided once: the nearest double there is (tests/test_dds_proofs.py)
    return (s * 10 ** 9 + n) / 10 ** 9 if isinstance(s, int) and isinstance(n, int) else float(s) + float(n) * 1e-9


def _own_stamp(msg: dict) -> Optional[float]:
    """The message's own time: header.stamp, or a top-level stamp / timestamp / timeStamp of seconds and nanoseconds."""
    h = msg.get("header")
    t = _seconds(h.get("stamp")) if isinstance(h, dict) else None
    if t is None:
        for k, v in msg.items():
            if k.lower().replace("_", "") in ("stamp", "timestamp"):
                t = _seconds(v)
                if t is not None:
                    break
    return t


# --- reading -----------------------------------------------------------------------------------------------------------
def _decode_topic(path: str, topic: str, ids: list, channels: dict, messages: dict, schemas: dict, mine: dict,
                  report: dict, writer: Optional[str] = None) -> tuple:
    """([(log s, publish s, message)], key paths) for one topic, over every channel that carries it."""
    out, keys, names, bad, why = [], [], set(), 0, ""
    for i in ids:
        ms = messages.get(i, [])
        if not ms:
            continue
        _, schema, enc, _ = channels[i]
        if enc != "cdr":
            raise DdsLogError(f"{path}: {topic}'s messages are encoded as {enc!r}, which isn't read (DDS's is cdr)")
        name, t = _topic_type(path, topic, schemas.get(schema), mine)
        if not isinstance(t, cdr.Struct):
            raise DdsLogError(f"{path}: {topic}'s type {name} is a union, which isn't read as a message")
        names.add(_plain_name(name))
        codec = cdr.Codec(t, [m[2] for m in ms], writer)
        if codec.why_not() and all(w is None for w, _ in codec.ways.values()):
            raise DdsLogError(f"{path}: {topic}'s messages don't fit its type ({name}): {codec.why_not()}")
        if codec.note:
            report["warnings"].append(f"{topic}: {codec.note}")
        keys = keys or _key_paths(t)
        for log, pub, data in ms:
            try:
                out.append((log / 10 ** 9, pub / 10 ** 9, codec.decode(data)))   # whole ns: exact to the double's last bit
            except (cdr.CdrError, ValueError) as e:
                bad, why = bad + 1, why or str(e)
    if len(names) > 1:
        raise DdsLogError(f"{path}: {topic} carries different types at once ({sorted(names)}), so its fields can't be told apart")
    if not out:
        raise DdsLogError(f"{path}: {topic} has no messages")
    if bad > max(1, MAX_BAD_SHARE * (bad + len(out))):
        raise DdsLogError(f"{path}: {bad} of {topic}'s {bad + len(out)} messages don't fit its type ({why}): is it the "
                          f"right definition?")
    if bad:
        report["warnings"].append(f"{topic}: skipped {bad} message(s) that don't fit the topic's type ({why})")
    return out, keys


def read_log(path: str, columns: Sequence[str], resample_hz: float, hold_columns: Sequence[str] = (),
             quaternion_groups: Sequence[Sequence[str]] = (), angle_columns: Optional[dict] = None,
             native_columns: Sequence[str] = (), span_exempt: Sequence[str] = (),
             type_files: Sequence[str] = (), stamp: str = "header", writer: Optional[str] = None) -> tuple:
    """Returns (DataFrame with the time column + one column per reference on a uniform grid, report)."""
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise DdsLogError(f"{path}: empty or missing log file")
    columns = list(dict.fromkeys(columns))
    mine = load_types(type_files)
    topics, channels, messages, schemas, notes = _read_mcap(
        path, lambda topic: any(r.startswith((topic + ".", topic + "[")) for r in columns))
    report = {"topics": {}, "warnings": []}
    if notes.get("cut"):
        report["warnings"].append(notes["cut"])
    if notes.get("chunks"):
        report["warnings"].append(f"skipped {notes['chunks']} damaged block(s) of the log; their messages are lost")
    if notes.get("odd"):
        report["warnings"].append(f"passed over {notes['odd']} record(s) of a kind MCAP doesn't have, or damaged; any "
                                  f"messages in them are lost")
    if notes.get("stray"):
        report["warnings"].append(f"skipped {notes['stray']} damaged record(s)")
    if not topics:
        raise DdsLogError(f"{path}: no topics in the log")
    wanted: dict = {}
    for ref in columns:
        got = split_reference(ref, list(topics))
        if got is None:
            raise DdsLogError(f"{path}: {ref!r} doesn't name a topic in the log and a field, as <Topic>.<field> "
                              f"(topics: {sorted(topics)})")
        wanted.setdefault(got[0], {}).setdefault(got[1], []).append((ref, got[2]))
    series, clock, own_of = {}, {}, {}
    for topic, picks in wanted.items():
        msgs, keys = _decode_topic(path, topic, topics[topic], channels, messages, schemas, mine, report, writer)
        for sel, refs in picks.items():
            source = topic if sel is None else f"{topic}[{sel}]"
            rows = msgs
            label = refs[0][0]
            if sel is None and keys:
                found = {}
                for _, _, m in msgs:
                    found.setdefault(tuple(_text(_get(m, k, label)) for k in keys), None)
                    if len(found) > 50:
                        break
                if len(found) > 1:
                    show = [f"{topic}[{', '.join(f'{k}={v}' for k, v in zip(keys, vs))}]" for vs in list(found)[:8]]
                    raise DdsLogError(f"{path}: {topic} carries {'over 50' if len(found) > 50 else len(found)} instances, "
                                      f"told apart by {', '.join(keys)}; pick one, e.g. {show} ([*] takes them all)")
            elif sel is not None and sel.strip() != "*":
                want = _selector(sel, label)
                rows = [x for x in msgs if all(_same(_get(x[2], k, label), v) for k, v in want)]
                if not rows:
                    have = sorted({", ".join(f"{k}={_text(_get(m, k, label))}" for k, _ in want) for _, _, m in msgs})
                    raise DdsLogError(f"{path}: {topic} has no messages with [{sel}] (it has: {have[:12]})")
            t, vals, used = [], {ref: [] for ref, _ in refs}, {"own": 0, "sent": 0, "logged": 0}
            for log, pub, m in rows:
                own = _own_stamp(m) if stamp == "header" else None
                how = "own" if own is not None else "sent" if stamp == "header" and pub > 0 else "logged"
                used[how] += 1
                t.append(own if own is not None else pub if how == "sent" else log)
                if own is not None:
                    own_of.setdefault(source, []).append((pub or log) - own)
                for ref, field in refs:
                    vals[ref].append(_number(_get(m, field, ref), ref))
            _fill_absent(path, source, t, vals, hold_columns, report)
            series[source] = (t, vals)
            clock[source] = {"own": "the message's own stamp", "sent": "the writer's time (DDS source timestamp)",
                             "logged": "the recorder's time"}[max(used, key=used.get)]
    _one_clock(series, clock, own_of, report)
    df, report = series_to_grid(path, series, resample_hz, hold_columns, quaternion_groups, report, clock, DdsLogError,
                                angle_columns=angle_columns, native_columns=native_columns, span_exempt=span_exempt)
    report["clock"] = ", ".join(sorted(set(clock.values())))
    return df, report


def _fill_absent(path: str, source: str, t: list, vals: dict, hold_columns, report: dict) -> None:
    """A field some messages don't carry (an optional one, a shorter list). A command that isn't there is no new
    command, so the last one holds, and messages before the first are dropped; any other is no reading (NaN). A command
    that is there and is NaN is left as it is: ingestion takes it as a stopped motor, as for PX4."""
    start = 0
    for ref, v in vals.items():
        gone = np.array([x is None for x in v])
        a = np.array([np.nan if x is None else x for x in v], dtype=float)
        if gone.all():
            raise DdsLogError(f"{path}: {ref!r} isn't in any of {source}'s messages (an optional field never sent, a "
                              f"list too short)")
        vals[ref] = a
        if gone.any() and ref in hold_columns:
            first = int(np.argmax(~gone))
            start = max(start, first)
            idx = np.maximum.accumulate(np.where(gone, 0, np.arange(len(a))))
            vals[ref] = a[idx]
            report["warnings"].append(f"{source}: {int(gone.sum())} message(s) don't give {ref}; its last command holds")
    if start:
        del t[:start]
        for ref in vals:
            vals[ref] = vals[ref][start:]


def _one_clock(series: dict, clock: dict, own_of: dict, report: dict) -> None:
    """Topics with no stamp of their own are timed by the writer. If those clocks disagree by over a second (a replayed
    recording), they're moved onto the messages' own clock, as rosbag_reader does, so every topic lines up."""
    delays = [d for v in own_of.values() for d in v]
    other = [s for s in series if s not in own_of]
    if not delays or not other:
        return
    delay = float(np.median(delays))
    if abs(delay) <= 1.0:
        return
    for s in other:
        series[s] = ([x - delay for x in series[s][0]], series[s][1])
        clock[s] += f", moved {-delay:+.0f} s onto the messages' own clock"
    report["warnings"].append(f"{', '.join(other)}: no stamp of their own, and the other topics' messages were sent "
                              f"{delay:.0f} s after their own stamps (a replayed recording?): moved onto that clock, so "
                              f"every topic lines up")


def log_paths(pattern: str) -> list:
    return [h for h in sorted(glob.glob(pattern)) if os.path.isfile(h)]
