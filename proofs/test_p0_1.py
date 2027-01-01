"""P-0.1: the plan has every part its manifest promises, and is the version the ledger names."""
import random
import shutil
import subprocess
import sys

import pytest

import plan_manifest as m

pytestmark = pytest.mark.proof
PLAN = m.read(m.PLAN)


def test_plan_is_complete_and_is_the_one_in_the_ledger():
    assert m.problems(PLAN, m.read(m.LEDGER), m.read(m.AMENDMENTS)) == []


@pytest.mark.parametrize("heading", m.HEADINGS)
def test_a_missing_heading_is_found(heading):
    cut = "\n".join(x for x in PLAN.split("\n") if not x.startswith(heading))
    assert f"heading {heading!r}" in m.missing(cut)


def test_other_missing_parts_are_found():
    assert m.missing(PLAN.replace(m.NOTATION, "")) == ["the notation block in section 0"]
    for i in range(1, 11):
        assert m.missing(PLAN.replace(f"\n| IC-{i} | ", "\n| gone | ")) == [f"IC-{i} in the 6A table"]
    cut = PLAN[:PLAN.index("## 16. ")]                      # a copy cut short, as in the fifth review
    assert "heading '## 16. '" in m.missing(cut) and "the Appendix A script" in m.missing(cut)


def test_any_edit_to_the_plan_is_found():
    found = m.problems(PLAN.replace("0.90", "0.80", 1), m.read(m.LEDGER), m.read(m.AMENDMENTS))
    assert len(found) == 1 and "the ledger names plan" in found[0]


def test_a_wrong_or_missing_size_or_hash_is_found():
    ledger, size = m.read(m.LEDGER), len(PLAN.encode("utf-8"))
    assert ledger.count(f"| {size:,} |") == 1
    found = m.problems(PLAN, ledger.replace(f"| {size:,} |", f"| {size + 1:,} |"), m.read(m.AMENDMENTS))
    assert found == [f"the ledger says the plan has {size + 1} bytes, it has {size}"]
    assert len(m.problems(PLAN, ledger.replace("| `REMEDIATION_PLAN.md` |", "| the plan |"), m.read(m.AMENDMENTS))) == 2


def test_amendments_run_from_001_to_107_and_a_lost_or_repeated_one_is_found():
    text, ledger = m.read(m.AMENDMENTS), m.read(m.LEDGER)
    assert set(m.recorded_amendments(text)) == {f"A-{i:03d}" for i in range(1, 108)}
    lost = "\n".join(x for x in text.split("\n") if not x.startswith("| A-045 |"))
    assert any("A-045" in x for x in m.problems(PLAN, ledger, lost))
    assert "amendment numbers have a gap" in m.problems(PLAN, ledger, lost)
    assert m.problems(PLAN, ledger, text) == []
    assert "an amendment is recorded twice" in m.problems(PLAN, ledger, text + "\n| A-045 | x |")


HASH = "0" * 64


def small(plan_ids, recorded_ids, first="A-001", last="A-003", extra=""):
    """What is said about the amendments of a small plan, its record and its row in the ledger."""
    def table(ids):
        return "".join(f"| {i} | why | what | where |\n" for i in ids)
    plan = "\n## 15. Amendments\n| # | b |\n|---|---|\n" + table(plan_ids) + "\n## 16. Rules\n| A-999 | of another table |\n"
    ledger = f"\n| `REMEDIATION_PLAN.md` | v9 ({first} to {last}) | {len(plan.encode()):,} | `{m.sha256(plan)}` | here |\n" + extra
    return [x for x in m.problems(plan, ledger, table(recorded_ids)) if not x.startswith("missing: ")]


