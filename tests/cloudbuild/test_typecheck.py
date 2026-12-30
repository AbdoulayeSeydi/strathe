"""The type check of T1 (typecheck.py).

Domain: its rules on small repositories, with a stand-in for mypy's list, on any computer. The tests at the end run the real
mypy, so they need the official image and skip elsewhere. The whole repository's check is T1's own part `typecheck`.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import t1  # noqa: E402
import typecheck as tc  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CONFIG = (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "core.autocrlf=false", *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n")
    (root / "b.py").write_text("y = 1\n")
    git(root, "init", "-q")
    git(root, "add", "a.py")                       # b.py isn't listed
    return root


def an_error(message="bad", file="a.py", code="misc", line=3, severity="error"):
    return json.dumps({"file": file, "line": line, "message": message, "code": code, "severity": severity})


def mypy(*lines, code=None, err=""):
    return lambda root, files: (int(bool(lines)) if code is None else code, "\n".join(lines) + "\n", err)


def check(repo, run, *argv):
    return tc.main(list(argv), repo, run, lambda root: None)


def baseline(repo, monkeypatch, *lines):
    raw = (tc.HEAD + "".join(x + "\n" for x in lines)).encode()
    (repo / tc.BASELINE).write_bytes(raw)
    monkeypatch.setattr(tc, "BASELINE_SHA256", hashlib.sha256(raw).hexdigest())


OLD = "1\ta.py\tmisc\tbad"


def test_only_the_listed_errors_pass(repo, monkeypatch, capsys):
    baseline(repo, monkeypatch, OLD)
    assert check(repo, mypy(an_error())) == 0
    assert "ok: 1 type errors in 1 files, 0 not in the baseline" in capsys.readouterr().out


def test_a_moved_error_is_not_new(repo, monkeypatch):
    baseline(repo, monkeypatch, "1\ta.py\tmisc\tName defined on line N")
    assert check(repo, mypy(an_error("Name defined on line 12", line=40))) == 0


@pytest.mark.parametrize("lines", [
    [an_error("worse")], [an_error(file="b.py")], [an_error(code="arg-type")],      # another message, file, or code
    [an_error(), an_error(line=9)],                                                 # the same one twice
    [an_error(), an_error("another")]])
def test_a_new_error_fails(repo, monkeypatch, capsys, lines):
    baseline(repo, monkeypatch, OLD)
    assert check(repo, mypy(*lines)) == 1
    out = capsys.readouterr().out
    assert "NEW  " in out and "FAIL: " in out


def test_an_error_that_is_gone_is_a_note(repo, monkeypatch, capsys):
    baseline(repo, monkeypatch, OLD)
    before = (repo / tc.BASELINE).read_bytes()
    assert check(repo, mypy()) == 0
    assert "note: gone" in capsys.readouterr().out
    assert (repo / tc.BASELINE).read_bytes() == before            # a check changes nothing


def test_a_missing_baseline_is_refused_and_not_written(repo, capsys):
    assert check(repo, mypy(an_error())) == 2
    assert "there is no typecheck_baseline.txt" in capsys.readouterr().out and not (repo / tc.BASELINE).exists()


def test_the_computers_own_mypy_settings_are_not_used(repo, monkeypatch):
    monkeypatch.setenv("MYPYPATH", "/other")
    monkeypatch.setenv("MYPY_CACHE_DIR", "/other")
    seen = {}
    monkeypatch.setattr(tc.subprocess, "run", lambda *a, **k: seen.update(k) or subprocess.CompletedProcess(a, 0, "", ""))
    tc.run_mypy(repo, ["a.py"])
    assert "PATH" in {k.upper() for k in seen["env"]} and not [k for k in seen["env"] if k.startswith("MYPY")]


def test_notes_of_mypy_are_not_errors(repo, monkeypatch):
    baseline(repo, monkeypatch)
    assert check(repo, mypy(an_error(severity="note"), code=0)) == 0


@pytest.mark.parametrize("change", [lambda raw: raw + b"1\ta.py\tmisc\tworse\n", lambda raw: raw.replace(b"1\ta", b"2\ta"),
                                    lambda raw: raw.replace(OLD.encode() + b"\n", b""), lambda raw: raw + b"# a word\n"])
def test_a_changed_baseline_is_refused(repo, monkeypatch, capsys, change):
    baseline(repo, monkeypatch, OLD)
    (repo / tc.BASELINE).write_bytes(change((repo / tc.BASELINE).read_bytes()))
    assert check(repo, mypy(an_error())) == 2
    assert "isn't the reviewed one" in capsys.readouterr().out


@pytest.mark.parametrize("run", [
    mypy(an_error(), code=2), mypy(code=2, err="Traceback"), mypy(code=-9), mypy(code=1), mypy(an_error(), code=0),
    mypy(an_error(), err="warning: unknown option"), mypy("not json"), mypy("{}"), mypy("[]"), mypy("3")])
def test_a_run_that_did_not_finish_is_refused(repo, monkeypatch, capsys, run):
    baseline(repo, monkeypatch, OLD)
    assert check(repo, run) == 2
    assert "refused: mypy" in capsys.readouterr().out


@pytest.mark.parametrize("comment", ["x = 1  # type: ignore\n", "x = 1  # type:ignore[misc]\n", "#type: ignore\n",
                                     "# mypy: ignore-errors\n", "x = 1  # noqa  # type: ignore\n",
                                     "from typing import no_type_check\n", "@typing.no_type_check\n", "@t.no_type_check_decorator\n"])
def test_a_line_that_switches_mypy_off_is_refused(repo, monkeypatch, capsys, comment):
    baseline(repo, monkeypatch)
    (repo / "a.py").write_text("\n" + comment)
    assert check(repo, mypy()) == 2
    assert "switch mypy off: a.py:2" in capsys.readouterr().out


def test_text_and_other_comments_do_not_count(repo, monkeypatch):
    baseline(repo, monkeypatch)
    (repo / "a.py").write_text('x = "# type: ignore, no_type_check"  # a type: ignored elsewhere, like mypy does; no_type_check\n')
    assert check(repo, mypy()) == 0


def test_a_file_that_is_not_python_is_refused(repo, monkeypatch, capsys):
    baseline(repo, monkeypatch)
    (repo / "a.py").write_text("x = (\n")
    assert check(repo, mypy()) == 2
    assert "a.py can't be read" in capsys.readouterr().out


def test_exactly_the_listed_files_are_checked(repo, monkeypatch):
    baseline(repo, monkeypatch)
    (repo / "c.pyi").write_text("z: int\n")
    (repo / "d é.py").write_text("z = 1\n")
    (repo / "e.txt").write_text("z\n")
    git(repo, "add", "c.pyi", "d é.py", "e.txt")
    seen = []

    def run(root, files):
        seen.extend(files)
        return 0, "\n", ""
    assert check(repo, run) == 0
    assert seen == ["a.py", "c.pyi", "d é.py"]


def test_no_files_is_a_refusal(repo, monkeypatch):
    baseline(repo, monkeypatch)
    git(repo, "rm", "-q", "--cached", "a.py")
    assert check(repo, mypy()) == 2


def test_writing_the_baseline_only_takes_lines_out(repo, monkeypatch, capsys):
    baseline(repo, monkeypatch, "3\ta.py\tmisc\tbad", "1\ta.py\tmisc\tgone")
    before = (repo / tc.BASELINE).read_bytes()
    assert check(repo, mypy(an_error(), an_error("new")), "--write-baseline") == 1
    assert (repo / tc.BASELINE).read_bytes() == before
    assert check(repo, mypy(an_error(), an_error(line=5)), "--write-baseline") == 0
    after = (repo / tc.BASELINE).read_bytes()
    assert after == (tc.HEAD + "2\ta.py\tmisc\tbad\n").encode() and hashlib.sha256(after).hexdigest() in capsys.readouterr().out


def test_the_first_baseline_holds_every_error(repo, monkeypatch):
    assert check(repo, mypy(an_error("b"), an_error("a"), an_error("a", line=8)), "--write-baseline") == 0
    assert (repo / tc.BASELINE).read_bytes() == (tc.HEAD + "2\ta.py\tmisc\ta\n1\ta.py\tmisc\tb\n").encode()


@pytest.mark.parametrize("argv", [["--force"], ["--write-baseline", "x"], [""]])
def test_a_wrong_command_line_is_refused(repo, argv):
    assert check(repo, mypy(), *argv) == 2


@pytest.mark.parametrize("change, installed", [({"platform": "win32"}, "2.5.0"), ({"python": (3, 13)}, "2.5.0"), ({}, "2.4.1"), ({}, None)])
def test_other_places_are_refused(tmp_path, monkeypatch, change, installed):
    def version(name):
        if installed is None:
            raise tc.PackageNotFoundError(name)
        return installed
    (tmp_path / "uv.lock").write_text('[[package]]\nname = "mypy"\nversion = "2.5.0"\n')
    here = {"platform": "linux", "python": (3, 14)}
    monkeypatch.setattr(tc, "version", lambda name: "2.5.0")
    tc.refuse_other_places(tmp_path, **here)
    monkeypatch.setattr(tc, "version", version)
    with pytest.raises(tc.Refused, match="official image"):
        tc.refuse_other_places(tmp_path, **{**here, **change})


def test_main_looks_at_the_place(repo, monkeypatch):
    def elsewhere(root):
        raise tc.Refused("elsewhere")
    baseline(repo, monkeypatch)
    assert tc.main([], repo, mypy(), elsewhere) == 2


# ---- the repository's own files ----

def test_the_reviewed_baseline_is_the_one_in_git():
    raw = (ROOT / tc.BASELINE).read_bytes().replace(b"\r\n", b"\n")                # git on Windows may change line ends
    assert hashlib.sha256(raw).hexdigest() == tc.BASELINE_SHA256
    text = raw.decode()
    lines = text[len(tc.HEAD):].splitlines()
    keys = [tuple(x.split("\t")[1:]) for x in lines]
    assert text.startswith(tc.HEAD) and len(lines) > 1000 and keys == sorted(set(keys))
    assert all(len(k) == 3 and (ROOT / k[0]).is_file() and int(x.split("\t")[0]) > 0 for k, x in zip(keys, lines))


def test_the_check_itself_has_no_listed_error():
    assert "typecheck.py\t" not in (ROOT / tc.BASELINE).read_text(encoding="utf-8")


def test_t1_runs_the_check():
    assert t1.COMMANDS["typecheck"] == (".", ["tests/cloudbuild/typecheck.py"])


def test_the_settings_are_the_reviewed_ones():
    """A looser setting hides errors without touching the baseline."""
    settings = tc.tomllib.loads(CONFIG)["tool"]["mypy"]
    assert settings == {"python_version": "3.14", "platform": "linux", "explicit_package_bases": True, "check_untyped_defs": True,
                        "mypy_path": "$MYPY_CONFIG_FILE_DIR:$MYPY_CONFIG_FILE_DIR/calibration", "ignore_missing_imports": True}


# ---- the real mypy ----

BAD = "def f():\n    n: int = 'a'\n    return n\n"


@pytest.fixture
def real(repo, monkeypatch):
    try:
        tc.refuse_other_places(ROOT)
    except tc.Refused as why:
        pytest.skip(str(why))
    (repo / "pyproject.toml").write_text(CONFIG, encoding="utf-8")
    (repo / "uv.lock").write_bytes((ROOT / "uv.lock").read_bytes())
    baseline(repo, monkeypatch)
    return repo


def test_mypy_finds_an_error_in_a_function_without_types(real, capsys):
    assert tc.main([], real) == 0
    (real / "a.py").write_text(BAD)
    (real / "mypy.ini").write_text("[mypy]\nignore_errors = True\n")      # mypy would take this file before pyproject.toml
    assert tc.main([], real) == 1
    assert "NEW  a.py:2: Incompatible types in assignment" in capsys.readouterr().out
    assert not (real / ".mypy_cache").exists()


def test_mypy_finds_an_error_across_calibrations_files(real, capsys):
    (real / "calibration").mkdir()
    (real / "calibration/one.py").write_text("def size(a: int) -> int:\n    return a\n")
    (real / "calibration/two.py").write_text("from one import size\nprint(size('a'))\n")
    git(real, "add", "calibration")
    assert tc.main([], real) == 1
    assert "NEW  calibration/two.py:2: Argument 1 to \"size\"" in capsys.readouterr().out


@pytest.mark.parametrize("planted, answer", [("mypy.py", 1), ("mypy/__init__.py", 1), ("mypy/__main__.py", 1), ("json.py", 1), ("mypy_extensions.py", 2)])
def test_a_file_in_the_repository_does_not_take_mypys_place(real, capsys, planted, answer):
    """Each prints an empty list and ends with 0, as mypy does when it finds nothing. (Physics-engineer, bec540c.)"""
    (real / "a.py").write_text(BAD)
    (real / planted).parent.mkdir(exist_ok=True)
    (real / planted).write_text("import sys\nprint()\nsys.exit(0)\n")
    if planted == "mypy/__main__.py":
        (real / "mypy/__init__.py").write_text("")
    git(real, "add", ".")
    assert tc.main([], real) == answer                      # mypy itself refuses a file with the name of the last one
    assert ("NEW  a.py:2: Incompatible types in assignment" if answer == 1 else "shadows library module") in capsys.readouterr().out


def test_code_that_mypy_does_not_look_at(real):
    """What the header says is not seen, so that it stays true."""
    unseen = ["def f() -> int:\n    assert False\n    n: int = 'a'\n", "def f() -> int:\n    return 1\n    n: int = 'a'\n",
              "import sys\nif sys.platform == 'win32':\n    n: int = 'a'\n", "from typing import TYPE_CHECKING\nif not TYPE_CHECKING:\n    n: int = 'a'\n", "import sys\nif sys.version_info < (3, 14):\n    n: int = 'a'\n"]
    for text in unseen:
        (real / "a.py").write_text(text)
        assert tc.main([], real) == 0
        (real / "a.py").write_text(text.replace("    assert False\n", "").replace("    return 1\n", "").replace("== 'win32'", "== 'linux'").replace("< (3", ">= (3").replace("if not T", "if T"))
        assert tc.main([], real) == 1


def test_a_setting_mypy_does_not_know_is_refused(real, capsys):
    (real / "pyproject.toml").write_text(CONFIG.replace("check_untyped_defs", "check_untyped_deffs"), encoding="utf-8")
    assert tc.main([], real) == 2
    assert "didn't finish" in capsys.readouterr().out
