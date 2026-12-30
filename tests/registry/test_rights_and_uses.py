"""T0-40: what gate G2 asks for, since when data are held, and which sessions a use touched. On made-up records.

    python -m pytest tests/registry

Domain of the two judges below: one source of three dives. They are written from plan section 2e, not from the checker."""
import datetime
import itertools
import random
import sys
import types
from pathlib import Path
from typing import Any

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_registry_check import A, B, C, D, E, F, GONE, NOT_HELD, OPEN, PARTNER, SOURCE, SPLIT, VEHICLE, edited, named, rc, split, used, write  # noqa: E402

TODAY = datetime.date(2026, 12, 31)
LAKE, POOL = "sources/lake_rov.yaml: ", "sources/partner_x_pool.yaml: "
NO_FILES = {**NOT_HELD, "gate": "G2", "use_history": []}                   # found and licensed, not downloaded
UNLICENSED = {**OPEN, "licence_scope": "none", "gate": "G1"}
SCORED = named(edited(SPLIT, {"sessions.2.uses": ["score"], "use_history": used("fit", "score")}))
AGAIN = [*SCORED["use_history"], dict(date="2026-11-01", use="score", sessions=["s3"])]
OTHER = edited(SOURCE, {"source_id": "sea_rov", "use_history": [], "sessions": GONE, "use_class": GONE, "gate": "G3"})
BOTH = edited(VEHICLE, {"source_ids": ["lake_rov", "sea_rov"]})


def other(form, h):
    files = [dict(sha256=E, bytes=9, form="raw", places=["drive"])]
    return edited(OTHER, {"files": files + [dict(sha256=h, bytes=9, form=form, places=["pc"], **({"raw_sha256": E} if form == "converted" else {}))]})


def permission(k, v, **more):
    return {f"permissions.{k}": v, **more}


