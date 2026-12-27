"""Two `strathe fleet` experiments, or two arena runs, started in the same second keep their own settings and output folders (T0-20). Before,
both names ended in the same time stamp, so the second one overwrote the first one's settings and its results."""
import ast
import builtins
import os
import subprocess
import sys
import time

import pytest
import yaml

import strathe_cli as cli
import strathe_web as web
from test_strathe_cli import server  # noqa: F401  (pytest fixture)

CAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def frozen(monkeypatch):
    """The clock stands still, so every experiment in the test is generated in the same second."""
    monkeypatch.setattr(time, "strftime", lambda *a: "20260102-030405")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_the_same_second_gives_each_experiment_its_own_settings_and_folder(frozen, tmp_path):
    made = [cli.experiment_with_overrides(None, {"seed_marker": i}, str(tmp_path)) for i in range(4)]
    exps = [_load(p) for p in made]
    assert len(set(made)) == 4 and [e["seed_marker"] for e in exps] == [0, 1, 2, 3]
    outs = [e["output_dir"] for e in exps]
    assert len(set(outs)) == 4 and all(os.path.isdir(o) for o in outs)


def test_one_experiment_alone_keeps_the_name_it_had_before(frozen, tmp_path):
    path = cli.experiment_with_overrides(None, {"seed_marker": 1}, str(tmp_path))
    name = cli.safe_name(f"{_load(cli.DEFAULT_FLEET_CONFIG)['name']}_custom")
    assert path == os.path.join(str(tmp_path), f"{name}_20260102-030405.yaml")
    assert _load(path)["output_dir"] == os.path.join(str(tmp_path), f"{name}_20260102-030405")


def test_the_same_name_from_different_configs_gets_different_folders(frozen, tmp_path):
    """The file is named after the config and the folder after --name, so one can clash without the other."""
    configs = []
    for n in ("one", "two"):
        configs.append(tmp_path / f"{n}.yaml")
        configs[-1].write_text(yaml.safe_dump({**_load(cli.DEFAULT_FLEET_CONFIG), "name": n}), encoding="utf-8")
    exps = [_load(cli.experiment_with_overrides(str(c), {"name": "same"}, str(tmp_path / "jobs"))) for c in configs]
    assert [e["name"] for e in exps] == ["same", "same"]
    assert exps[0]["output_dir"] != exps[1]["output_dir"]


def test_different_names_from_one_config_get_different_files(frozen, tmp_path):
    paths = [cli.experiment_with_overrides(None, {"name": n}, str(tmp_path)) for n in ("a", "b")]
    assert paths[0] != paths[1] and [_load(p)["name"] for p in paths] == ["a", "b"]
    folders = {d for d in os.listdir(tmp_path) if os.path.isdir(tmp_path / d)}
    assert folders == {os.path.basename(_load(p)["output_dir"]) for p in paths}      # no folder is left behind by a clash


def test_results_already_there_are_never_shared(frozen, tmp_path):
    first = _load(cli.experiment_with_overrides(None, {"seed_marker": 1}, str(tmp_path)))
    with open(os.path.join(first["output_dir"], "metrics.json"), "w", encoding="utf-8") as f:
        f.write("first")
    os.remove(next(tmp_path.glob("*.yaml")))                # as --save-config does when it moves the file away
    second = _load(cli.experiment_with_overrides(None, {"seed_marker": 2}, str(tmp_path)))
    assert second["output_dir"] != first["output_dir"] and os.listdir(second["output_dir"]) == []


