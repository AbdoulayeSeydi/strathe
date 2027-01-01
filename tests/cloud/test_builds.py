"""T0-11Y: services/cloud/builds.py. No network. BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import sys
import types
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SOURCE = (ROOT / "services" / "cloud" / "builds.py").read_text(encoding="utf-8")

from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Missing, Transient  # noqa: E402

ID = "0a1b2c3d-1111-2222-3333-444455556666"


def module(source):
    m = types.ModuleType("builds_under_test")
    exec(compile(source, "builds_under_test.py", "exec"), m.__dict__)
    return m


b: Any = module(SOURCE)


def refused(act, *args, kind=Refused):
    with pytest.raises(kind) as e:
        act(*args)
    assert type(e.value) is kind


def unchanged(m):
    seen, build = [], {"id": ID, "status": "WORKING", "approval": {"state": "APPROVED"}, "something new": [1, None]}

    def ask(*request):
        seen.append(request)
        return build
    assert m.Builds(ask, "strathe-studies", "global").get(ID) is build
    m.Builds(ask, "strathe-studies", "us-central1").get("b-1")
    here = "https://cloudbuild.googleapis.com/v1/projects/strathe-studies/locations/"
    assert seen == [("GET", f"{here}global/builds/{ID}"), ("GET", f"{here}us-central1/builds/b-1")]


def only_an_id(m):
    def ask(*_):
        raise AssertionError("it asked")
    for bad in ("", "a/b", "../x", "a:cancel", "a?x=1", "x" * 65, "a\n", "a b", "ä", "a_b"):
        refused(m.Builds(ask, "strathe-studies", "global").get, bad)
    for project, location in (("", "global"), ("a/b", "global"), ("strathe-studies", ""), ("strathe-studies", "-"), ("strathe-studies", "us-central1/builds/x"), ("strathe-studies", "Global"), ("strathe-studies\n", "global")):
        with pytest.raises(ValueError):
            m.Builds(ask, project, location)


def failures(m):
    for given, expected in ((Missing, Refused), (Transient, Transient), (Refused, Refused)):
        def ask(*_):
            raise given
        refused(m.Builds(ask, "strathe-studies", "global").get, ID, kind=expected)
    answer: Any
    for answer in ([], None, "x"):
        refused(m.Builds(lambda *_: answer, "strathe-studies", "global").get, ID)


@pytest.mark.parametrize("test", [unchanged, only_an_id, failures], ids=lambda t: t.__name__)
def test_builds(test):
    test(b)


BREAKS = [
    (unchanged, "return answer", "return dict(answer)"),
    (unchanged, "/locations/{location}/", "/locations/global/"),
    (only_an_id, 'if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", build_id, re.ASCII):', "if False:"),
    (only_an_id, 'if not re.fullmatch(r"[A-Za-z0-9-]{1,64}"', 'if not re.match(r"[A-Za-z0-9-]{1,64}"'),
    (only_an_id, 'not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project) or ', ""),
    (only_an_id, ' or not re.fullmatch(r"global|[a-z]+-[a-z]+[0-9]+", location)', ""),
    (failures, "except Missing:", "except KeyError:"),
    (failures, "except Missing:", "except Exception:"),
    (failures, "if not isinstance(answer, dict):", "if False:"),
]


@pytest.mark.parametrize("test, old, new", BREAKS, ids=range(len(BREAKS)))
def test_a_broken_rule_is_noticed(test, old, new):
    assert SOURCE.count(old) >= 1 and old != new
    test(b)
    try:
        test(module(SOURCE.replace(old, new)))
    except (Exception, pytest.fail.Exception):
        return
    pytest.fail(f"{test.__name__} doesn't notice {old!r} -> {new!r}")