KINDS = ("commercial_use", "derived_models", "cloud_storage", "archive_copies")
# name: (the records beside the vehicle, every problem that must be reported, in any order)
CASES = {
    # gate G2, for a source that isn't CLEARED
    **{f"{k} not allowed at {g}": ([edited(SOURCE, permission(k, "not_allowed", **OPEN, gate=g))], [f"{LAKE}permissions.{k}: {g} needs 'allowed' or 'unknown', not 'not_allowed'"])
       for k in KINDS for g in ("G2", "G5")},
    **{f"{k} not allowed at G1": ([edited(SOURCE, permission(k, "not_allowed", **OPEN, gate="G1"))], []) for k in KINDS},
    **{f"{k} unknown": ([edited(SOURCE, permission(k, "unknown", **OPEN))], []) for k in KINDS},
    "unknown for a refused source": ([edited(SOURCE, permission("derived_models", "unknown", rights_status="REFUSED", state="WITHDRAWN", state_reason="asked", **{"internal_testing.permitted": False}))],
                                     [LAKE + "permissions.derived_models: G5 needs 'allowed', not 'unknown'"]),
    "no text": ([edited(SOURCE, {**OPEN, "licence.text_sha256": GONE})], [LAKE + "licence.text_sha256: G5 needs the saved licence text or the owner's confirmation"]),
    "a confirmation instead": ([edited(SOURCE, {**OPEN, "licence.text_sha256": GONE, "licence.owner_confirmation": dict(date="2026-12-25", sha256=A)})], []),
    "no attribution": ([edited(SOURCE, {**OPEN, "licence.attribution": GONE})], [LAKE + "licence.attribution: G5 needs the attribution wording"]),
    "neither at G1": ([edited(SOURCE, {**OPEN, "gate": "G1", "licence.text_sha256": GONE, "licence.attribution": GONE})], []),
    "a saved page, for testing": ([edited(SOURCE, {**OPEN, "licence_scope": "declared_on_dataset", **{f"permissions.{k}": "unknown" for k in KINDS}})], []),
    # since when it is held
    "held, but since when": ([edited(SOURCE, {"held_since": GONE})], [LAKE + "held_since: missing, and the source is held"]),
    "a partner's, since when": ([SOURCE, edited(PARTNER, {"held_since": GONE})], [POOL + "held_since: missing, and the source is held"]),
    "not held, but since": ([edited(SOURCE, {**NO_FILES, "held_since": "2026-12-22"})], [LAKE + "held_since: the source isn't held"]),
    "held since tomorrow": ([edited(SOURCE, {"held_since": "2027-01-01"})], [LAKE + "held_since: '2027-01-01' is in the future"]),
    "held since no day": ([edited(SOURCE, {"held_since": "2026-02-30"})], [LAKE + "held_since: '2026-02-30' isn't a real date or time"]),
    "held since unknown": ([edited(SOURCE, {"held_since": "unknown"})], [LAKE + "held_since: 'unknown' doesn't match ^\\d{4}-\\d{2}-\\d{2}$",
                                                                        "vehicles/rov_one.yaml: source_ids: no record for lake_rov"]),
    **{f"{scope}, held since {day}": ([edited(SOURCE, {**UNLICENSED, "licence_scope": scope, "held_since": day})],
                                      [] if good else [LAKE + "internal_testing: data without a licence that passed G2 may be tested on only if held on 2026-12-22 (P-1.9, A-085)"])
       for scope in ("none", "code_only") for day, good in (("2025-12-31", True), ("2026-12-22", True), ("2026-12-23", False))},
    "without a licence, not held": ([edited(SOURCE, {**UNLICENSED, **NOT_HELD, "use_history": []})], [LAKE + "internal_testing: data without a licence that passed G2 may be tested on only if held on 2026-12-22 (P-1.9, A-085)"]),
    "without a licence, not tested on": ([edited(SOURCE, {**UNLICENSED, "held_since": "2026-12-30", "internal_testing.permitted": False})], []),
    "a partner's new data, licence for its code": ([SOURCE, edited(PARTNER, {"held_since": "2026-12-23", "licence_scope": "code_only"})],
                                                  [POOL + "internal_testing: data without a licence that passed G2 may be tested on only if held on 2026-12-22 (P-1.9, A-085)"]),
    "a partner's new data": ([SOURCE, edited(PARTNER, {"held_since": "2026-12-23"})], [POOL + "internal_testing: data without a licence that passed G2 may be tested on only if held on 2026-12-22 (P-1.9, A-085)"]),
    **{f"a partner's new data, {scope} only claimed": ([SOURCE, edited(PARTNER, {"held_since": "2026-12-23", "licence_scope": scope})],
                                                      [POOL + "internal_testing: data without a licence that passed G2 may be tested on only if held on 2026-12-22 (P-1.9, A-085)"])
       for scope in ("explicit_data", "declared_on_dataset")},
    "a partner's data of the 22nd": ([SOURCE, edited(PARTNER, {"licence_scope": "explicit_data"})], []),
    "a licence for the code, at G2": ([edited(SOURCE, {**OPEN, "licence_scope": "code_only", "gate": "G2", "held_since": "2026-12-23"})], [
        LAKE + "internal_testing: data without a licence that passed G2 may be tested on only if held on 2026-12-22 (P-1.9, A-085)",
        LAKE + "gate: G2 needs G2, and licence_scope code_only fails it"]),
    **{f"a licence that is only claimed, held since {day}": ([edited(SOURCE, {**OPEN, "gate": "G1", "licence.text_sha256": GONE, "held_since": day})],
                                                            [] if good else [LAKE + "internal_testing: data without a licence that passed G2 may be tested on only if held on 2026-12-22 (P-1.9, A-085)"])
       for day, good in (("2026-12-22", True), ("2026-12-23", False))},
    "a licence that passed G2, held since the 23rd": ([edited(SOURCE, {**OPEN, "gate": "G2", "held_since": "2026-12-23"})], []),
    "licensed, held since yesterday": ([edited(SOURCE, {"held_since": "2026-12-30"})], []),
    "licensed, not held": ([edited(SOURCE, NO_FILES)], []),
    "not held, with files": ([edited(SOURCE, {"held": False, "held_since": GONE})], [LAKE + "held: false, but the record lists files that we have"]),
    # a copy in the cloud
    "in the cloud, allowed": ([edited(SOURCE, {"files.0.places": ["drive", "cloud"]})], []),
    "in the cloud, unknown": ([edited(SOURCE, permission("cloud_storage", "unknown", **OPEN, **{"files.1.places": ["cloud"]}))], []),
    "in the cloud, unknown, no testing": ([edited(SOURCE, permission("cloud_storage", "unknown", **OPEN, **{"files.1.places": ["cloud"], "internal_testing.permitted": False}))],
                                          [LAKE + "files[1].places: in the cloud, but permissions.cloud_storage is unknown"]),
    "in the cloud, not allowed": ([edited(SOURCE, permission("cloud_storage", "not_allowed", **OPEN, gate="G1", **{"files.0.places": ["drive", "cloud"]}))],
                                  [LAKE + "files[0].places: in the cloud, but permissions.cloud_storage is not_allowed"]),
    "not in the cloud, not allowed": ([edited(SOURCE, permission("cloud_storage", "not_allowed", **OPEN, gate="G1"))], []),
    # which sessions a use touched
    "scored once": ([SCORED], []),
    "scored twice": ([edited(SCORED, {"use_history": AGAIN})], [LAKE + "sessions[2]: a sealed session may only be scored once, and use_history has 2 score entries for it"]),
    "scored twice on one day": ([edited(SCORED, {"use_history": [*SCORED["use_history"], SCORED["use_history"][1]]})],
                                [LAKE + "sessions[2]: a sealed session may only be scored once, and use_history has 2 score entries for it"]),
    "two sealed, once each": ([edited(split("tttcss"), {"sessions.4.uses": ["score"], "sessions.5.uses": ["score"], "use_history": [
        dict(date="2026-10-01", use="score", sessions=["s4"]), dict(date="2026-11-01", use="score", sessions=["s5"])]})], []),
    "a training and a calibration session twice": ([edited(SPLIT, {"sessions.0.uses": ["fit", "score"], "sessions.1.uses": ["score"], "use_history": [
        *SPLIT["use_history"], *[dict(date="unknown", use="score", sessions=["s1", "s2"])] * 2]})], []),
    "ingested twice, scored once": ([edited(SCORED, {"sessions.2.uses": ["ingestion", "score"], "use_history": [
        *SCORED["use_history"], *[dict(date="unknown", use="ingestion", sessions=["s3"])] * 2]})], []),
    "a split entry without sessions": ([edited(SPLIT, {"use_history": used("fit")})], [LAKE + "use_history[0].sessions: missing, and the sessions are split"]),
    "not split, no sessions": ([edited(SOURCE, {"use_history": used("fit", "fit")})], []),
    "a session that isn't there": ([edited(SPLIT, {"use_history.0.sessions": ["s1", "s9"]})], [LAKE + "use_history[0].sessions: this record has no session s9"]),
    "a session named twice": ([edited(SPLIT, {"use_history.0.sessions": ["s1", "s1"]})], [LAKE + "use_history[0].sessions: s1 is listed twice"]),
    "no session named": ([edited(SPLIT, {"use_history.0.sessions": []})], [LAKE + "use_history[0].sessions: needs at least 1", "vehicles/rov_one.yaml: source_ids: no record for lake_rov"]),
    "a session that doesn't say so": ([edited(SPLIT, {"use_history.0.sessions": ["s1", "s2"]})], [LAKE + "use_history[0].sessions: s2 is named, but its uses don't have fit"]),
    "a session that isn't named": ([edited(SCORED, {"sessions.1.uses": ["score"]})], [LAKE + "sessions[1].uses: no entry of use_history for score names this session"]),
    "not split, not named": ([edited(SOURCE, {"sessions": [*SOURCE["sessions"], {**SOURCE["sessions"][0], "session_id": "s2"}], "use_history": [dict(date="unknown", use="fit", sessions=["s1"])]})],
                             [LAKE + "sessions[1].uses: no entry of use_history for fit names this session"]),
    "not split, one entry names none": ([edited(SOURCE, {"sessions": [*SOURCE["sessions"], {**SOURCE["sessions"][0], "session_id": "s2"}], "use_history": [
        dict(date="unknown", use="fit", sessions=["s1"]), dict(date="unknown", use="fit")]})], []),
    "a partner's sessions": ([SOURCE, edited(PARTNER, {"use_history.0.sessions": ["s1"]})], [POOL + "use_history[0].sessions: not a field of this record"]),
    # one file in two records
    "converted here, raw there": ([SOURCE, other("raw", C)], [f"{LAKE}files: converted file {C[:12]}... is a raw file of sources/sea_rov.yaml"]),
    "raw here, converted there": ([SOURCE, other("converted", B)], [f"sources/sea_rov.yaml: files: converted file {B[:12]}... is a raw file of sources/lake_rov.yaml"]),
    "raw in both": ([SOURCE, other("raw", B)], [f"sources/sea_rov.yaml: files: raw file {B[:12]}... already belongs to sources/lake_rov.yaml"]),
    "different files": ([SOURCE, other("converted", F)], []),
}


