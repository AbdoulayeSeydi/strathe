"""T0-11K: validate.py refuses a definition whose limits leave an attempt less than it needs, and says what would do. What the numbers mean is
tested in tests/task/, on the code that keeps to them."""
import copy
import re

import pytest
from test_job_schema import check, definition, v

L = v.limits


def least(d):
    """The definition with the smallest limits that validate.py takes: its own messages say which."""
    d = copy.deepcopy(d)
    for k in L.FIELDS.values():
        d[k] = int(k != "max_checkpoint_bytes" or d["checkpoint"] is not None)
    for _ in range(3):                                      # max_log_bytes and max_objects are part of what the others keep back
        for why in L.errors(d):
            field, n = re.fullmatch(r"(\w+): .* must be at least (\d+)", why).groups()
            d[field] = int(n)
    return d


SHAPES = [{}, {"task_count": 1, "max_retry_count": 0, "retry_exit_codes": []}, {"task_count": 1001, "parallelism": 7},
          {"checkpoint": None, "provisioning": "STANDARD", "resource_gate": {**definition()["resource_gate"], "checkpoint_bytes": 0}}, {"inputs": []}]


@pytest.mark.parametrize("changes", SHAPES, ids=str)
@pytest.mark.parametrize("field", L.FIELDS.values())
def test_the_least_is_accepted_and_one_less_is_refused(changes, field):
    d = least({**definition(), **changes})
    assert L.errors(d) == [] and [x for x in check(d) if any(k in x for k in L.FIELDS.values()) and "must be 0 without" not in x] == []
    if d[field] == 0 or field == "max_checkpoint_bytes" and d["checkpoint"] is None:
        return                                              # nothing is needed, so there is no smaller limit to refuse
    d[field] -= 1
    assert any(x.startswith(f"{field}: leaves ") for x in check(d)), check(d)


def test_the_validator_asks_the_limits(monkeypatch):
    monkeypatch.setattr(L, "errors", lambda d: ["max_objects: from the limits"])
    assert check(definition()) == ["max_objects: from the limits"]
