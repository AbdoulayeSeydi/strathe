"""P-0.1: the plan is complete and is the version the ledger names.

    python proofs/plan_manifest.py        # exit 1 and a list of problems if anything is missing
"""
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = ROOT / "REMEDIATION_PLAN.md"
LEDGER = ROOT / "proofs" / "LEDGER.md"
AMENDMENTS = ROOT / "proofs" / "PLAN_AMENDMENTS.md"

HEADINGS = (["## 0. ", "## 1. ", "## 2. ", "### 2a. Three verification tiers",
             "### 2b. Implementation principles", "### 2c. Execution platform", "### 2d. The archive",
             "### 2e. External data", "## 3. "]
            + [f"## Phase {i}: " for i in range(8)]
            + [f"## {i}. " for i in range(10, 17)]
            + ["## Appendix A: "])
NOTATION = "**Notation and conventions used throughout"


def read(path):
    """Text with LF line ends, so a Windows checkout and the committed file read the same."""
    return Path(path).read_bytes().decode("utf-8").replace("\r\n", "\n")


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def section(text, start, end):
    a = text.find("\n" + start)
    b = text.find("\n" + end, a + 1)
    return "" if a < 0 else text[a:b if b >= 0 else len(text)]


def missing(plan):
    """What the document manifest promises and the text doesn't have."""
    lines = plan.split("\n")
    out = [f"heading {h!r}" for h in HEADINGS if sum(x.startswith(h) for x in lines) != 1]
    if NOTATION not in section(plan, "## 0. ", "## 1. "):
        out.append("the notation block in section 0")
    actuation = section(plan, "### 6A. ", "### 6B. ")
    out += [f"IC-{i} in the 6A table" for i in range(1, 11) if f"\n| IC-{i} | " not in actuation]
    if not appendix_script(plan):
        out.append("the Appendix A script")
    return out


def appendix_script(plan):
    m = re.search(r"\n## Appendix A: .*?\n```python\n(.*?)\n*```", plan, re.S)
    return m.group(1) + "\n" if m else ""


def plan_amendments(plan):
    """Amendment IDs in the section 15 tables."""
    return recorded_amendments(section(plan, "## 15. ", "## 16. "))


def recorded_amendments(text):
    return re.findall(r"^\| (A-[0-9]{3}) \|", text, re.M)


def odd_amendments(text):
    """First cells of a table that look like an amendment's ID, and that recorded_amendments() doesn't read: A-106a, a-106, A-1060."""
    cells = re.findall(r"^[ \t]*\|([^|\n]*)\|", text, re.M)
    return [c.strip() for c in cells if re.match(r"\W*A\W*[0-9]", c, re.I) and not re.fullmatch(r" A-[0-9]{3} ", c)]


def ledger_plan_hash(ledger):
    m = re.search(r"^\| `REMEDIATION_PLAN\.md` \|.*?`([0-9a-f]{64})`", ledger, re.M)
    return m.group(1) if m else None


def ledger_plan_size(ledger):
    m = re.search(r"^\| `REMEDIATION_PLAN\.md` \|[^|]*\| ([0-9,]+) \|", ledger, re.M)
    return int(m.group(1).replace(",", "")) if m else None


def ledger_plan_rows(ledger):
    return re.findall(r"^[ \t]*\|[^|\n]*REMEDIATION_PLAN\.md[^|\n]*\|.*", ledger, re.M)


def ledger_plan_range(ledger):
    """The first and the last amendment that the ledger's row for the plan names."""
    m = re.search(r"^\| `REMEDIATION_PLAN\.md` \|[^|\n]*\((A-[0-9]{3}) to (A-[0-9]{3})\) \|", ledger, re.M)
    return m.groups() if m else None


def twice(ids):
    return sorted({x for x in ids if ids.count(x) > 1})


def problems(plan, ledger, amendments):
    out = ["missing: " + x for x in missing(plan)]
    if ledger_plan_hash(ledger) != sha256(plan):
        out.append(f"the ledger names plan {ledger_plan_hash(ledger)}, the plan is {sha256(plan)}")
    size = len(plan.encode("utf-8"))
    if ledger_plan_size(ledger) != size:
        out.append(f"the ledger says the plan has {ledger_plan_size(ledger)} bytes, it has {size}")
    rows = ledger_plan_rows(ledger)
    if len(rows) > 1:
        out.append(f"the ledger has {len(rows)} rows for the plan")
    want, have = plan_amendments(plan), recorded_amendments(amendments)
    for where, text in (("the plan's section 15", section(plan, "## 15. ", "## 16. ")), ("PLAN_AMENDMENTS.md", amendments)):
        if odd := odd_amendments(text):
            out.append(f"not an amendment's ID, in {where}: {odd}")
    if twice(want):
        out.append(f"twice in the plan's section 15: {twice(want)}")
    if len(have) != len(set(have)):
        out.append("an amendment is recorded twice")
    if set(want) - set(have):
        out.append(f"not in PLAN_AMENDMENTS.md: {sorted(set(want) - set(have))}")
    if set(have) - set(want):
        out.append(f"not in the plan's section 15: {sorted(set(have) - set(want))}")
    if rows and ledger_plan_range(ledger) != ("A-001", max(want, default=None)):        # without a row, its hash and size are missed above
        out.append(f"the ledger names the amendments {ledger_plan_range(ledger)}, the plan's last one is {max(want, default=None)}")
    numbers = sorted(int(x[2:]) for x in set(have))
    if numbers != list(range(1, len(numbers) + 1)):
        out.append("amendment numbers have a gap")
    return out


if __name__ == "__main__":
    found = problems(read(PLAN), read(LEDGER), read(AMENDMENTS))
    print("\n".join(found) if found else f"ok: plan {sha256(read(PLAN))}")
    sys.exit(1 if found else 0)