def run(folder, records, module=rc):
    two = any(r["source_id"] == "sea_rov" for r in records)
    write(folder, BOTH if two else VEHICLE, *records)
    return sorted(module.check(folder, today=TODAY)[1])


@pytest.mark.parametrize("name", CASES)
def test_case(tmp_path, name):
    records, problems = CASES[name]
    assert run(tmp_path, records) == sorted(problems)


NUMBERS = {"010": None, "-010": None, "+07": None, "0_7": None, "00": None, "08.5": None, "00.5": None, "1:30": None, "1:30.5": None, "0": 0, "-0": 0, "10": 10, "+10": 10,
           "0.5": 0.5, "-0.25": -0.25, "10.0": 10, "0x10": 16, "1_000": 1000, "08": "08", "2026-12-25": "2026-12-25", "'010'": "010"}


@pytest.mark.parametrize("text", NUMBERS)
def test_a_number_means_what_it_looks_like(tmp_path, text):
    if NUMBERS[text] is None:
        (tmp_path / "x.yaml").write_text(f"size_bytes: {text}\n")
        found = rc.check(tmp_path)[1]
        assert len(found) == 1 and found[0].startswith(f"x.yaml: can't be read: {text!r} has a leading zero or a colon")
    else:
        assert yaml.load(text, rc.Loader) == NUMBERS[text]


