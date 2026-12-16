"""The DDS reader's numbers, proven (PROJECT_STATUS.md #102). Each test states a claim, why it holds, and checks it: with
exact arithmetic, over every case where the cases are finite, or on messages another DDS program made.

1. Times      a time is the double nearest to the nanoseconds sent, so it's at most half a step off (0.12 us in this century).
2. Layout     every number is read from the one place the standard puts it, in XCDR1 and XCDR2, in both byte orders.
3. Values     what comes out is bit for bit what went in.
4. Length     a message is accepted only at its type's own length: cut short anywhere, it's refused.
5. Others     messages encoded by CycloneDDS and recorded by eProsima read as the values they were given.
6. Damage     flip any one bit of a compressed recording: what's read is right, or missing and said so, or refused.
7. The same   equal messages give equal recordings, to the last bit.
8. Found      the faults other programs' files showed, kept from coming back."""
import gzip
import itertools
import json
import math
import os
import struct
import sys
from fractions import Fraction

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dds_cdr as cdr  # noqa: E402
import dds_reader as dr  # noqa: E402
from format_writers import write_mcap  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "dds")
PRIMS = [("octet", "B", 1), ("short", "h", 2), ("long", "i", 4), ("double", "d", 8)]


def _type(idl, name="S"):
    t = cdr.parse_idl([(idl, "test")])[name]
    assert not isinstance(t, Exception), t
    return t


def _plain(v):
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return [_plain(x) for x in v] if isinstance(v, (tuple, list, bytes)) else v


# 1. ------------------------------------------------------------------------------------------------------------------
def test_a_time_is_the_nearest_double():
    """Python divides two whole numbers with one correct rounding, so (s * 10^9 + n) / 10^9 is the double nearest the true
    time: off by at most half a step, 2^-23 s = 0.12 us from 2004 to 2038. Checked against exact fractions."""
    rng = np.random.default_rng(1)
    ns = rng.integers(0, 10 ** 9, 20000).tolist() + [0, 1, 10 ** 9 - 1, 5 ** 9, 2 ** 29]
    for lo, hi in ((1, 10 ** 6), (2 ** 30, 2 ** 31), (2 ** 31, 2 ** 32)):
        for s, n in zip(rng.integers(lo, hi, len(ns)).tolist(), ns):
            t, true = dr._seconds({"sec": s, "nanosec": n}), Fraction(s * 10 ** 9 + n, 10 ** 9)
            step = Fraction(math.ulp(t))
            assert abs(Fraction(t) - true) <= step / 2
            assert all(abs(Fraction(t) - true) <= abs(Fraction(u) - true) for u in (math.nextafter(t, 0), math.nextafter(t, 1e99)))
    assert math.ulp(2.0 ** 30) / 2 == 2.0 ** -23


