"""#100's regression helper (stress/main_baseline_100.py): a finished calibration is reused only if it ran the same
command from the same calibration folder."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stress"))
import main_baseline_100 as MB   # noqa: E402


def _fake_run(calls):
    def run(cmd, cwd, stdout, stderr):
        calls.append(cmd)
        out = cmd[cmd.index("--out") + 1]
        os.makedirs(out, exist_ok=True)
        open(os.path.join(out, "calibrated_parameters.yaml"), "w").write("parameters: {Xu: 1.0}\n")
        return type("R", (), {"returncode": 0})()
    return run


def test_a_finished_calibration_is_reused_and_a_different_one_is_not(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(MB.subprocess, "run", _fake_run(calls))
    out = str(tmp_path / "remus-main")
    args = ("cal", "data", "spec.yaml", out, ["24-04-2018"], 20)
    first = MB.calibrate(*args)
    assert len(calls) == 1 and first["exit"] == 0 and "reused" not in first
    rec = json.load(open(out + ".done.json"))
    assert rec["command"] == MB.command(*args) and rec["cal"] == "cal"
    again = MB.calibrate(*args, reuse=True)
    assert len(calls) == 1 and again["reused"]
    MB.calibrate("cal", "data", "spec.yaml", out, ["24-04-2018"], 21, reuse=True)   # a different budget: runs
    assert len(calls) == 2
    MB.calibrate(*args)   # without reuse it always runs
    assert len(calls) == 3


def test_a_record_without_its_results_is_not_reused(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(MB.subprocess, "run", _fake_run(calls))
    out = str(tmp_path / "remus-branch")
    args = ("cal", "data", "spec.yaml", out, ["24-04-2018"], 20)
    MB.calibrate(*args)
    os.remove(os.path.join(out, "calibrated_parameters.yaml"))
    MB.calibrate(*args, reuse=True)
    assert len(calls) == 2