GOOD = ["A-002", "A-001", "A-003"]                                                      # their order doesn't matter
AMENDMENT_FAULTS: dict[str, tuple[dict, list[str]]] = {
    "nothing": ({}, []),
    "twice in the plan": ({"plan_ids": [*GOOD, "A-002"]}, ["twice in the plan's section 15: ['A-002']"]),
    "twice in the record": ({"recorded_ids": [*GOOD, "A-002"]}, ["an amendment is recorded twice"]),
    "only in the record": ({"recorded_ids": [*GOOD, "A-004"]}, ["not in the plan's section 15: ['A-004']"]),
    "only in the plan": ({"plan_ids": [*GOOD, "A-004"], "last": "A-004"}, ["not in PLAN_AMENDMENTS.md: ['A-004']"]),
    "the last one gone from both": ({"plan_ids": GOOD[:2], "recorded_ids": GOOD[:2]}, [
        "the ledger names the amendments ('A-001', 'A-003'), the plan's last one is A-002"]),
    "a gap in both": ({"plan_ids": GOOD[1:], "recorded_ids": GOOD[1:]}, ["amendment numbers have a gap"]),
    "an old range": ({"last": "A-002"}, ["the ledger names the amendments ('A-001', 'A-002'), the plan's last one is A-003"]),
    "a range that begins later": ({"first": "A-002"}, ["the ledger names the amendments ('A-002', 'A-003'), the plan's last one is A-003"]),
    "no range": ({"last": "now"}, ["the ledger names the amendments None, the plan's last one is A-003"]),
    "a letter in the plan": ({"plan_ids": [*GOOD, "A-003a"]}, ["not an amendment's ID, in the plan's section 15: ['A-003a']"]),
    "a letter in the record": ({"recorded_ids": [*GOOD, "A-003a"]}, ["not an amendment's ID, in PLAN_AMENDMENTS.md: ['A-003a']"]),
    "other ways to write one": ({"recorded_ids": [*GOOD, "a-004", "A-0004", "A 4", "**A-004**", " A-004", "A004", "A-004, A-005"]}, [
        "not an amendment's ID, in PLAN_AMENDMENTS.md: ['a-004', 'A-0004', 'A 4', '**A-004**', 'A-004', 'A004', 'A-004, A-005']"]),
    "no amendment, but a word": ({"recorded_ids": [*GOOD, "Audit 3", "ID", "---"]}, []),
    "a second row": ({"extra": f"| `REMEDIATION_PLAN.md` | v8 (A-001 to A-002) | 5 | `{HASH}` | old |\n"}, ["the ledger has 2 rows for the plan"]),
    "a second row, written otherwise": ({"extra": "|REMEDIATION_PLAN.md (old)| v8 | 5 |\n"}, ["the ledger has 2 rows for the plan"]),
    "the plan named elsewhere": ({"extra": "The plan is `REMEDIATION_PLAN.md`.\n| P-0.1 | `REMEDIATION_PLAN.md` |\n"}, []),
}


def said(what):
    changes, _ = AMENDMENT_FAULTS[what]
    return small(**{"plan_ids": GOOD, "recorded_ids": GOOD, **changes})


@pytest.mark.parametrize("what", AMENDMENT_FAULTS)
def test_a_fault_in_the_amendments_is_named(what):
    assert said(what) == AMENDMENT_FAULTS[what][1]


def test_random_amendments_pass_only_if_both_have_each_once():
    rng, good = random.Random(42), 0
    for _ in range(5000):
        n = rng.randint(1, 6)
        ids = [f"A-{i:03d}" for i in range(1, n + 1)]
        plan, recorded = rng.sample(ids, n), rng.sample(ids, n)
        for table in (plan, recorded):
            if rng.random() < .35:
                rng.choice([lambda t=table: t.append(rng.choice(ids)), lambda t=table: t.pop(), lambda t=table: t.append(f"A-{n + 1:03d}"),
                            lambda t=table: t.append(f"A-{n + 1}")])()
        last = rng.choice([n, n, n, n - 1, n + 1])
        right = last > 0 and sorted(plan) == sorted(recorded) == [f"A-{i:03d}" for i in range(1, last + 1)]
        good += right
        assert (small(plan, recorded, last=f"A-{last:03d}") == []) is right, (plan, recorded, last)
    assert 500 < good < 4500


