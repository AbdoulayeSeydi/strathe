"""P-0.1: the plan has every part its manifest promises, and is the version the ledger names."""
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


def test_amendments_run_from_001_to_090_and_a_lost_or_repeated_one_is_found():
    text, ledger = m.read(m.AMENDMENTS), m.read(m.LEDGER)
    assert set(m.recorded_amendments(text)) >= {f"A-{i:03d}" for i in range(1, 91)}
    lost = "\n".join(x for x in text.split("\n") if not x.startswith("| A-045 |"))
    assert any("A-045" in x for x in m.problems(PLAN, ledger, lost))
    assert "an amendment is recorded twice" in m.problems(PLAN, ledger, text + "\n| A-045 | x |")


def test_line_ends_dont_change_the_hash(tmp_path):
    (tmp_path / "crlf.md").write_bytes(PLAN.replace("\n", "\r\n").encode("utf-8"))
    assert m.sha256(m.read(tmp_path / "crlf.md")) == m.sha256(PLAN)