def test_unix_stamps_are_the_rosbag_readers_to_the_last_bit():
    """rosbag_reader computes s + n * 1e-9. That is the same double for every time from 1987 to 2106, not just the ones
    tried. n * 1e-9 is within 2^-52 of n / 10^9 (two roundings of a number below 1), and the sum is then rounded once, so
    the two can differ only if n / 10^9 lies that close to a midpoint k / 2^m between doubles, k odd, m = 22, 23 or 24.
    - Exactly on one: n * 2^m = k * 10^9 needs 2^9 * 5^9 * k = 2^m * n, so 2^(m-9) divides k. But k is odd: impossible.
    - Otherwise |n / 10^9 - k / 2^m| = |n * 2^m - k * 10^9| / (10^9 * 2^m). The top is a multiple of gcd(2^m, 10^9) = 2^9
      and isn't 0, so the distance is at least 2^9 / (10^9 * 2^m) > 3e-14, over a hundred times 2^-52."""
    for m in (22, 23, 24):
        g = math.gcd(2 ** m, 10 ** 9)
        assert g == 2 ** 9 and 2 ** m // g % 2 == 0
        assert Fraction(g, 10 ** 9 * 2 ** m) > 100 * Fraction(1, 2 ** 52)
    for e, m in ((29, 24), (30, 23), (31, 22)):
        assert Fraction(math.ulp(2.0 ** e)) / 2 == Fraction(1, 2 ** m) == Fraction(math.ulp(2.0 ** (e + 1) - 1)) / 2
    rng = np.random.default_rng(2)      # and tried where it's tightest: the nanoseconds nearest each midpoint
    for m, s0 in ((22, 2 ** 31), (23, 2 ** 30), (24, 2 ** 29)):
        for k in (2 * rng.integers(0, 2 ** (m - 1), 4000) + 1).tolist():
            for n in (k * 10 ** 9 // 2 ** m, k * 10 ** 9 // 2 ** m + 1):
                if n < 10 ** 9:
                    s = int(s0 + rng.integers(0, s0))
                    assert float(s) + float(n) * 1e-9 == (s * 10 ** 9 + n) / 10 ** 9


# 2, 3. --------------------------------------------------------------------------------------------------------------
def _where(sizes, most):
    """The standard's rule, by search and not by formula: each number at the first free byte whose offset is a multiple
    of its size, or of `most` if that is smaller (8 in XCDR1, 4 in XCDR2)."""
    at, out = 0, []
    for n in sizes:
        while any(at % a for a in (1, 2, 4, 8) if a <= min(n, most)):
            at += 1
        out.append(at)
        at += n
    return out, at


def test_every_layout_of_up_to_six_numbers():
    """Alignment depends only on sizes (1, 2, 4, 8) and their order, so all 5,460 orders of up to six numbers, in both
    versions and both byte orders, are every case there is at that length. Gaps are filled with 0xAA: reading one byte of
    them would give a wrong value. Longer types follow: a position mod 8 is all the state there is, and six numbers reach
    each of the 8 (checked) with each size after it."""
    rng, reached, done = np.random.default_rng(3), {1: set(), 2: set()}, 0
    for k in range(1, 7):
        for combo in itertools.product(range(4), repeat=k):
            idl = "@final struct S { " + " ".join(f"{PRIMS[i][0]} m{j};" for j, i in enumerate(combo)) + " };"
            t = _type(idl)
            vals = [int(x) if i < 3 else float(x) for i, x in zip(combo, rng.integers(1, 120, k))]
            for version, most, encs in ((1, 8, (b"\0\1", b"\0\0")), (2, 4, (b"\0\7", b"\0\6"))):
                at, size = _where([PRIMS[i][2] for i in combo], most)
                reached[version] |= {(at_ % 8, PRIMS[i][2]) for at_, i in zip(at, combo)}
                for enc, e in zip(encs, "<>"):
                    b = bytearray(b"\xaa" * size)
                    for p, i, v in zip(at, combo, vals):
                        struct.pack_into(e + PRIMS[i][1], b, p, v)
                    assert list(cdr._decode(enc + b"\0\0" + bytes(b), t, cdr.Reading("final")).values()) == vals, idl
                    done += 1
    assert done == 4 * sum(4 ** k for k in range(1, 7)) == 21840
    assert reached[1] == {(p, n) for n in (1, 2, 4, 8) for p in range(0, 8, n)}
    assert reached[2] == {(p, n) for n in (1, 2, 4, 8) for p in range(0, 8, min(n, 4))}


@pytest.mark.parametrize("idl, code, bits", [("octet", "B", 8), ("int8", "b", 8), ("short", "h", 16), ("unsigned short", "H", 16),
                                             ("long", "i", 32), ("unsigned long", "I", 32), ("long long", "q", 64),
                                             ("unsigned long long", "Q", 64), ("float", "f", 32), ("double", "d", 64)])
def test_values_come_out_bit_for_bit(idl, code, bits):
    """Encoding the value read gives back the very bits sent. Every pattern of 8 and 16 bits; for 32 and 64, every sign and
    exponent with the smallest, largest and middle fractions, and 50,000 random ones. A 32-bit float fits a double exactly
    (24 bits in 53, and its exponents inside a double's), so widening loses nothing. (Which NaN it is may change; that it is
    one doesn't.)"""
    if bits <= 16:
        pats = range(1 << bits)
    else:
        frac = 23 if bits == 32 else 52
        pats = [(hi << frac) | lo for hi in range(1 << (bits - frac)) for lo in (0, 1, 1 << (frac - 1), (1 << frac) - 1)]
        pats += np.random.default_rng(4).integers(0, 1 << bits, 50000, dtype=np.uint64).tolist() if bits == 64 else \
            np.random.default_rng(4).integers(0, 1 << 32, 50000).tolist()
    raw = b"".join(int(p).to_bytes(bits // 8, "little") for p in pats)
    t = _type(f"@final struct S {{ sequence<{idl}> x; }};")
    for enc in (b"\0\1", b"\0\7"):
        pad = b"\0" * (4 if enc == b"\0\1" and bits == 64 else 0)      # XCDR1 puts 8-byte numbers on multiples of 8
        got = cdr._decode(enc + b"\0\0" + struct.pack("<I", len(pats)) + pad + raw, t, cdr.Reading("final"))["x"]
        back = bytes(got) if code == "B" else struct.pack(f"<{len(got)}{code}", *got)
        if code in "fd":
            a, b = (np.frombuffer(x, "<f4" if code == "f" else "<f8") for x in (raw, back))
            num = ~np.isnan(a)
            assert np.array_equal(np.isnan(a), np.isnan(b)) and a[num].tobytes() == b[num].tobytes()
        else:
            assert back == raw


# 4, 5. --------------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def cyclone():
    d = json.loads(gzip.open(os.path.join(FIX, "cyclonedds_11_1_1_types.json.gz")).read())
    out = []
    for r in d["rows"]:
        raw = [bytes.fromhex(h) for h, _ in r["messages"]]
        out.append((r, cdr.Codec(_type(r["idl"], r["type"]), raw), raw))
    return out


def test_cyclonedds_messages_read_as_the_values_given(cyclone):
    """2,560 messages of 160 random types, made by a DDS implementation that shares no code with ours: every encoding, with
    nested types, lists, strings, enums, bitmasks, unions and optional members."""
    encs = set()
    for r, codec, raw in cyclone:
        for b, (_, want) in zip(raw, r["messages"]):
            assert repr(_plain(codec.decode(b))) == repr(want), r["idl"]
            encs.add(b[:2].hex())
    assert encs == {"0000", "0001", "0002", "0003", "0006", "0007", "0008", "0009", "000a", "000b"}
    assert sum(len(raw) for _, _, raw in cyclone) == 2560


def _as_set(got, want):
    """Is this the value Fast DDS was given? Its maps are written as their pairs."""
    if isinstance(want, dict) and "$map" in want:
        return len(got) == len(want["$map"]) and all(k in got and _as_set(got[k], x) for k, x in want["$map"])
    if isinstance(want, dict):
        return list(got) == list(want) and all(_as_set(got[k], x) for k, x in want.items())
    if isinstance(want, list):
        return len(got) == len(want) and all(map(_as_set, got, want))
    return repr(got) == repr(want)


def test_fast_dds_messages_read_as_the_values_given():
    """Messages of 160 random types and a tenth of eProsima's own test types, made by Fast DDS 3.6.3, which writes some maps,
    arrays, wide strings and XCDR1 parameters in its own way. Only what LOG_FORMATS.md lists is refused."""
    d = json.loads(gzip.open(os.path.join(FIX, "fastdds_3_6_3_types.json.gz")).read())
    types = {f: cdr.parse_idl([(text, f)]) for f, text in d["idl"].items()}
    right, refused, encs = 0, set(), set()
    for r in d["rows"]:
        raw = [bytes.fromhex(h) for h, _ in r["messages"]]
        codec = cdr.Codec(types[r["file"]][r["type"]], raw)
        for b, (_, want) in zip(raw, r["messages"]):
            try:
                got = codec.decode(b)
            except cdr.CdrError as e:
                refused.add(str(e))
                continue
            assert _as_set(got, want), (r["type"], b.hex(), got, want)
            encs.add(b[:2].hex())
            right += 1
    assert refused == {"a long double field, which isn't read", "a wchar field, which isn't read",
                       "a wstring in XCDR1, which vendors write in different ways"}
    assert encs == {"0000", "0001", "0002", "0003", "0006", "0007", "0008", "0009", "000a", "000b"}
    assert right == 2213


def test_where_fast_dds_writes_its_own_way():
    """Each habit on its own, in bytes Fast DDS 3.6.3 wrote: read right, and not as the standard's layout would have it."""
    for idl, enc, body, want in (
            ("@final struct S { map<string, int8> m; };", "0007", "01000000040000006b31350034", {"m": {"k15": 52}}),
            ("@mutable struct S { map<string, int8> m; string s; };", "000b",
             "20000000" "00000050" "01000000" "040000006b383800" "80000000" "01000050" "02000000" "5a00", None),
            ("typedef unsigned short T[1]; @final struct S { T m[3]; };", "0007", "060000000000672b0000", {"m": [[0], [11111], [0]]}),
            ("@final struct S { wstring w; };", "0007", "0400000037005a005a005800", {"w": "7ZZX"})):
        b = bytes.fromhex(enc + "0000" + body)
        if want is None:                               # the map's size in the message is its count, 1: it's 13 bytes long
            b = b[:4] + struct.pack("<I", len(b) - 8) + b[8:]
            want = {"m": {"k88": -128}, "s": "Z"}
        t = _type(idl)
        assert _plain(cdr.Codec(t, [b]).decode(b)) == want, idl
        with pytest.raises((cdr.CdrError, AssertionError)):
            assert _plain(cdr._decode(b, t, cdr.Reading())) == want


def test_alignment_after_a_mutable_part_in_xcdr1():
    """After a @mutable part, CycloneDDS aligns 8-byte numbers from the message's start and Fast DDS from the part's last
    member. Each is read as it was written, and a message that fits both with different values is refused."""
    t = _type("@mutable struct M { long a; }; @final struct S { M m; double d; };")
    head = bytes.fromhex("00010000" "00000400" "07000000" "023f0000")        # d then starts 12 bytes in, 8 after `a`
    for pad in (b"\0" * 4, b""):
        b = head + pad + struct.pack("<d", 2.5)
        assert cdr.Codec(t, [b]).decode(b) == {"m": {"a": 7}, "d": 2.5}
    t = _type("@mutable struct M { long a; }; @final struct S { M m; double d; M n; long e; double f; };")
    #                  m: header, a=7, end           d, n: one way's bytes 4 ahead of the other's        e, f
    body = bytes.fromhex("00000400" "07000000" "023f0000" + "01000000" * 2 + "00000400" "00000400" "023f0000" "023f0000"
                         "05000000" + "00000000" "0000f03f")
    both = [cdr._decode(bytes.fromhex("00010000") + body, t, cdr.Reading(returns=r)) for r in (True, False)]
    assert (both[0]["n"], both[0]["e"], both[0]["f"]) == ({"a": 0x3f02}, 5, 1.0)
    assert (both[1]["n"], both[1]["e"], both[1]["f"]) == ({"a": 0x40000}, 0x3f02, 1.0)
    b = bytes.fromhex("00010000") + body
    assert "two ways" in cdr.Codec(t, [b]).why_not() and "dds_writer" in cdr.Codec(t, [b]).why_not()
    assert [cdr.Codec(t, [b], w).decode(b) for w in ("cyclonedds", "fastdds")] == both


def test_dds_writer_settles_it_from_the_ingest_spec(tmp_path):
    """The message above in a recording: refused, then read either way as the spec says. Where only one way fits, a wrong
    dds_writer is refused rather than believed."""
    idl = "@mutable struct M { long a; }; @final struct S { M m; double d; M n; long e; double f; };"
    body = bytes.fromhex("00010000" "00000400" "07000000" "023f0000" "0100000001000000" "0000040000000400" "023f0000023f0000"
                         "05000000" "00000000" "0000f03f")
    p, cols = str(tmp_path / "a.mcap"), ["T.e"]
    write_mcap(p, [("T", "S", "omgidl", idl, "cdr")], [(0, k * 10 ** 8, k * 10 ** 8, body) for k in range(1, 30)])
    with pytest.raises(dr.DdsLogError, match="dds_writer"):
        dr.read_log(p, cols, 10)
    for writer, e in (("cyclonedds", 5), ("fastdds", 0x3f02)):
        assert set(dr.read_log(p, cols, 10, writer=writer)[0]["T.e"]) == {e}
    plain = bytes.fromhex("00010000" "00000400" "07000000" "023f0000") + struct.pack("<d", 2.5)       # Fast DDS's
    t = _type("@mutable struct M { long a; }; @final struct S { M m; double d; };")
    assert cdr.Codec(t, [plain], "fastdds").decode(plain)["d"] == 2.5
    assert cdr.Codec(t, [plain], "cyclonedds").why_not()


def test_padding_settles_only_when_nothing_else_does():
    """Both ways fit, but one skips a 3 as if it were padding: the other is right. With something in both ways' padding,
    as Fast DDS can leave there, neither is believed."""
    t = _type("@mutable struct M { long a; }; @final struct S { M m; double d; M n; long e; double f; };")
    def message(gap, last):
        return bytes.fromhex("00010000" "00000400" "07000000" "023f0000") + struct.pack("<I", gap) + bytes.fromhex(
            "01000000" "0000040000000400" "023f0000023f0000" "05000000") + struct.pack("<I", last) + bytes.fromhex("0000f03f")
    fits = [cdr._decode(message(0, 0), t, cdr.Reading(returns=r)) for r in (True, False)]
    assert fits[0] != fits[1]
    codec = cdr.Codec(t, [message(0, 0)])
    assert codec.ways[b"\0\1"][0] == cdr.Reading() and "padding" in codec.note       # Fast DDS's way would skip the 5
    assert "two ways" in cdr.Codec(t, [message(3, 0)]).why_not()


def test_alignment_after_an_optional_member_in_xcdr1():
    """The same for an optional member, there or absent: the first two are Fast DDS 3.6.3's bytes, the last CycloneDDS's way."""
    t = _type("@final struct S { @optional long o; double d; };")
    for body, o in (("00000000" "0000000000000440", None), ("00000400" "07000000" "0000000000000440", 7),
                    ("00000000" "00000000" "0000000000000440", None)):
        b = bytes.fromhex("00010000" + body)
        assert cdr.Codec(t, [b]).decode(b) == {"o": o, "d": 2.5}


def test_text_with_zero_bytes_settles_which_reading_is_right():
    """An array of one-string arrays, by Fast DDS's run-time types: each string's own size could be read as the string's
    length, and its length as four characters, three of them zero."""
    t = _type("typedef string T[1]; @final struct S { T m[2]; };")
    b = bytes.fromhex("00070000" "19000000" "07000000" "03000000" "613700" "00" "06000000" "02000000" "5800" "0000")
    b = b[:4] + struct.pack("<I", 22) + b[8:-2]
    assert [cdr._decode(b, t, cdr.Reading(headers=h))["m"] for h in ("standard", "levels")] == [
        [["\3\0\0\x00a7"], ["\2\0\0\0X"]], [["a7"], ["X"]]]
    assert cdr.Codec(t, [b]).decode(b) == {"m": [["a7"], ["X"]]}


def test_a_bare_autoid_is_hashed():
    """XTypes gives @autoid's value the default HASH; reading it as SEQUENTIAL would lose the fields without an error."""
    ids = [[m.id for m in _type(f"@mutable {a} struct S {{ long color; long size; }};").members]
           for a in ("@autoid", "@autoid(HASH)", "@autoid(SEQUENTIAL)", "")]
    assert ids[0] == ids[1] and ids[2] == ids[3] == [0, 1]


def test_custom_annotations_and_bitsets_that_inherit():
    t = _type("@annotation Unit { string value default \"m\"; enum K { A, B }; K k default A; }; bitset P { bitfield<3> a; "
              "bitfield<2>; }; bitset Q : P { bitfield<4, short> b; }; @final struct S { @Unit(value=\"s\") Q q; };")
    got = cdr._decode(b"\0\7\0\0" + struct.pack("<H", 5 | 0b11 << 3 | 0b1110 << 5), t, cdr.Reading())
    assert got == {"q": {"a": 5, "b": -2}}


def test_a_message_cut_short_anywhere_is_refused(cyclone):
    """Reading visits every byte of a message, in order, and each read first checks that its bytes are there. So any cut
    leaves some read without its bytes: every cut of every message of 4 bytes or more is tried."""
    cuts = 0
    for r, codec, raw in cyclone:
        for b in raw[:2]:
            for n in range(2, len(b)):
                with pytest.raises(cdr.CdrError):
                    codec.decode(b[:n])
                cuts += 1
    assert cuts > 50000


def test_a_message_longer_than_its_type_is_refused(cyclone):
    """A message may carry up to 3 bytes of padding and no more."""
    for _, codec, raw in cyclone:
        want = codec.decode(raw[0])
        for n in range(1, 12):
            if n <= 3:
                assert repr(codec.decode(raw[0] + b"\0" * n)) == repr(want)
            else:
                with pytest.raises(cdr.CdrError):
                    codec.decode(raw[0] + b"\0" * n)


def test_recordings_made_by_eprosimas_recorder():
    """Files from eProsima's own repository: its recorder's container, type text and data, untouched. The ROS 2 one names
    nested types fastdds/..., which had been refused."""
    f = os.path.join(FIX, "one_writer_change_partition.mcap")
    tp, ch, ms, sc, notes = dr._read_mcap(f, lambda t: True)
    got = [m for _, _, m in dr._decode_topic(f, "HelloWorldTopic", tp["HelloWorldTopic"], ch, ms, sc, {}, {"warnings": []})[0]]
    assert not notes and got == [{"index": i, "message": "HelloWorld", "valor_x": 10 * i, "valor_y": 10 * i} for i in range(1, 101)]
    f = os.path.join(FIX, "ros2_talker.mcap")
    tp, ch, ms, sc, notes = dr._read_mcap(f, lambda t: True)
    assert not notes and set(tp) == {"/ddsrecorder/status", "ros_discovery_info", "/chatter", "/rosout"}
    read = {t: [m for _, _, m in dr._decode_topic(f, t, ids, ch, ms, sc, {}, {"warnings": []})[0]] for t, ids in tp.items()}
    assert [m["data"] for m in read["/chatter"]] == [f"Hello World: {i}" for i in range(1, 11)]
    assert all(m["name"] == "talker" and f"Hello World: {i}" in m["msg"] for i, m in enumerate(read["/rosout"], 1))
    assert len(read["ros_discovery_info"][0]["gid"]["data"]) == 16


# 6. ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("compression", ["zstd", "lz4", "chunks"])
def test_any_one_bit_flipped(tmp_path, compression):
    """Every block of messages carries a CRC-32, which catches every error confined to 32 bits in a row, so any single
    flipped bit. Every bit of a small recording is flipped in turn. Allowed: the same values, or fewer of them with a warning,
    or a refusal. Never a wrong value, and never fewer in silence. (Messages outside a block, which some recorders write
    when compression is off, have no checksum in the file format: damage there can't always be told.)"""
    idl = "@final struct S { long n; double x; };"
    msgs = [(0, 10 ** 18 + k, 10 ** 18 + k, b"\0\7\0\0" + struct.pack("<id", k, k * .1)) for k in range(6)]
    p = str(tmp_path / "a.mcap")
    write_mcap(p, [("T", "S", "omgidl", idl, "cdr")], msgs, compression, chunk=3)
    good, want = open(p, "rb").read(), [(m[1], m[1], {"n": k, "x": k * .1}) for k, m in enumerate(msgs)]
    seen = {"same": 0, "fewer": 0, "refused": 0}

    def read():
        tp, ch, ms, sc, notes = dr._read_mcap(p, lambda t: True)
        if "T" not in tp:
            raise dr.DdsLogError("no such topic")
        rows = dr._decode_topic(p, "T", tp["T"], ch, ms, sc, {}, {"warnings": []})[0]
        return [(round(a * 10 ** 9), m) for a, _, m in rows], notes
    ref = read()[0]
    assert [m for _, m in ref] == [w[2] for w in want]
    for i in range(len(good) * 8):
        b = bytearray(good)
        b[i // 8] ^= 1 << i % 8
        open(p, "wb").write(bytes(b))
        try:
            got, notes = read()
        except dr.DdsLogError:
            seen["refused"] += 1
            continue
        if got == ref:
            seen["same"] += 1
        else:
            assert notes and all(x in ref for x in got), (i, got, notes)
            seen["fewer"] += 1
    assert seen["fewer"] and sum(seen.values()) == len(good) * 8


# 7. ------------------------------------------------------------------------------------------------------------------
def test_the_same_messages_give_the_same_recording_in_every_encoding(tmp_path):
    """The grid is worked out from the times and values alone. Those are equal bit for bit whatever the encoding (2, 3), so
    the results are too: one signal in six encodings, compared as bytes."""
    from format_writers import DDS_STYLES, Topic, write_dds
    t = 1_750_000_000 + np.arange(400) / 20
    rng = np.random.default_rng(5)
    tops = {"A": Topic(t, {"x": rng.normal(size=400), "v[0]": rng.normal(size=400), "v[1]": rng.normal(size=400)}),
            "B": Topic(t + .013, {"y": rng.normal(size=400)})}
    out = set()
    for style in DDS_STYLES:
        p = str(tmp_path / f"{style}.mcap")
        write_dds(p, tops, styles=(style,))
        df, _ = dr.read_log(p, ["A.x", "A.v[1]", "B.y"], 17)
        out.add(df.to_numpy().tobytes())
    assert len(out) == 1


# 8. What other programs' files found wrong ----------------------------------------------------------------------------
def test_bounded_strings_in_lists_and_shifts():
    """sequence<string<20>> ends in >>, which is also IDL's shift: it closes two brackets inside a type, as in C++11."""
    t = _type("const long K = 64 >> 2; @final struct S { sequence<string<20>> a; long b[K]; };")
    body = struct.pack("<III3sxI2s2x", 18, 2, 3, b"hi\0", 2, b"x\0")      # 18 bytes: the padding after isn't counted
    got = cdr._decode(b"\0\7\0\0" + body + struct.pack("<16i", *range(16)), t, cdr.Reading("final"))
    assert (list(got["a"]), list(got["b"])) == (["hi", "x"], list(range(16)))


def test_two_readings_are_settled_only_by_an_enum_value_that_cannot_be():
    """A list of enums in XCDR2 carries its size first in some programs and not in others. Where both readings fit, the one
    that gives an enum a value it doesn't have is dropped, and that is said. Where neither can be ruled out, it's refused."""
    idl = "enum E { A, B }; @final struct S { E e[2]; uint32 n; long x[3]; };"
    with_size = struct.pack("<IIIIiii", 8, 0, 1, 1, 7, 8, 9)
    c = cdr.Codec(_type(idl), [b"\0\7\0\0" + with_size])
    assert c.why_not() == "" and c.decode(b"\0\7\0\0" + with_size)["n"] == 1 and c.note == ""      # only one reading fits
    idl = "enum E { A, B }; @final struct S { E e[2]; sequence<long> x; };"
    b = b"\0\7\0\0" + struct.pack("<IIII", 8, 0, 1, 0)      # size 8, [A, B], []: or [8?, A], [0]
    c = cdr.Codec(_type(idl), [b])
    assert list(c.decode(b)["e"]) == [0, 1] and list(c.decode(b)["x"]) == [] and "only one in which every enum value" in c.note
    idl = idl.replace("A, B", "A, B, @value(8) C")          # 8 is a value too: nothing left to tell them apart
    c = cdr.Codec(_type(idl), [b])
    assert "two ways" in c.why_not()
    with pytest.raises(cdr.CdrError):
        c.decode(b)


# 9. What planting faults in the decoder showed the tests above didn't cover --------------------------------------------
def _read(idl, enc, body, name="S"):
    t = _type(idl, name)
    b = bytes.fromhex(enc) + b"\0\0" + body
    return cdr.Codec(t, [b]).decode(b)


def _refused(idl, enc, body, name="S"):
    with pytest.raises(cdr.CdrError):
        _read(idl, enc, body, name)
    return True


def test_constants_are_worked_out():
    import operator as op
    for sign, f in (("+", op.add), ("-", op.sub), ("*", op.mul), ("/", op.floordiv), ("%", op.mod), ("|", op.or_),
                    ("&", op.and_), ("^", op.xor), ("<<", op.lshift), (">>", op.rshift)):
        idl = f"module A {{ const long P = 13; const long Q = 3; }}; const long K = ::A::P {sign} A::Q; @final struct S {{ octet x[K]; }};"
        n = f(13, 3)
        assert len(_read(idl, "0007", bytes(n))["x"]) == n and _refused(idl, "0007", bytes(n - 1)), sign
    assert _read("const long K = ~(-5); const long J = 010; @final struct S { octet a[K]; octet b[J]; };", "0007", bytes(12)) == \
        {"a": bytes(4), "b": bytes(8)}


def test_enum_and_bitmask_sizes():
    """@bit_bound up to 8 takes 1 byte, up to 16 two, up to 32 four, and a bitmask up to 64 eight."""
    for kind, bounds in (("enum", (1, 8, 9, 16, 17, 32)), ("bitmask", (1, 8, 9, 16, 17, 32, 33, 64))):
        for bits in bounds:
            n = next(k for k in (1, 2, 4, 8) if bits <= 8 * k)
            idl = f"@bit_bound({bits}) {kind} E {{ A }}; @final struct S {{ E e; octet end; }};"
            got = _read(idl, "0007", (0).to_bytes(n, "little") + b"\x2a")
            assert got["end"] == 42 and _refused(idl, "0007", bytes(n)), (kind, bits)


def test_bitsets_bit_by_bit():
    """Every 16-bit pattern of a bitset against the same bits cut out of the pattern written as text. Signed fields are
    two's complement; a bitfield without a name is a gap; a line may name several."""
    t = _type("bitset B { bitfield<3> a; bitfield<2>; bitfield<4, short> b; bitfield<1> c, d; bitfield<5, unsigned short> e; };"
              "@final struct S { sequence<B> x; };")
    n = 1 << 16
    body = struct.pack("<I", n) + np.arange(n, dtype="<u2").tobytes()
    got = cdr._decode(b"\0\1\0\0" + body, t, cdr.Reading("final"))["x"]
    for v in range(n):
        s = format(v, "016b")[::-1]
        u = [int(s[i:j][::-1], 2) for i, j in ((0, 3), (5, 9), (9, 10), (10, 11), (11, 16))]
        assert got[v] == {"a": u[0], "b": u[1] - 16 * (u[1] > 7), "c": u[2], "d": u[3], "e": u[4]}


def test_what_must_be_refused():
    assert _read("@final struct S { sequence<long, 2> x; };", "0007", struct.pack("<3i", 2, 5, 6))["x"] == (5, 6)
    assert _refused("@final struct S { sequence<long, 2> x; };", "0007", struct.pack("<4i", 3, 5, 6, 7))        # over its bound
    assert _refused("@final struct S { boolean x[3]; };", "0007", b"\1\0\2")
    deep = "@final struct S { sequence<S> x; long n; };"
    assert _read(deep, "0001", struct.pack("<iiii", 1, 0, 7, 8)) == {"x": [{"x": [], "n": 7}], "n": 8}
    assert _refused(deep, "0001", struct.pack("<200i", *[1] * 200))                    # a type holding itself, without end
    m = "@mutable struct S { @id(5) long a; @id(6) long b; };"
    part = lambda i, v, lc=2, must=0: struct.pack("<Ii", must << 31 | lc << 28 | i, v)  # noqa: E731
    size = lambda b: struct.pack("<I", len(b)) + b                                      # noqa: E731
    assert _read(m, "000b", size(part(6, 2) + part(5, 1))) == {"a": 1, "b": 2}
    assert _read(m, "000b", size(part(5, 1) + part(9, 3))) == {"a": 1, "b": None}       # one it doesn't know is passed over
    assert _refused(m, "000b", size(part(5, 1) + part(9, 3, must=1)))                   # unless it says it must be understood
    assert _refused(m, "000b", size(part(8, 1) + part(9, 3)))                           # none of them known: another type
    assert _read(m, "000b", size(b"")) == {"a": None, "b": None}
    assert _refused(m, "000b", size(struct.pack("<IIii", 4 << 28 | 5, 8, 1, 1)))        # 8 bytes written for a 4-byte number
    assert _read(m, "0003", struct.pack("<HHiHH", 5, 4, 1, 0x3F02, 0)) == {"a": 1, "b": None}
    assert _read(m, "0003", struct.pack("<HHiHH", 5, 4, 1, 0x3F02, 4))["a"] == 1        # the end mark's length means nothing
    assert _refused(m, "0003", struct.pack("<HHi", 5, 4, 1))                            # no end mark


def test_names_in_other_modules_and_types_that_are_not_read():
    idl = """module A { enum E { P, Q }; }; module B { @final union U switch (A::E) { case Q: long q; default: octet o; }; };
             @final struct S { B::U u; };"""
    assert _read(idl, "0001", struct.pack("<ii", 1, 7))["u"] == {"_d": 1, "q": 7}
    t = cdr.parse_idl([("struct F { fixed<5,2> a; long b; }; @final struct S { long c; };", "t")])
    assert "fixed" in str(t["F"]) and not isinstance(t["S"], Exception)
    for enc, how in (("0007", "utf-16-le"), ("0006", "utf-16-be")):
        raw = "dépth".encode(how)
        assert _read("@final struct S { wstring w; };", enc, len(raw).to_bytes(4, "little" if enc == "0007" else "big") + raw)["w"] == "dépth"


def test_the_type_must_fit_most_of_the_messages():
    idl = "@final struct S { boolean x; };"
    good, bad = b"\0\7\0\0\1", b"\0\7\0\0\5"
    assert cdr.Codec(_type(idl), [good] * 2 + [bad] * 2).why_not() == ""
    assert "boolean" in cdr.Codec(_type(idl), [good] * 2 + [bad] * 3).why_not()
    assert "boolean" in cdr.Codec(_type(idl), [bad]).why_not()


def test_an_unknown_enum_value_alone_says_nothing():
    """A value newer than the definition is given as its number. It isn't a doubt about how the message is laid out."""
    idl = "enum E { A, B }; bitmask F { X, Y }; @final struct S { E e; F f; E l[1]; };"
    b = b"\0\7\0\0" + struct.pack("<iIIi", 9, 0x81, 4, 1)
    c = cdr.Codec(_type(idl), [b])
    assert c.decode(b)["e"] == 9 and c.decode(b)["f"] == {"X": 1, "Y": 0} and c.note == ""
    odd = []
    cdr._decode(b, _type(idl), cdr.Reading("final"), odd)
    cdr._decode(b"\0\7\0\0" + struct.pack("<iIIi", 1, 3, 4, 0), _type(idl), cdr.Reading("final"), odd)
    assert [x[0] for x in odd] == [2, 0]


def test_hashed_member_ids_are_cyclonedds_ids():
    """The bytes are CycloneDDS's, for a @mutable @autoid(HASH) type: an id is the first 28 bits of its name's MD5."""
    for how in ("@autoid(HASH) struct S { long color; long shapesize; double u; };",
                "struct S { @hashid long color; @hashid(\"shapesize\") long shapesize; @hashid(\"u\") double u; };"):
        for h in ("00030000017f080070dda50f0400000001000000017f0800da9077040400000002000000017f08007b774e0f080000000000000000000c40027f0000",
                  "000b00001c00000070dda52f01000000da907724020000007b774e3f0000000000000c40"):
            b = bytes.fromhex(h)
            assert cdr.Codec(_type("@mutable " + how), [b]).decode(b) == {"color": 1, "shapesize": 2, "u": 3.5}


def test_mutable_members_in_every_size_code():
    """XCDR2 writes a member's size in one of eight ways (1, 2, 4, 8; given; or the member's own count times 1, 4 or 8)."""
    size = lambda b: struct.pack("<I", len(b)) + b                                      # noqa: E731
    idl = "@mutable struct S { @id(1) octet a; @id(2) short b; @id(3) long c; @id(4) double d; @id(5) long g[3];" \
          " @id(6) string s; @id(7) sequence<long> x; @id(8) sequence<double> y; @id(9) long end; };"
    for e, enc in (("<", "000b"),):
        h = lambda lc, i: struct.pack(e + "I", lc << 28 | i)                            # noqa: E731
        parts = [h(0, 1) + b"\5\0\0\0", h(1, 2) + struct.pack("<hxx", -2), h(2, 3) + struct.pack("<i", -3), h(3, 4) + struct.pack("<d", .1),
                 h(4, 5) + struct.pack("<I3i", 12, 1, 2, 3), h(5, 6) + struct.pack("<I4s", 4, b"abc\0"),
                 h(6, 7) + struct.pack("<I2i", 2, 8, 9), h(7, 8) + struct.pack("<I2d", 2, .2, .3), h(2, 9) + struct.pack("<i", 99)]
        want = {"a": 5, "b": -2, "c": -3, "d": .1, "g": (1, 2, 3), "s": "abc", "x": (8, 9), "y": (.2, .3), "end": 99}
        assert _read(idl, enc, size(b"".join(parts))) == want
        assert _read(idl, enc, size(b"".join(reversed(parts)))) == want                 # in any order
    assert _read("@mutable struct S { octet a; };", "000b", size(struct.pack("<IB3x", 0, 5))) == {"a": 5}     # padding at the end


def test_the_older_list_of_members_ends_where_it_says():
    m = "@mutable struct S { @id(1) @optional long a; @id(2) long b; };"
    p = lambda i, *v: struct.pack(f"<HH{len(v)}i", i, 4 * len(v), *v)                   # noqa: E731
    assert _read(m, "0003", p(1) + p(2, 7) + p(0x3F02)) == {"a": None, "b": 7}          # member 1, absent: not the end mark
    assert _read(m, "0003", p(1, 4) + p(2, 7) + p(0x3F02)) == {"a": 4, "b": 7}
    assert _read(m, "0003", p(9) + p(2, 7) + p(0x3F02))["b"] == 7                        # an empty one it doesn't know
    assert _read("@mutable struct S { @id(5) long a; };", "0003", p(5, 4) + p(1)) == {"a": 4}        # the RTPS end mark


def test_what_is_left_open_is_found_in_maps_too():
    t = _type("enum E { A, B }; @final struct S { map<long, E> m; };")
    assert [r.headers for r in cdr._readings(t, True)] == ["standard", "bare"]
    for headed in (True, False):
        b = struct.pack("<Iii", 1, 5, 1)
        assert _read("enum E { A, B }; @final struct S { map<long, E> m; };", "0007", (struct.pack("<I", 12) if headed else b"") + b)["m"] == {5: 1}
    assert _refused("@mutable union U switch (long) { case 0: long a; }; @final struct S { U u; };", "0007", bytes(8))
    with pytest.raises(cdr.IdlError):
        cdr.parse_idl([("union U switch (long) { long a; };", "t")])


# 10. The file around the messages -------------------------------------------------------------------------------------
def _log(tmp_path, msgs, idl="@final struct S { long n; };", name="a.mcap", **k):
    p = str(tmp_path / name)
    write_mcap(p, [("T", "S", "omgidl", idl, "cdr")], msgs, **k)
    return p


def _messages(p):
    tp, ch, ms, sc, notes = dr._read_mcap(p, lambda t: True)
    rep = {"warnings": []}
    return dr._decode_topic(p, "T", tp["T"], ch, ms, sc, {}, rep)[0], rep["warnings"], notes


def test_over_one_percent_that_do_not_fit_is_refused(tmp_path):
    """A wrong type isn't a few damaged messages. Up to 1% (or one message) may be skipped, counted, and said."""
    ok, short = b"\0\7\0\0\1\0\0\0", b"\0\7\0\0\1\0"
    for n, bad, allowed in ((3, 1, True), (198, 2, True), (197, 2, False), (297, 3, True), (296, 3, False), (1000, 11, False)):
        ms = [(0, 10 ** 18 + k, 10 ** 18 + k, short if k % 17 == 5 and k // 17 < bad else ok) for k in range(n + bad)]
        if n == 3:
            ms = [(0, 1, 1, ok), (0, 2, 2, short), (0, 3, 3, ok), (0, 4, 4, ok)]
        p = _log(tmp_path, ms)
        if allowed:
            rows, warned, _ = _messages(p)
            assert len(rows) == n and f"skipped {bad} message(s)" in warned[0] and "ends before" in warned[0]
        else:
            with pytest.raises(dr.DdsLogError, match=f"{bad} of T's {n + bad} messages don't fit"):
                _messages(p)


def test_an_encoding_that_is_not_read_among_good_messages(tmp_path):
    ms = [(0, k, k, (b"\0\x04\0\0" if k == 5 else b"\0\7\0\0") + struct.pack("<i", k)) for k in range(1, 8)]
    rows, warned, _ = _messages(_log(tmp_path, ms))
    assert [m["n"] for _, _, m in rows] == [1, 2, 3, 4, 6, 7] and "skipped 1" in warned[0]


def test_the_time_used_when_the_writers_is_missing(tmp_path):
    """The writer's time when the recording has it; 0 means it hasn't, and then the recorder's is used."""
    s, body = 1_750_000_000, lambda k: b"\0\7\0\0" + struct.pack("<i", k)              # noqa: E731
    for pub, want, clock in ((lambda ns: ns - 10 ** 9, s - 1, "writer"), (lambda ns: 0, s, "recorder")):
        ms = [(0, s * 10 ** 9 + k * 10 ** 8, pub(s * 10 ** 9 + k * 10 ** 8), body(k)) for k in range(30)]
        df, rep = dr.read_log(_log(tmp_path, ms), ["T.n"], 10)
        assert clock in rep["clock"] and df.iloc[0, 0] == want and list(df["T.n"]) == list(range(30))


def test_records_that_are_not_read_must_still_be_whole():
    """Each record eProsima's recorder wrote, index included, is whole as it is, and isn't a byte shorter or longer, or cut
    anywhere. The kinds its files don't hold are put together from MCAP's specification."""
    import zlib
    text = lambda v: struct.pack("<I", len(v)) + v                                      # noqa: E731
    att = struct.pack("<QQ", 1, 2) + text(b"n") + text(b"text/plain") + struct.pack("<Q", 5) + b"hello"
    found = [(0x09, att + struct.pack("<I", zlib.crc32(att))), (0x07, struct.pack("<HI4Q", 1, 32, 5, 6, 7, 8)),
             (0x0A, struct.pack("<5Q", 1, 2, 3, 4, 5) + text(b"n") + text(b"t"))]
    for name in ("ros2_talker", "one_writer_change_partition"):
        raw, at = open(os.path.join(FIX, name + ".mcap"), "rb").read(), 8
        while at < len(raw) - 8:
            n = int.from_bytes(raw[at + 1:at + 9], "little")
            found.append((raw[at], raw[at + 9:at + 9 + n]))
            at += 9 + n
        assert at == len(raw) - 8
    kinds = {op for op, _ in found}
    assert kinds >= {0x01, 0x02, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E}, sorted(kinds)
    for op, body in found:
        if op in (0x03, 0x04, 0x05, 0x06, 0x0F):       # the ones that are read, and the end of the data
            continue
        assert dr._other_record(op, body), op
        if op == 0x09:                                 # eProsima's recorder leaves old bytes after an attachment's checksum
            p = 16
            for code, size in (("<I", 4), ("<I", 4), ("<Q", 8)):
                p += size + struct.unpack_from(code, body, p)[0]
            body = body[:p + 4]
            assert dr._other_record(op, body)
        else:
            assert not dr._other_record(op, body + b"\0")
        assert not any(dr._other_record(op, body[:n]) for n in range(len(body))), op
    assert not dr._other_record(0x09, att[:-1] + b"x" + struct.pack("<I", zlib.crc32(att)))
    assert dr._other_record(0x09, att + bytes(4)) and not dr._other_record(0x10, b"")       # a checksum of 0: none given


def test_names_paths_and_missing_elements(tmp_path):
    assert dr._plain_name("std_msgs::msg::dds_::String_") == dr._plain_name("std_msgs/msg/String") == "std_msgs::msg::String"
    assert dr._plain_name("dds_::A_") == "A" and dr._plain_name("a::dds_x::B_") == "a::dds_x::B_" and dr._plain_name("dds_") == "dds_"
    assert dr.split_reference("T.", ["T"]) is None and dr.split_reference("Tx.a", ["T"]) is None
    assert dr.split_reference("T.a.b", ["T", "T.a"]) == ("T.a", None, "b")
    assert [dr._get({"x": (4, 5)}, f"x[{i}]", "r") for i in range(3)] == [4, 5, None]
    (tmp_path / "idl" / "deep").mkdir(parents=True)
    (tmp_path / "idl" / "deep" / "s.idl").write_text("struct S { long n; };")
    assert "S" in dr.load_types([str(tmp_path / "idl" / "**" / "*.idl")])
    (tmp_path / "e.mcap").write_bytes(b"")
    with pytest.raises(dr.DdsLogError, match="empty or missing"):
        dr.read_log(str(tmp_path / "e.mcap"), ["T.n"], 10)
    with pytest.raises(dr.DdsLogError, match="can't use T's type.*nowhere"):
        _messages(_log(tmp_path, [(0, 1, 1, b"\0\7\0\0\1\0\0\0")], idl="struct S { nowhere::X n; };"))


def test_records_out_of_place_are_counted(tmp_path):
    """A message on a channel the file never defines, and a record of no known kind."""
    p = _log(tmp_path, [(0, 10 ** 18, 10 ** 18, b"\0\7\0\0\1\0\0\0")], compression="none")
    raw = open(p, "rb").read()
    rec = lambda op, b: bytes([op]) + struct.pack("<Q", len(b)) + b                     # noqa: E731
    stray = rec(5, struct.pack("<HIQQ", 77, 0, 1, 1) + b"\0\7\0\0\1\0\0\0")
    for extra, note in ((stray, {"stray": 1}), (rec(5, b"\1"), {"stray": 1}), (rec(0x60, b"??"), {"odd": 1}), (rec(0x80, b"mine"), {"odd": 1})):
        open(p, "wb").write(raw[:8] + extra + raw[8:])
        rows, _, notes = _messages(p)
        assert notes == note and len(rows) == 1


def test_unions_by_boolean_letter_and_default():
    u = "@final union U switch (%s) { %s }; @final struct S { U u; };"
    b = u % ("boolean", "case TRUE: long y; case FALSE: octet n;")
    assert _read(b, "0007", b"\1\0\0\0" + struct.pack("<i", 9))["u"] == {"_d": True, "y": 9}
    assert _read(b, "0007", b"\0\7")["u"] == {"_d": False, "n": 7}
    c = u % ("char", "case 'a': case 'b': octet x; case 'z': default: long y;")
    for letter, rest, want in ((b"a", b"\5", {"x": 5}), (b"b", b"\6", {"x": 6}), (b"z", b"\0\0\0\7\0\0\0", {"y": 7}), (b"q", b"\0\0\0\7\0\0\0", {"y": 7})):
        assert _read(c, "0007", letter + rest)["u"] == {"_d": letter.decode(), **want}
    assert _read(u % ("long", "case 0: long a; case 1: double b;"), "0007", struct.pack("<i", 5))["u"] == {"_d": 5}      # none of them
    assert _refused("@final struct S { map<long, long> m; };", "0007", struct.pack("<I", 1 << 30))


def test_ros_short_names_and_broken_definitions():
    """ROS's short names (Header, time, duration) in a recording's own text, and definitions that can't be right."""
    sub = "\n=====\nMSG: std_msgs/Header\nbuiltin_interfaces/Time stamp\nstring frame_id\n=====\nMSG: builtin_interfaces/Time\nint32 sec\nuint32 nanosec\n" \
          "=====\nMSG: builtin_interfaces/Duration\nint32 sec\nuint32 nanosec\n"
    t = cdr.parse_msg("Header header\ntime t\nduration d\nint8 x" + sub, "p/msg/M")["p::msg::M"]
    b = b"\0\1\0\0" + struct.pack("<iII4siIiIb", 5, 6, 2, b"a\0\0\0", 1, 2, 3, 4, -1)
    assert cdr.Codec(t, [b]).decode(b) == {"header": {"stamp": {"sec": 5, "nanosec": 6}, "frame_id": "a"}, "t": {"sec": 1, "nanosec": 2},
                                           "d": {"sec": 3, "nanosec": 4}, "x": -1}
    for text, why in (("int32 = 5 =", "can't read the field"), ("Lost x", "isn't in the log's own definition")):
        with pytest.raises(cdr.IdlError, match=why):
            got = cdr.parse_msg(text, "p/msg/M")["p::msg::M"]
            if isinstance(got, Exception):
                raise got
    t = cdr.parse_idl([("enum E { A }; struct S : E { long x; };", "t")])["S"]
    assert "isn't a struct" in str(t)
    good, bad = b"\0\7\0\0\1", b"\0\7\0\0\5"
    assert "boolean" in cdr.Codec(_type("@final struct S { boolean x; };"), [good] * 9 + [bad] * 13).why_not()