def test_plain_digits_are_never_read_as_another_number():
    """Every text of up to 4 characters from these seven: refused, still text, or the number that Python's float() reads."""
    kinds: set[object] = set()
    for n in range(1, 5):
        for text in map("".join, itertools.product("0178.-+", repeat=n)):
            try:
                value = yaml.load(text, rc.Loader)
            except yaml.YAMLError:
                kinds.add("refused")
                continue
            kinds.add(type(value))
            if isinstance(value, (int, float)):
                assert value == float(text), text
    assert kinds >= {"refused", int, float, str}


# ---------------------------------------------------------------- two judges

def rights_are_right(status, scope, gate, testing, held, since, text, confirmed, attribution, permissions, cloud):
    """Plan section 2e: gate G2, licence_scope, rights_status, A-085 and P-1.9."""
    covers = scope in {"explicit_data", "declared_on_dataset"}
    if held != (since is not None) or cloud and not held:
        return False
    if testing and (status == "REFUSED" or (not covers or gate == "G1") and (not held or since > "2026-12-22")):
        return False
    if cloud and permissions[2] != "allowed" and not (status == "UNRESOLVED" and testing and permissions[2] == "unknown"):
        return False
    if status == "CLEARED" and not (covers and attribution and set(permissions) == {"allowed"} and (confirmed or text and scope == "explicit_data")):
        return False
    if gate == "G1":
        return True
    if not covers or not attribution or not (text or confirmed) or "not_allowed" in permissions:
        return False
    if "unknown" in permissions and status != "UNRESOLVED":
        return False
    return gate == "G2" or held                                             # G3 needs its files


def test_rights_against_the_plan():
    """Exhaustive over the values below: 3 x 4 x 3 x 2 x 6 x 2 x 2 x 2 x 3 x 3 x 2 = 62,208 records."""
    seen = {True: 0, False: 0}
    case: Any
    days = [(True, "2026-12-21"), (True, "2026-12-22"), (True, "2026-12-23"), (True, None), (False, None), (False, "2026-12-22")]
    three = ("allowed", "unknown", "not_allowed")
    for case in itertools.product(
            ("CLEARED", "UNRESOLVED", "REFUSED"), ("explicit_data", "declared_on_dataset", "code_only", "none"), ("G1", "G2", "G5"), (True, False), days,
            (True, False), (True, False), (True, False), three, three, (True, False)):
        status, scope, gate, testing, (held, since), text, confirmed, attribution, commercial, storage, cloud = case
        r = {**SOURCE, "rights_status": status, "licence_scope": scope, "gate": gate, "held": held, "use_history": [], "sessions": [],
             "internal_testing": {"permitted": testing, "basis": "x"}, "licence": {k: v for k, v in SOURCE["licence"].items() if k not in ("text_sha256", "attribution")},
             "permissions": {**SOURCE["permissions"], "commercial_use": commercial, "cloud_storage": storage}}
        del r["held_since"]
        r |= {"held_since": since} if since else {}
        r |= {"state": "WITHDRAWN", "state_reason": "asked"} if status == "REFUSED" else {}
        r["licence"] |= ({"text_sha256": A} if text else {}) | ({"owner_confirmation": dict(date="2026-12-25", sha256=D)} if confirmed else {}) | ({"attribution": "x"} if attribution else {})
        r["files"] = [{**f, "places": ["drive", "cloud"] if cloud else ["drive"]} for f in SOURCE["files"]] if held or cloud else []
        want = rights_are_right(status, scope, gate, testing, held, since, text, confirmed, attribution, (commercial, "allowed", storage, "allowed"), cloud)
        found = rc.source_errors(r, TODAY)
        assert (not found) == want, (r, found)
        seen[want] += 1
    assert seen == {True: 4655, False: 57553}