def test_separate_processes_started_together_dont_share(tmp_path):
    """The real case: several `strathe fleet` commands at once. Every process claims its names in one step, so none can take another's."""
    go = tmp_path / "go"
    code = ("import os, sys, time, strathe_cli as c\n"
            "time.strftime = lambda *a: '20260102-030405'\n"
            "print('ready', flush=True)\n"
            f"while not os.path.exists({str(go)!r}): pass\n"
            f"print(*[c.experiment_with_overrides(None, {{'seed_marker': int(sys.argv[1]) * 100 + i}}, {str(tmp_path / 'jobs')!r}) for i in range(10)], sep='\\n')\n")
    procs = [subprocess.Popen([sys.executable, "-c", code, str(k)], cwd=CAL, stdout=subprocess.PIPE, text=True) for k in range(4)]
    assert [p.stdout.readline() for p in procs] == ["ready\n"] * 4
    go.write_text("")
    paths = [line for p in procs for line in p.communicate(timeout=120)[0].split("\n") if line]
    assert [p.returncode for p in procs] == [0] * 4
    exps = [_load(p) for p in paths]
    assert len(set(paths)) == len({e["output_dir"] for e in exps}) == 40
    assert sorted(e["seed_marker"] for e in exps) == sorted(k * 100 + i for k in range(4) for i in range(10))


def _out(command):
    return command[command.index("--out") + 1]


def test_arena_runs_in_the_same_second_get_their_own_folders(frozen, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "JOBS_DIR", str(tmp_path / "jobs"))
    calls = []
    for task in ("docking", "docking", "waypoint", "docking"):
        assert cli.main(["arena", "--task", task], runner=lambda c: calls.append(c) or 0) == 0
    names = ["arena_docking_20260102-030405", "arena_docking_20260102-030405_2", "arena_waypoint_20260102-030405", "arena_docking_20260102-030405_3"]
    assert [_out(c) for c in calls] == [os.path.join(str(tmp_path / "jobs"), n) for n in names]     # the first keeps the old name
    assert sorted(os.listdir(tmp_path / "jobs")) == sorted(names)


def test_an_arena_folder_you_name_is_used_as_it_is(frozen, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "JOBS_DIR", str(tmp_path / "jobs"))
    mine, calls = tmp_path / "mine", []
    mine.mkdir()
    for _ in range(2):
        assert cli.main(["arena", "--task", "docking", "--out", str(mine)], runner=lambda c: calls.append(c) or 0) == 0
    assert [_out(c) for c in calls] == [str(mine)] * 2 and not (tmp_path / "jobs").exists()


def test_arena_runs_from_the_web_page_get_their_own_folders(frozen, server, monkeypatch):  # noqa: F811
    request, token, started, manager, tmp_path = server
    jobs = tmp_path / "arena_jobs"
    monkeypatch.setattr(web, "JOBS_DIR", str(jobs))
    form = {"token": token, "task": "docking"}
    assert request("POST", "/jobs/arena", {**form, "seeds": "nonsense"})[0] == 400
    assert request("POST", "/jobs/arena", {**form, "algorithm": "dqn"})[0] == 400
    assert not jobs.exists()                                # a form that is refused leaves no folder behind
    for _ in range(2):
        assert request("POST", "/jobs/arena", form)[0] == 303
    outs = [_out(c) for c in started]
    assert outs == [str(jobs / "arena_docking_20260102-030405"), str(jobs / "arena_docking_20260102-030405_2")]
    assert all(os.path.isdir(o) for o in outs)
    assert sorted(o for j in manager.all() for o in j.output_dirs) == sorted(outs)   # each job shows its own results


def test_every_name_in_arenas_type_hints_is_defined():
    """arena.py's hint for `current` named CurrentConfig without importing it (ruff's F821)."""
    with open(os.path.join(CAL, "arena.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    known = set(dir(builtins))
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            known |= {(a.asname or a.name).split(".")[0] for a in n.names}
        elif isinstance(n, (ast.ClassDef, ast.FunctionDef)):
            known.add(n.name)
    hints = [h for n in ast.walk(tree) for h in (getattr(n, "annotation", None), getattr(n, "returns", None)) if h is not None]
    names = set()
    for hint in hints:
        for n in ast.walk(hint):
            if isinstance(n, ast.Name):
                names.add(n.id)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):          # a hint in quotes
                names |= {m.id for m in ast.walk(ast.parse(n.value, mode="eval")) if isinstance(m, ast.Name)}
    assert "CurrentConfig" in names and names <= known, names - known
    import current
    assert isinstance(current.CurrentConfig, type)
