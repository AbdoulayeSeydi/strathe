"""calibrate --check-tethered: the tethered recordings are used only if they predict free ones better (tether_check.py)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import strathe_cli as cli  # noqa: E402
import tether_check as tc  # noqa: E402


def _logs(folder, free=(400, 300, 200), tied=2, held=2):
    """Canonical names only: the fits are faked. Session 1 trains (free and tethered), session 2 is held out."""
    folder.mkdir()
    files, n = [], 0

    def add(date, rows, tether, src):
        nonlocal n
        n += 1
        name = f"rov-{date}-run{n}.csv"
        (folder / name).write_text("timestamp\n" + "".join(f"{i / 10}\n" for i in range(rows)))
        files.append({"file": src, "output": name, **({"tether": {"source": "cable model"}} if tether else {})})
    for k, rows in enumerate(free):
        add("01-01-2025", rows, False, f"free{k}.csv")
    for k in range(tied):
        add("01-01-2025", 500, True, f"tied{k}.csv")
    for k in range(held):
        add("02-01-2025", 100, False, f"held{k}.csv")
    (folder / "ingest_report.json").write_text(json.dumps({"sampling_rate_hz": 10.0, "files": files}))
    return [f["output"] for f in files]


def _runner(skill, fits):
    def run(c):
        if os.path.basename(c[1]) == "run_calibration.py":
            out, data = c[c.index("--output-dir") + 1], c[c.index("--data-dir") + 1]
            i = c.index("--heldout-dates") + 1 if "--heldout-dates" in c else len(c)
            held = []
            while i < len(c) and not c[i].startswith("--"):
                held.append(c[i])
                i += 1
            fits.append((os.path.relpath(out), sorted(f for f in os.listdir(data) if f.endswith(".csv")), held))
            os.makedirs(out, exist_ok=True)
            x = skill["tethered" if out.endswith("tethered") else "free"]
            with open(os.path.join(out, "metrics.json"), "w") as f:
                json.dump({"optimizer": {"cost": 1.0}, "skill_vs_zero": {
                    "calibrated_heldout_full_replay": [x, x, x, -5.0, -5.0, x]}}, f)
        return 0
    return run


@pytest.mark.parametrize("tethered, used", [(0.7, True), (0.5, False), (0.6, False)])   # better, worse, a tie
def test_tethered_recordings_have_to_earn_their_place(tmp_path, capsys, tethered, used):
    names = _logs(tmp_path / "logs")
    fits = []
    out = tmp_path / "o"
    argv = ["calibrate", "--data", str(tmp_path / "logs"), "--out", str(out), "--seed", "3", "--check-tethered",
            "--skip-identifiability"]
    assert cli.main(argv, runner=_runner({"free": 0.6, "tethered": tethered}, fits)) == 0
    assert len(fits) == 5
    halves = []
    for (_, files, held), way in zip(fits[:4], ("free", "tethered") * 2):
        assert not any(n in files for n in names[5:])                    # the held-out session takes no part
        assert set(names[3:5]) <= set(files) if way == "tethered" else not set(names[3:5]) & set(files)
        assert set(names[:3]) <= set(files) and 0 < len(held) < 3
        halves.append(tuple(held))
    assert halves[0] == halves[1] and halves[2] == halves[3] and not set(halves[0]) & set(halves[2])
    assert len(halves[0]) + len(halves[2]) == 3                          # every free recording is predicted once
    _, files, held = fits[4]
    assert held == ["02-01-2025"] and set(files) == set(names if used else names[:3] + names[5:])
    record = json.load(open(out / tc.RECORD))
    assert record["chosen"] == (tc.WAYS[1] if used else tc.WAYS[0])
    said = capsys.readouterr().out
    assert ("were used" in said) == used and ("were left out" in said) == (not used)
    fits.clear()                                                          # again: the four fits are kept
    assert cli.main(argv, runner=_runner({"free": 0.6, "tethered": tethered}, fits)) == 0
    assert len(fits) == 1
    import calibration_report
    assert "Tethered recordings" in calibration_report.tether_check_note(str(out))
    assert cli.main([a for a in argv if a != "--check-tethered"], runner=_runner({"free": 0.6}, fits)) == 0
    assert calibration_report.tether_check_note(str(out)) is None         # a plain run isn't described by an old check


@pytest.mark.parametrize("free, tied", [((400,), 2), ((400, 300), 0)])
def test_without_enough_to_compare_it_says_so(tmp_path, capsys, free, tied):
    _logs(tmp_path / "logs", free=free, tied=tied)
    assert cli.main(["calibrate", "--data", str(tmp_path / "logs"), "--out", str(tmp_path / "o"), "--check-tethered"],
                    runner=lambda c: 0) == 2
    assert "needs at least two free recordings and one tethered" in capsys.readouterr().out


def test_pieces_of_one_log_stay_in_one_half_and_a_blow_up_loses():
    files = [f"/d/r{i}.csv" for i in range(5)]
    report = {"files": [{"file": "a" if i < 3 else "bc"[i - 3], "output": f"r{i}.csv"} for i in range(5)]}
    free, tied = tc.groups(report, files)
    assert not tied and len(free) == 3
    a, b = tc.halves(free, lambda p: 100)
    assert (set(files[:3]) <= set(a) or set(files[:3]) <= set(b)) and len(a) + len(b) == 5 and a and b
    bad = {"skill_vs_zero": {"calibrated_heldout_full_replay": [0.9] * 6, "diverged_heldout": {"full_replay": 1}}}
    assert tc.choose({tc.WAYS[0]: [0.1, 0.1], tc.WAYS[1]: [tc.score(bad), 0.9]}) == tc.WAYS[0]