ALLOWED = {"development": {"ingestion", "fit", "score", "other"}, "proper_training": {"ingestion", "fit", "score"}, "conformal_calibration": {"ingestion", "score"}}


def uses_are_right(roles, uses, history):
    """uses: a set for each session. history: [(use, the sessions' numbers as a list, or None if the entry names none)]."""
    is_split = set(roles) != {"development"}
    table = {(e, s) for e, (_, touched) in enumerate(history) for s in touched or []}
    for use, touched in history:
        if touched is None:
            if is_split:
                return False
        elif len(set(touched)) < len(touched) or any(s >= len(roles) or use not in uses[s] for s in touched):
            return False
    for s, role in enumerate(roles):
        for use in uses[s]:
            if not any(u == use and (touched is None or (e, s) in table) for e, (u, touched) in enumerate(history)):
                return False
        if role == "sealed":
            if uses[s] not in (set(), {"score"}, {"score", "ingestion"}) or sum((e, s) in table and u == "score" for e, (u, _) in enumerate(history)) > 1:
                return False
        elif not uses[s] <= ALLOWED[role]:
            return False
    return True


def test_uses_against_the_plan():
    """Random histories that fit their sessions, and then up to two changes that may break them."""
    rng, seen = random.Random(40), {True: 0, False: 0}
    every = ["ingestion", "fit", "score", "other"]
    for _ in range(20000):
        roles = rng.choice([["proper_training", "conformal_calibration", "sealed"], ["proper_training", "sealed", "sealed"], ["development"] * 3])
        history = [(use, rng.sample(range(3), rng.randint(1, 3)) if roles[0] != "development" or rng.random() < 0.6 else None) for use in rng.choices(every, k=rng.randint(0, 4))]
        if rng.random() < 0.8:                                              # mostly what the roles allow
            history = [(u, t and [s for s in t if roles[s] == "development" or u in (ALLOWED.get(roles[s]) or {"score", "ingestion"})]) for u, t in history]
            history = [(u, t) for u, t in history if t != []]
        uses = [{u for u, t in history if t is not None and s in t} for s in range(3)]
        for _ in range(rng.choice([0, 0, 1, 2])):
            s, change = rng.randrange(3), rng.randrange(4)
            if change == 0:
                uses[s] ^= {rng.choice(every)}
            elif history:
                i = rng.randrange(len(history))
                u, t = history[i]
                history[i] = [(u, None), (u, [*(t or []), rng.randrange(4)]), (rng.choice(every), t)][change - 1]
        r = edited(split("tcs"), {f"sessions.{i}.{k}": v for i in range(3) for k, v in (("role", roles[i]), ("uses", sorted(uses[i])))})
        r["use_history"] = [dict(date="unknown", use=u, **({} if t is None else {"sessions": [f"s{s}" for s in t]})) for u, t in history]
        want, found = uses_are_right(roles, uses, history), rc.source_errors(r, TODAY)
        assert (not found) == want, (roles, uses, history, found)
        seen[want] += 1
    assert min(seen.values()) > 4000, seen


# ---------------------------------------------------------------- one broken rule at a time