MANIFEST_BREAKS = [
    ("if len(rows) > 1:", "if False:"), ("if len(rows) > 1:", "if len(rows) > 2:"),
    ("if odd := odd_amendments(text):", "if False:"), ('("PLAN_AMENDMENTS.md", amendments)):', "):"),
    ("if twice(want):", "if False:"), ("if set(have) - set(want):", "if False:"),
    ("if rows and ledger_plan_range(ledger) != ", "if False and ledger_plan_range(ledger) != "),
    ('!= ("A-001", max(want, default=None)):', "[1] != max(want, default=None):"),
    (", c, re.I)", ", c)"), (r'r"\W*A\W*[0-9]"', r'r"\W*A-[0-9]"'), (r'r" A-[0-9]{3} "', r'r"\s*A-[0-9]{3}\s*"'),
    (r"|[^|\n]*REMEDIATION_PLAN\.md[^|\n]*\|.*", r"| `REMEDIATION_PLAN\.md` \|.*"),
]


@pytest.mark.parametrize("old, new", MANIFEST_BREAKS)
def test_each_new_rule_of_the_manifest_is_needed(old, new, monkeypatch):
    text = m.read(m.ROOT / "proofs" / "plan_manifest.py")
    assert text.count(old) == 1
    broken = {"__name__": "broken", "__file__": m.__file__}
    exec(compile(text.replace(old, new), "broken", "exec"), broken)
    assert all(said(what) == want for what, (_, want) in AMENDMENT_FAULTS.items())        # none of them fails unbroken
    monkeypatch.setattr(m, "problems", broken["problems"])

    def noticed(what):
        try:
            return said(what) != AMENDMENT_FAULTS[what][1]
        except TypeError:                                                                 # no range to look into
            return True
    assert any(noticed(what) for what in AMENDMENT_FAULTS), "nothing noticed this break"


def test_amendments_are_in_the_plans_own_words():
    def rows(text):
        found = [line.strip("| ").split(" | ") for line in text.split("\n") if m.recorded_amendments(line)]
        return {cells[0]: cells[1:4] for cells in found}                      # prompted by, change, where
    plan = rows(m.section(PLAN, "## 15. ", "## 16. "))
    assert len(plan) == 107 and all(len(cells) == 3 for cells in plan.values())
    assert rows(m.read(m.AMENDMENTS)) == plan


def test_section():
    text = "x\n## 1. a\nb\n## 2. c\nd"
    assert m.section(text, "## 1. ", "## 2. ") == "\n## 1. a\nb"
    assert m.section(text, "## 2. ", "## 3. ") == "\n## 2. c\nd"                      # the last one runs to the end
    assert m.section(text, "## 3. ", "## 4. ") == "" == m.section(text, "## 3. ", "## 2. ")


def test_the_script_itself(tmp_path):
    (tmp_path / "proofs").mkdir()
    for path in (m.PLAN, m.LEDGER, m.AMENDMENTS, m.ROOT / "proofs" / "plan_manifest.py"):
        shutil.copyfile(path, tmp_path / path.relative_to(m.ROOT))
    script = [sys.executable, str(tmp_path / "proofs" / "plan_manifest.py")]
    run = subprocess.run(script, capture_output=True, text=True)
    assert (run.returncode, run.stdout) == (0, f"ok: plan {m.sha256(PLAN)}\n")
    (tmp_path / "REMEDIATION_PLAN.md").write_text("nothing", encoding="utf-8")
    run = subprocess.run(script, capture_output=True, text=True)
    assert run.returncode == 1 and run.stdout.startswith("missing: heading '## 0. '\n")


def test_line_ends_dont_change_the_hash(tmp_path):
    (tmp_path / "crlf.md").write_bytes(PLAN.replace("\n", "\r\n").encode("utf-8"))
    assert m.sha256(m.read(tmp_path / "crlf.md")) == m.sha256(PLAN)
