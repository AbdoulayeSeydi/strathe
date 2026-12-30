"""T0-11K: a definition in Git names partner data by registry code only, and the private list gives the rest (A-101). All codes, addresses and
hashes here are made up. BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import copy
import importlib.util
import json
import random
import re
import sys
import types

import pytest
from test_job_schema import A, B, C, FOLDER, GIB, INPUT, ROOT
from test_job_schema import definition as sample

PATH = ROOT / "jobs" / "schema" / "validate.py"
SOURCE = PATH.read_text(encoding="utf-8")


def module(source):
    m = types.ModuleType("validate_under_test")
    m.__file__ = str(PATH)
    exec(compile(source, m.__file__, "exec"), m.__dict__)
    return m


v = module(SOURCE)
FLIGHTS, POOL = {"registry_code": "partner_a_flights"}, {"registry_code": "partner_b_pool2"}
USE = "2027-01-10 fit"
ONE = {**FLIGHTS, "uri": "gs://strathe-data-partner/a/one.csv", "sha256": A, "data_use_entry": USE}
TWO = {**FLIGHTS, "uri": "gs://strathe-data-partner/a/two/", "files": [{"path": "x.csv", "sha256": B}], "data_use_entry": USE}
THREE = {**POOL, "uri": "gs://strathe-results-restricted/results/old/fit.json", "sha256": C, "data_use_entry": USE}


def definition():
    return {**sample(), "machine": {"type": "n2-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "Intel Ice Lake"}}


def submitted(*inputs, **changes):
    return {**definition(), "approval": "human", "inputs": copy.deepcopy(list(inputs) or [FLIGHTS]), **changes}


def private(*inputs, job_id="pilot-1"):
    return {"job_id": job_id, "inputs": copy.deepcopy(list(inputs))}


def check(d, project="strathe-studies"):
    return v.check_submitted(d, project)


def refused(match, d, listing, project="strathe-studies"):
    merged, errors = v.merge(d, listing, project)
    assert merged is None and len(errors) == 1 and match in errors[0], errors


def test_a_code_alone_is_accepted():
    assert check(submitted()) == check(submitted(FLIGHTS, INPUT, POOL)) == []
    assert v.check_definition(submitted())                                        # and never as a whole definition: it can't run


def test_a_code_with_anything_else_is_refused():
    """The repository is public: no address, hash, size or number of files."""
    for name, value in {"uri": ONE["uri"], "sha256": A, "files": TWO["files"], "size_bytes": 5, "rights_record": "partner_a_flights",
                        "data_use_entry": USE, "count": 3}.items():
        assert check(submitted({**FLIGHTS, name: value})) == ["inputs[0]: has a field that isn't known here"]
    for bad in ("partner_a", "Partner_a_flights", "partner_a_", "a_flights", "partner_a_flights/x", "partner_a_flights\n", "", None, 7, ["x"]):
        errors = check(submitted({"registry_code": bad}))
        assert len(errors) == 1 and errors[0].startswith("inputs[0].registry_code: "), (bad, errors)
    assert check(submitted(FLIGHTS, INPUT, FLIGHTS)) == ["inputs[2].registry_code: appears twice"]


def test_partner_data_without_a_code_is_refused_and_not_repeated():
    whole = {"uri": "gs://strathe-data-partner/secret-name.csv", "sha256": A, "rights_record": "partner_a_flights", "data_use_entry": USE}
    for x in (whole, {**whole, "uri": "gs://strathe-results-restricted/results/old/secret-name.json"},
              {**whole, "uri": "gs://strathe-data-open/secret-name.csv"}, {**whole, "rights_record": "other"},
              {**whole, "uri": "gs://strathe-results-restricted/results/a/secret-name.json", "rights_record": "other"}):
        errors = check(submitted(x))
        assert len(errors) == 1 and "registry_code alone" in errors[0] and "secret-name" not in errors[0] and A not in errors[0]
        refused("registry_code alone", submitted(x), None)
    assert check({**definition(), "inputs": [INPUT, FOLDER]}) == []               # open data are named as before


def test_strathe_ci_takes_no_partner_code():
    assert check(submitted(INPUT, FLIGHTS), "strathe-ci") == ["inputs[1].registry_code: strathe-ci runs no job on partner data"]
    refused("strathe-ci runs no job", submitted(), private(ONE), "strathe-ci")
    assert check({**definition(), "inputs": [INPUT]}, "strathe-ci") == []
    for other in ("strathe-store", "", None):
        assert check(definition(), other)[0].startswith("project: ")


def test_a_job_on_partner_data_needs_a_person_and_isnt_t1():
    assert [e.split(":")[0] for e in check(submitted(approval="none"))] == ["approval"]
    t1 = submitted(tier="T1")
    t1["labels"]["tier"], t1["checkpoint"]["uri_prefix"] = "t1", "gs://strathe-checkpoints-ci/checkpoints/pilot-1/"
    assert check(t1) == ["inputs[0].uri: a T1 job may read the open tier only"]


def test_the_merged_definition():
    d, listing = submitted(INPUT, FLIGHTS, POOL), private(THREE, ONE, TWO)
    before = copy.deepcopy((d, listing))
    merged, errors = v.merge(d, listing, "strathe-studies")
    assert errors == [] and (d, listing) == before
    whole = [{**{k: x for k, x in y.items() if k != "registry_code"}, "rights_record": y["registry_code"]} for y in (ONE, TWO, THREE)]
    assert merged == {**d, "inputs": [INPUT, *whole]} and v.check_definition(merged) == []      # in the definition's order of the codes
    merged["inputs"][2]["files"].clear()
    assert (d, listing) == before                                                               # nothing is shared
    open_one = {**definition(), "inputs": [INPUT]}
    assert v.merge(open_one, None, "strathe-ci") == (open_one, [])


def test_the_list_and_the_definition_name_the_same_codes():
    refused("there is none", submitted(), None)
    refused("names 1 codes that the definition doesn't", submitted(), private(ONE, THREE))
    refused("doesn't name partner_b_pool2, but", submitted(FLIGHTS, POOL), private(ONE))
    refused("names 1 codes that the definition doesn't", {**definition(), "inputs": [INPUT]}, private(ONE))
    refused("another job's", submitted(), private(ONE, job_id="pilot-2"))


def test_a_list_in_another_form_is_refused():
    for bad, why in [([], "should be object"), ({}, None), (private(), "at least 1"), ({**private(ONE), "note": "x"}, "a field that isn't known"),
                     (private({**ONE, "rights_record": "x"}), "inputs[0]: has a field that isn't known"), (private({**ONE, "registry_code": "x"}), "match"),
                     (private({k: x for k, x in ONE.items() if k != "data_use_entry"}), "data_use_entry: missing"),
                     (private({**ONE, "data_use_entry": None}), "data_use_entry: blank"), (private({**ONE, "sha256": "x"}), "sha256"),
                     (private({**ONE, "uri": "gs://strathe-data-open/a"}), "isn't in a restricted bucket")]:
        merged, errors = v.merge(submitted(), bad, "strathe-studies")
        assert merged is None and errors and all(e.startswith("the private list: ") for e in errors) and (why or "missing") in errors[0], (bad, errors)


MARK, CASES = "zq7secret", 3000


def spoilt(x, rng):
    """x with one place changed in a random way that shows, if a reason repeats it: each new text, key and number holds MARK or 778899."""
    x = copy.deepcopy(x)
    places = []

    def walk(y):
        for k, z in list(y.items() if isinstance(y, dict) else enumerate(y)):
            places.append((y, k))
            if isinstance(z, (dict, list)):
                walk(z)
    walk(x)
    y, k = rng.choice(places)
    bad = rng.choice([MARK, f"gs://strathe-data-partner/{MARK} /x", f"strathe-data-partner/{MARK}", f"gs://{MARK}/a", f"gs://strathe-data-partner/{MARK}/../a",
                      f"gs://strathe-data-partner/{MARK}/", f"gs://strathe-data-partner/{MARK}" + "x" * 300, f"{MARK}\0", f"{MARK}\ud800", f"../{MARK}", 778899, 778899.5,
                      float("inf"), [MARK], {MARK: MARK}, None, True, "", [{"path": f"{MARK}/a", "sha256": A}, {"path": f"{MARK}/a/b", "sha256": A}],
                      [{"path": MARK, "sha256": A}] * 2, [{"path": f"/{MARK}", "sha256": A}], "partner_z_" + MARK])
    if isinstance(y, dict) and rng.random() < .3:
        y[rng.choice([MARK, f"{MARK} key", 778899])] = bad
    else:
        y[k] = bad
    return x


def test_no_reason_repeats_what_the_list_or_an_input_says():
    """1,500 lists and 1,500 entries in Git (seed 17), each with 1 to 3 random mistakes."""
    rng, refusals, kinds = random.Random(17), 0, set()
    start = private({**ONE, "uri": f"gs://strathe-data-partner/{MARK}.csv"}, {**TWO, "uri": f"gs://strathe-data-partner/{MARK}/", "files": [{"path": f"{MARK}.csv", "sha256": B}]})
    whole = {"uri": f"gs://strathe-data-partner/{MARK}.csv", "sha256": A, "rights_record": "partner_a_flights", "data_use_entry": MARK}
    for n in range(CASES):
        if n % 2:
            listing = start
            for _ in range(rng.randint(1, 3)):
                listing = spoilt(listing, rng)
            errors = v.merge(submitted(), listing, "strathe-studies")[1]
        else:
            inputs = [dict(FLIGHTS), copy.deepcopy(whole), copy.deepcopy(INPUT)]
            for _ in range(rng.randint(1, 3)):
                inputs = spoilt(inputs, rng)
            errors = v.merge(submitted(*inputs), None, "strathe-studies")[1]
        refusals += bool(errors)
        kinds |= {re.sub(r"\d+", "0", e) for e in errors}
        assert not [e for e in errors if MARK in e or "778899" in e], errors
    assert refusals > .85 * CASES and len(kinds) > 30


def test_a_file_that_isnt_yaml_isnt_quoted():
    for text in (f"inputs: [{{registry_code: {MARK}", f"a: {MARK}: {MARK}", f"{MARK}: 1\n{MARK}: 2", f"a: *{MARK}", f"a: !{MARK} x", f"a: '{MARK}", f"? [{MARK}]\n: x"):
        with pytest.raises(ValueError, match="not readable as YAML") as e:
            v.read_definition(text)
        assert MARK not in str(e.value), text


def test_the_merged_definition_is_checked_in_full():
    many = [{**ONE, "uri": f"gs://strathe-data-partner/{i}"} for i in range(8)]
    assert v.merge(submitted(), private(*many[:7]), "strathe-studies")[1] == []
    refused("the merged definition: inputs: 8 entries, at most 7", submitted(), private(*many))
    refused("inputs[1].uri: appears twice", submitted(), private(ONE, ONE))
    refused("inputs[0].sha256: missing", submitted(), private({k: x for k, x in ONE.items() if k != "sha256"}))
    tight = submitted(max_class_b_ops=1)                                          # what an attempt needs grows with the inputs' files
    tight["max_class_b_ops"] = next(int(e.split()[-1]) for e in check(tight) if "max_class_b_ops" in e)
    assert check(tight) == []
    refused("the merged definition: max_class_b_ops: leaves", tight, private(*many[:7]))


def test_the_codes_are_those_of_the_deletion_tool():
    spec = importlib.util.spec_from_file_location("delete_partner", ROOT / "scripts" / "archive" / "delete_partner.py")
    tool = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = tool
    spec.loader.exec_module(tool)
    assert v.CODE == f"^{tool.SOURCE_ID.pattern}$"
    projects = json.loads((ROOT / "infra/projects/config.json").read_text(encoding="utf-8"))["projects"]
    assert {v.CI, v.STUDIES} <= set(projects)


def test_text_that_cant_be_sent_is_refused_everywhere():
    """Each text of a definition in turn, with each kind of bad character."""
    def places(x, path=()):
        if isinstance(x, str):
            yield path
        for k, y in x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ():
            yield from places(y, (*path, k))
    d = definition()
    found = list(places(d))
    assert len(found) == 39
    for path in found:
        for bad in ("a\0b", "\ud800", "x\udfff", "\0"):
            e = copy.deepcopy(d)
            inside = e
            for k in path[:-1]:
                inside = inside[k]
            inside[path[-1]] = bad
            assert any("holds a NUL, or half a character" in x or "is not one of" in x for x in v.check_definition(e)), (path, bad)
    assert v.sendable("\u00e9 \U0001f600 \ud7ff\ue000 \x01\n") and v.check_definition({**d, "purpose": "\u00e9 \U0001f600"}) == []


def test_the_checkpoint_bucket_is_the_tiers():
    assert [v.limits.checkpoint_bucket(t) for t in ("T1", "T2", "T3")] == ["strathe-checkpoints-ci", "strathe-checkpoints", "strathe-checkpoints"]


def test_random_lists_are_merged_whole_or_refused():
    """2,000 lists (seed 11), judged by another rule: accepted only if both name the same codes, and then nothing is lost or added."""
    rng, accepted = random.Random(11), 0
    codes = ["partner_a_x", "partner_a_y", "partner_b_z"]
    for _ in range(2000):
        ours, theirs = (rng.sample(codes, rng.randint(1, 3)) for _ in range(2))
        entries = [{**ONE, "registry_code": c, "uri": f"gs://strathe-data-partner/{c}/{i}"} for c in theirs for i in range(rng.randint(1, 3))]
        rng.shuffle(entries)
        d = submitted(*({"registry_code": c} for c in ours), *([INPUT] if rng.random() < .5 else []))
        merged, errors = v.merge(d, private(*entries), "strathe-studies")
        fits = set(ours) == set(theirs) and len(entries) + (len(d["inputs"]) - len(ours)) <= 7
        assert (merged is not None) == fits and bool(errors) != fits, errors
        if fits:
            accepted += 1
            got = sorted((x["rights_record"], x["uri"]) for x in merged["inputs"] if x["rights_record"].startswith("partner_"))
            assert got == sorted((x["registry_code"], x["uri"]) for x in entries)
    assert 200 < accepted < 1800


BREAKS = [
    ('"pattern": CODE}}, "required"', '"pattern": CODE}, "sha256": {"type": "string"}}, "required"',
     test_a_code_with_anything_else_is_refused),
    ("wrong = field_errors(x, only, at)", "wrong = []", test_a_code_with_anything_else_is_refused),
    ('if x["registry_code"] in seen:', "if False:", test_a_code_with_anything_else_is_refused),
    ('if any(uri.startswith(f"gs://{b}/") for b in NAMED_BY_CODE) or', "if", test_partner_data_without_a_code_is_refused_and_not_repeated),
    (' or record.startswith("partner_")', "", test_partner_data_without_a_code_is_refused_and_not_repeated),
    ('{"strathe-data-partner", "strathe-results-restricted"}   #', '{"strathe-data-partner"}   #', test_partner_data_without_a_code_is_refused_and_not_repeated),
    ("                if project == CI:", "                if False:", test_strathe_ci_takes_no_partner_code),
    ("    if project not in (CI, STUDIES):", "    if False:", test_strathe_ci_takes_no_partner_code),
    ("gs://strathe-data-partner/{i}", "gs://strathe-data-open/{i}", test_a_job_on_partner_data_needs_a_person_and_isnt_t1),
    ("    return out + check_definition(d, approved)", "    return out", test_a_job_on_partner_data_needs_a_person_and_isnt_t1),
    ("    wrong = check_submitted(d, project, approved)", "    wrong = []", test_strathe_ci_takes_no_partner_code),
    ("if not wrong and coded and private is None:", "if False:", test_the_list_and_the_definition_name_the_same_codes),
    ("if missing := sorted(set(lists) - named):", "if missing := []:", test_the_list_and_the_definition_name_the_same_codes),
    ("if more := len(named - set(lists)):", "if more := 0:", test_the_list_and_the_definition_name_the_same_codes),
    ('quiet or where == "inputs" or where.startswith("inputs[")', "quiet", test_no_reason_repeats_what_the_list_or_an_input_says),
    ("_list_schema(), quiet=True)", "_list_schema())", test_no_reason_repeats_what_the_list_or_an_input_says),
    ("            elif quiet:", "            elif False:", test_no_reason_repeats_what_the_list_or_an_input_says),
    ("here + name, quiet)", "here + name)", test_no_reason_repeats_what_the_list_or_an_input_says),
    (".path: isn't a plain relative path", ".path: {p} isn't a plain relative path", test_no_reason_repeats_what_the_list_or_an_input_says),
    (".path: is also a folder, and", ".path: {p} is also a folder, and", test_no_reason_repeats_what_the_list_or_an_input_says),
    ("{at}.uri: isn't in a data or results", "{at}.uri: {bucket} isn't in a data or results", test_no_reason_repeats_what_the_list_or_an_input_says),
    ('else type(e).__name__\n', 'else str(e)\n', test_a_file_that_isnt_yaml_isnt_quoted),
    ('if private["job_id"] != d["labels"]["job_id"]:', "if False:", test_the_list_and_the_definition_name_the_same_codes),
    ("for e in field_errors(private, _list_schema(), quiet=True)]", "for e in []]", test_a_list_in_another_form_is_refused),
    ('entry["properties"]["data_use_entry"] = {"type": "string"}', "pass", test_a_list_in_another_form_is_refused),
    ('if x["uri"][5:].split("/", 1)[0] not in RESTRICTED_BUCKETS]', "if False]", test_a_list_in_another_form_is_refused),
    ('for e in check_definition(whole, approved)]', "for e in []]", test_the_merged_definition_is_checked_in_full),
    (', "rights_record": x["registry_code"]})', ', "rights_record": None})', test_the_merged_definition),
    ('whole = copy.deepcopy({**d, "inputs"', 'whole = dict({**d, "inputs"', test_the_merged_definition),
    ('"\\0" not in text and', "", test_text_that_cant_be_sent_is_refused_everywhere),
    ('and not any("\\ud800" <= c <= "\\udfff" for c in text)', "", test_text_that_cant_be_sent_is_refused_everywhere),
    ('"\\ud800" <= c <= "\\udfff"', '"\\ud800" <= c <= "\\ue000"', test_text_that_cant_be_sent_is_refused_everywhere),
    ('CODE = r"^partner_[a-z]_[a-z0-9]+$"', 'CODE = r"^partner_[a-z0-9_]+$"', test_the_codes_are_those_of_the_deletion_tool),
]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, test = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in validate.py {SOURCE.count(old)} times"
    test()                                      # passes on the real code
    monkeypatch.setitem(globals(), "v", module(SOURCE.replace(old, new)))
    try:
        test()
    except NameError:                           # the break itself is wrong, so it shows nothing
        raise
    except Exception:
        return
    pytest.fail(f"{test.__name__} doesn't notice {new!r}")