BREAKS = [
    ('or gate >= 2:                #', 'or gate >= 3:                #'),
    ('or gate >= 2:                #', 'or gate >= 1:                #'),
    ('or gate >= 2:                #', 'and gate >= 2:                #'),
    ('if not {"text_sha256", "owner_confirmation"} & set(licence):', 'if "text_sha256" not in licence:'),
    ('if not {"text_sha256", "owner_confirmation"} & set(licence):', 'if False:'),
    ('if "attribution" not in licence:', 'if False:'),
    ('("allowed", "unknown") if r["rights_status"] == "UNRESOLVED" else', '("allowed", "unknown") if r["rights_status"] != "CLEARED" else'),
    ('("allowed", "unknown") if r["rights_status"] == "UNRESOLVED" else ("allowed",)', '("allowed",)'),
    ('else ("allowed",)\n', 'else ("allowed",)\n        enough += ("not_allowed",)\n'),
    ('if r["held"] != ("held_since" in r):', 'if r["held"] and "held_since" not in r:'),
    ('if r["held"] != ("held_since" in r):', 'if not r["held"] and "held_since" in r:'),
    ('    out += when_errors("held_since", r.get("held_since", "unknown"), today)\n', ''),
    ('<= HELD_BY):', '< HELD_BY):'),
    ('and r.get("held_since", HELD_BY) <= HELD_BY):', '):'),
    ('not (r["held"] and r.get("held_since", HELD_BY) <= HELD_BY)', 'r.get("held_since", HELD_BY) > HELD_BY'),
    ('HELD_BY = "2026-12-22"', 'HELD_BY = "2026-12-23"'),
    ('licensed = covers_data(r) and', 'licensed = r["licence_scope"] != "none" and'),
    ('licensed = covers_data(r) and r.get("gate", "G1") != "G1" ', 'licensed = covers_data(r)'),
    ('licensed = covers_data(r) and r.get("gate", "G1") != "G1" ', 'licensed = r.get("gate", "G1") != "G1" '),
    ('r.get("gate", "G1") != "G1" ', 'r.get("gate") != "G1" '),
    ('if files and not r["held"]:', 'if False:'),
    ('if not (may == "allowed" or', 'if not (may != "not_allowed" or'),
    ('may == "unknown" and r["rights_status"] == "UNRESOLVED" and r["internal_testing"]["permitted"])', 'False)'),
    ('if "cloud" in f["places"]]', 'if f["places"] == ["cloud"]]'),
    ('        out += repeat_errors(f"use_history[{i}].sessions", names)\n', ''),
    ('for n in sorted(set(names) - set(known))]', 'for n in []]'),
    ('if use["use"] not in known[n]["uses"]]', 'if False]'),
    ('if split and not names:', 'if False:'),
    ('if split and not names:', 'if not names:'),
    ('        if unnamed := sorted(', '        if unnamed := False and sorted('),
    ('& history - open_ - set(named)', '& history - set(named)'),
    ('named.count("score") > 1:', 'named.count("score") > 2:'),
    ('if s["role"] == "sealed" and named.count', 'if named.count'),
    ('named.count("score") > 1:', 'len(named) > 2:'),
    ('if raw.get(h, name) != name]', 'if False]'),
    ('if re.match(r"[-+]?0[0-9_]|.*:", str(node.value)):', 'if re.match(r".*:", str(node.value)):'),
    ('if re.match(r"[-+]?0[0-9_]|.*:", str(node.value)):', 'if re.match(r"[-+]?0[0-9_]", str(node.value)):'),
    ('if re.match(r"[-+]?0[0-9_]|.*:", str(node.value)):', 'if re.match(r"0[0-9_]|.*:", str(node.value)):'),
    ('Loader.add_constructor("tag:yaml.org,2002:float", ', '('),
]


def broken(old, new):
    text = Path(rc.__file__).read_text(encoding="utf-8")
    assert text.count(old) == 1, (text.count(old), old)
    module = types.ModuleType("broken_registry_check")
    module.__file__ = rc.__file__
    exec(compile(text.replace(old, new), rc.__file__, "exec"), module.__dict__)
    return module


def notices(module, folder):
    for i, (records, problems) in enumerate(CASES.values()):
        (folder / str(i)).mkdir()
        if run(folder / str(i), records, module) != sorted(problems):
            return True
    for text, value in NUMBERS.items():
        try:
            if yaml.load(text, module.Loader) != value:
                return True
        except yaml.YAMLError:
            if value is not None:
                return True
    return False


def test_the_unbroken_checker_passes_the_same_way(tmp_path):
    assert not notices(broken("import math\n", "import math\n"), tmp_path)


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(tmp_path, n):
    assert notices(broken(*BREAKS[n]), tmp_path)
