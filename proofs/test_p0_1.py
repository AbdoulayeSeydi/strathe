"""P-0.1: the plan has every part its manifest promises, and is the version the ledger names."""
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


def test_amendments_run_from_001_to_100_and_a_lost_or_repeated_one_is_found():
    text, ledger = m.read(m.AMENDMENTS), m.read(m.LEDGER)
    assert set(m.recorded_amendments(text)) == {f"A-{i:03d}" for i in range(1, 101)}
    lost = "\n".join(x for x in text.split("\n") if not x.startswith("| A-045 |"))
    assert any("A-045" in x for x in m.problems(PLAN, ledger, lost))
    assert "amendment numbers have a gap" in m.problems(PLAN, ledger, lost)
    assert m.problems(PLAN, ledger, text) == []
    assert "an amendment is recorded twice" in m.problems(PLAN, ledger, text + "\n| A-045 | x |")


def test_amendments_are_in_the_plans_own_words():
    def rows(text):
        found = [line.strip("| ").split(" | ") for line in text.split("\n") if m.recorded_amendments(line)]
        return {cells[0]: cells[1:4] for cells in found}                      # prompted by, change, where
    plan = rows(m.section(PLAN, "## 15. ", "## 16. "))
    assert len(plan) == 100 and all(len(cells) == 3 for cells in plan.values())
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
