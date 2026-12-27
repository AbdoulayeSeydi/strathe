"""T0-06: the official image's files follow plan §2c (A-047, A-056).

Domain: the root Dockerfile, .dockerignore, pyproject.toml, uv.lock and toolchain.lock, read as text. No Docker, uv or
network is needed, so these also run inside the image. That the image builds, and builds to the same digest twice, is
shown by building it (T0-06's log, P-0.8). The Dockerfiles under calibration/ are optional tools, not the official image.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PINNED = re.compile(r"[a-z0-9.-]+\.[a-z]+/[a-z0-9./_-]+:[\w.-]+@sha256:[0-9a-f]{64}")
PYPI, TORCH = "https://pypi.org/simple", "https://download.pytorch.org/whl/cpu"
HOSTS = {PYPI: "https://files.pythonhosted.org/", TORCH: "https://download-r2.pytorch.org/"}


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def instructions():
    """The Dockerfile's instructions, comments dropped and continued lines joined."""
    text = re.sub(r"(?m)^\s*#.*\n", "", read("Dockerfile"))
    return [line.strip() for line in re.sub(r"\\\n", " ", text).splitlines() if line.strip()]


def images():
    """Every image the Dockerfile takes from outside: its frontend, FROM, and --from= / from= that isn't a stage."""
    stages = {m for i in instructions() for m in re.findall(r"(?i)^FROM .* AS (\S+)$", i)}
    found = re.findall(r"(?im)^#\s*syntax\s*=\s*(\S+)", read("Dockerfile"))
    for i in instructions():
        found += re.findall(r"(?i)^FROM (?:--\S+ )*(\S+)", i) + re.findall(r"\bfrom=([^\s,]+)", i)
    return [f for f in found if f not in stages]


def pins(lines):
    return sorted(line.strip() for line in lines if line.strip() and not line.strip().startswith("#"))


def name_of(pin):
    return re.sub(r"[-_.]+", "-", re.split(r"[=;\s]", pin)[0]).lower()


PROJECT = tomllib.loads(read("pyproject.toml"))
LOCK = tomllib.loads(read("uv.lock"))
TOOLS = tomllib.loads(read("toolchain.lock"))
PACKAGES = {p["name"]: p for p in LOCK["package"] if p["name"] != "strathe"}


def test_every_image_is_pinned_by_digest():
    assert len(images()) == 3
    assert [i for i in images() if not PINNED.fullmatch(i)] == []


def test_the_toolchain_lock_lists_the_same_images():
    pinned = {k: f"{t['image']}@{t['digest']}" for k, t in TOOLS.items() if k not in ("debian", "rclone")}
    assert [k for k, v in pinned.items() if not PINNED.fullmatch(v)] == []
    assert pinned.pop("buildkit").startswith("docker.io/moby/buildkit:v")       # it runs the build, so no line names it
    assert pinned.pop("cloud_build_step").startswith("docker.io/library/docker:")   # tests/cloudbuild compares it with cloudbuild.yaml
    assert sorted(pinned.values()) == sorted(images())


def test_uv_and_python_versions_agree_everywhere():
    assert PROJECT["tool"]["uv"]["required-version"] == "==" + TOOLS["uv"]["image"].split(":")[1]
    minor = re.search(r":(\d+\.\d+)\.\d+-", TOOLS["base"]["image"]).group(1)
    assert PROJECT["project"]["requires-python"] == LOCK["requires-python"] == f"=={minor}.*"


def test_the_image_has_the_versions_in_requirements_txt():
    assert pins(PROJECT["project"]["dependencies"]) == pins(read("requirements.txt").splitlines())


def test_the_lock_was_made_from_this_pyproject():
    """What `uv lock --check` looks at, without uv: the lock's own record of the project's pins, and what they became."""
    root = next(p for p in LOCK["package"] if p["name"] == "strathe")
    wanted = PROJECT["project"]["dependencies"] + PROJECT["dependency-groups"]["test"]
    recorded = root["metadata"]["requires-dist"] + root["metadata"]["requires-dev"]["test"]
    assert {name_of(w): re.search(r"==([^\s;]+)", w).group(0) for w in wanted} == {r["name"]: r["specifier"] for r in recorded}
    for w in wanted:
        if "win32" not in w:
            assert PACKAGES[name_of(w)]["version"].split("+")[0] == re.search(r"==([^\s;]+)", w).group(1)


def test_every_locked_file_has_a_hash_and_a_known_source():
    for p in PACKAGES.values():
        source = p["source"]["registry"]
        assert source == (TORCH if p["name"] == "torch" else PYPI), p["name"]
        for f in p["wheels"] + ([p["sdist"]] if "sdist" in p else []):
            assert f["url"].startswith(HOSTS[source]) and re.fullmatch(r"sha256:[0-9a-f]{64}", f["hash"]), f["url"]


def test_every_package_has_a_wheel_for_the_image():
    """The build never compiles a package (--no-build)."""
    def fits(url):
        tag, abi, platform = url.rsplit("/", 1)[1].removesuffix(".whl").split("-")[-3:]
        python = tag == abi == "cp314" or "py3" in tag.split(".") or (
            abi == "abi3" and any(int(t[3:]) <= 14 for t in tag.split(".") if t.startswith("cp3")))
        return python and (platform == "any" or "manylinux" in platform and "x86_64" in platform)
    assert len(PACKAGES) > 100
    assert [p["name"] for p in PACKAGES.values() if not any(fits(w["url"]) for w in p["wheels"])] == []


def test_torch_is_the_cpu_build():
    assert PACKAGES["torch"]["version"].endswith("+cpu")
    assert [n for n in PACKAGES if n.startswith(("nvidia", "cuda", "triton"))] == []


def system_packages():
    return [i for i in instructions() if re.search(r"\bapt(-get)?\b", i)]


def test_system_packages_are_only_those_in_the_toolchain_lock():
    run, = system_packages()                            # one instruction, so what it removes never gets into a layer
    assert re.findall(r"https?://[^/\s]+[^\s$]*", run) == ["https://snapshot.debian.org/archive/"]
    parts = re.search(r"for part in (.*?); do", run).group(1)
    assert re.findall(r'"([^"]+)"', parts) == ["debian/$at trixie", "debian/$at trixie-updates", "debian-security/$at trixie-security"]
    assert "sourcelist=/tmp/snapshot.list" in run and "sourceparts=/dev/null" in run and "Error-Mode=any" in run
    assert re.findall(r"\bdeb \[([^]]*)\]", run) == ["check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.pgp"]
    assert not re.search(r"(?i)unauthenticated|insecure|trusted\W*=|allow-|--force|\b(curl|wget|pip)\b", run)
    fetch, check, install = (run.index(x) for x in (" --download-only $pins;", "cmp /tmp/wanted /tmp/got || no ", " --no-download $pins;"))
    assert fetch < check < install
    assert re.findall(r"; +apt +(.*?)(?=;)", run) == [
        "update", "install -y --no-install-recommends --no-remove --download-only $pins",
        "install -y --no-install-recommends --no-remove --no-download $pins"]
    # Left in place, each of these would hold the time of the build and change the digest.
    assert set(run.split("rm -rf ")[1].split()) == {
        "/tmp/snapshot.list", "/tmp/wanted", "/tmp/got", "/var/lib/apt/lists/*", "/var/cache/apt/*", "/var/log/apt", "/var/log/*.log",
        "/var/cache/ldconfig/aux-cache", "/var/cache/debconf/*-old"}


def test_the_lock_pins_every_system_package():
    lock = TOOLS["debian"]
    assert set(lock) == {"snapshot", "packages"} and re.fullmatch(r"20\d{6}T\d{6}Z", lock["snapshot"])
    rows = [p.split(" ") for p in lock["packages"]]
    assert [r for r in rows if len(r) != 4 or not re.fullmatch(r"[a-z0-9][a-z0-9.+-]+ [0-9][\w.+:~-]* [1-9]\d* [0-9a-f]{64}", " ".join(r))] == []
    assert len({r[0] for r in rows}) == len(rows) == 31 and "git" in {r[0] for r in rows}


FAKE_APT = r"""#!/bin/sh
case "$*" in
*update*) echo update >> "$LOG" ;;
*"--download-only git=1:2.0~x+deb13u1 perl=1:2.0~x+deb13u1") echo download >> "$LOG"; cp "$FILES"/*.deb "$DIR/archives/" ;;
*"--no-download git=1:2.0~x+deb13u1 perl=1:2.0~x+deb13u1") echo install >> "$LOG" ;;
esac
"""
FAKE_DEB = r"""#!/bin/sh
sed -n "s/^$3: //p" "$2"
"""


def install(tmp_path, change=None, lock=None):
    """Run the Dockerfile's own instruction with stand-ins for apt-get and dpkg-deb, on two small packages."""
    if sys.platform == "darwin" or not shutil.which("sh"):
        pytest.skip("needs a shell with GNU tools, as in the image")
    (tmp_path / "files").mkdir()
    (tmp_path / "archives").mkdir()
    rows = []
    for name in ("git", "perl"):
        data = f"Package: {name}\nVersion: 1:2.0~x+deb13u1\nNote: a\n".encode()
        (tmp_path / f"files/{name}_2.0_all.deb").write_bytes(data)
        rows.append(f'  "{name} 1:2.0~x+deb13u1 {len(data)} {hashlib.sha256(data).hexdigest()}",\n')
    (tmp_path / "toolchain.lock").write_text(lock or '[debian]\nsnapshot = "20261218T000000Z"\npackages = [\n' + "".join(rows) + "]\n", newline="\n")
    if change:
        change(tmp_path / "files")
    for tool, text in (("apt-get", FAKE_APT), ("dpkg-deb", FAKE_DEB)):
        (tmp_path / tool).write_text(text, newline="\n")
        (tmp_path / tool).chmod(0o755)
    here = tmp_path.as_posix()
    script = system_packages()[0].split(" ", 2)[2]
    script = script[:script.index("rm -rf ")].rstrip("; ")
    script = re.sub("/var/cache/apt/archives|/tmp(?=/)", lambda m: f"{here}/archives" if "archives" in m.group(0) else here, script)
    log = tmp_path / "calls"
    env = {**os.environ, "DIR": here, "FILES": f"{here}/files", "LOG": log.as_posix(), "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"]}
    run = subprocess.run([shutil.which("sh"), "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True)
    return run.returncode, run.stderr, log.read_text().split() if log.exists() else []


def test_the_packages_in_the_lock_are_installed(tmp_path):
    code, error, calls = install(tmp_path)
    assert (code, error, calls) == (0, "", ["update", "download", "install"])


@pytest.mark.parametrize("change", [
    lambda d: (d / "git_2.0_all.deb").write_bytes(b"Package: git\nVersion: 1:2.0~x+deb13u1\nchanged"),
    lambda d: (d / "git_2.0_all.deb").write_bytes(b"Package: git\nVersion: 1:2.0~x+deb13u1\nNote: b\n"),   # same name, version and size
    lambda d: (d / "git_2.0_all.deb").write_bytes(b"Package: git\nVersion: 1:2.0~y+deb13u1\nNote: a\n"),   # another version
    lambda d: (d / "less_1_all.deb").write_bytes(b"Package: less\nVersion: 1\n"),                     # one more
    lambda d: (d / "perl_2.0_all.deb").unlink()])                                                     # one missing
def test_any_other_package_stops_the_build_before_it_is_installed(tmp_path, change):
    code, error, calls = install(tmp_path, change)
    assert code == 1 and "aren't those in toolchain.lock" in error and calls == ["update", "download"]


@pytest.mark.parametrize("lock", ["[debian]\npackages = [\n  \"git 1 1 a\",\n]\n", '[debian]\nsnapshot = "latest"\npackages = [\n  "git 1 1 a",\n]\n',
                                  '[debian]\nsnapshot = "20261218T000000Z"\npackages = []\n'])
def test_a_lock_without_a_snapshot_or_packages_is_refused(tmp_path, lock):
    code, error, calls = install(tmp_path, lock=lock)
    assert code == 1 and "in toolchain.lock" in error and calls == []


def test_the_lock_pins_rclone():
    tool = TOOLS["rclone"]
    assert set(tool) == {"version", "url", "size", "sha256"} and re.fullmatch(r"\d+\.\d+\.\d+", tool["version"])
    name = f"v{tool['version']}/rclone-v{tool['version']}-linux-amd64.zip"
    assert tool["url"] == "https://github.com/rclone/rclone/releases/download/" + name
    assert type(tool["size"]) is int and tool["size"] > 0 and re.fullmatch("[0-9a-f]{64}", tool["sha256"])
    # GitHub's check uses the same file.
    assert f"{tool['sha256']}  rclone.zip" in read(".github/workflows/tests.yml") and tool["url"] in read(".github/workflows/tests.yml")


def unpack_rclone(tmp_path, change=lambda data: data, says="rclone v1.2.3", inside="rclone-v1.2.3-linux-amd64/rclone", **lock):
    """Run the Dockerfile's own instruction on a small archive that stands in for the release file."""
    if sys.platform == "darwin" or not shutil.which("sh"):
        pytest.skip("needs a shell with GNU tools, as in the image")
    here = tmp_path.as_posix()
    (tmp_path / "bin").mkdir()
    with zipfile.ZipFile(tmp_path / "rclone.zip", "w") as z:
        z.writestr(inside, f"#!/bin/sh\necho '{says}'\necho '- os/version: x'\n")
        z.writestr("rclone-v1.2.3-linux-amd64/README.txt", "not the program")
    data = (tmp_path / "rclone.zip").read_bytes()
    tool = {"version": "1.2.3", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), **lock}
    (tmp_path / "toolchain.lock").write_text("[rclone]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in tool.items()), encoding="utf-8")
    (tmp_path / "rclone.zip").write_bytes(change(data))
    script, = [i for i in instructions() if "/tmp/rclone.zip" in i and i.startswith("RUN ")]
    script = script.split(" ", 2)[2].replace("/tmp/", here + "/").replace("/usr/local/bin/", here + "/bin/")
    env = {**os.environ, "PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"]}
    run = subprocess.run([shutil.which("sh"), "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True)
    return run.returncode, run.stderr, [p.name for p in (tmp_path / "bin").iterdir()]


def test_only_the_rclone_program_is_kept(tmp_path):
    assert unpack_rclone(tmp_path) == (0, "", ["rclone"])
    assert any("chmod 0755 /usr/local/bin/rclone;" in i for i in instructions())     # Windows runs it without, the image wouldn't
    kept = [i for i in instructions() if "--from=rclone" in i]
    assert kept == ["COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone"]


@pytest.mark.parametrize("change", [
    {"change": lambda d: d[:-1] + bytes([d[-1] ^ 1])}, {"change": lambda d: d + b"x"}, {"change": lambda d: b""},
    {"size": 1}, {"sha256": "0" * 64}])
def test_another_rclone_file_stops_the_build_before_it_is_opened(tmp_path, change):
    code, error, kept = unpack_rclone(tmp_path, **change)
    assert code == 1 and error == "refused: rclone isn't the file in toolchain.lock\n" and kept == []


@pytest.mark.parametrize("change", [{"says": "rclone v1.2.4"}, {"says": "rclone v1.2.3-beta"}, {"inside": "elsewhere/rclone"}])
def test_a_file_that_does_not_hold_that_rclone_is_refused(tmp_path, change):
    assert unpack_rclone(tmp_path, **change)[0] != 0


def test_nothing_unpinned_is_fetched_during_the_build():
    text = "\n".join(i for i in instructions() if i not in system_packages())
    assert re.findall(r"(?i)\b(apt|apt-get|apk|dpkg|curl|wget|git|pip|pip3|uvx|npm)\s", text) == []
    tool = TOOLS["rclone"]
    assert [a.split() for a in re.findall(r"(?im)^ADD\b.*", text)] == [["ADD", f"--checksum=sha256:{tool['sha256']}", tool["url"], "/tmp/rclone.zip"]]
    syncs = re.findall(r"uv sync[^&|;\n]*", text)
    assert len(syncs) == 1 and len(re.findall(r"\buv (?!sync)[a-z]+", text)) == 0
    assert {"--frozen", "--no-build", "--no-cache"} <= set(syncs[0].split())


def test_bytecode_is_checked_by_content():
    run = next(i for i in instructions() if "compileall" in i)
    assert re.search(r"compileall [^&]*-f [^&]*--invalidation-mode checked-hash", run)
    assert run.index("PYTHONDONTWRITEBYTECODE=1") < run.index("uv sync")


def test_labels_hold_only_the_commit_its_time_and_the_lock():
    labels = [i for i in instructions() if i.startswith("LABEL")]
    assert len(labels) == 1 and dict(x.split("=") for x in labels[0].split()[1:]) == {
        "org.opencontainers.image.revision": "$GIT_SHA", "org.opencontainers.image.created": "$COMMIT_TIME",
        "strathe.uv-lock-sha256": "$UV_LOCK_SHA256"}


def test_it_runs_as_a_numeric_user_who_cannot_change_the_code():
    final = instructions()[max(n for n, i in enumerate(instructions()) if i.startswith("FROM")):]
    users = [i for i in final if i.startswith("USER")]
    assert users == ["USER 10001:10001"]
    assert [i for i in final[final.index(users[0]):] if i.startswith(("RUN", "COPY"))] == []
    assert "COPY --from=source /opt/strathe /opt/strathe" in final and code_stage()[2] == "COPY --chown=0:0 --chmod=0755 . /opt/strathe"


# ---- the digest doesn't depend on the age of the checkout ----

def code_stage():
    """The stage `source`: FROM, ARG, COPY and one RUN."""
    lines = instructions()
    start = lines.index("FROM base AS source")
    return lines[start:next(n for n in range(start + 1, len(lines)) if lines[n].startswith("FROM"))]


def test_the_code_enters_only_through_the_stage_that_sets_its_dates():
    stage = code_stage()
    assert len(stage) == 4 and stage[1] == "ARG SOURCE_DATE_EPOCH" and stage[3].startswith("RUN find /opt/strathe ")
    local = [i for i in instructions() if i.startswith(("COPY", "ADD")) and "--from=" not in i and "https://" not in i]
    assert local == ["COPY pyproject.toml uv.lock ./", stage[2]]        # the first is in the stage `build`, which gives only /opt/venv


def dates(tmp_path, name, when, epoch="1798305479"):
    """Run the Dockerfile's own instruction on a small tree whose entries have the dates that `when` gives. Returns every entry's date."""
    if sys.platform == "darwin" or not shutil.which("sh"):
        pytest.skip("needs a shell with GNU tools, as in the image")
    root = tmp_path / name / "code"
    (root / "a folder" / ".hidden").mkdir(parents=True)
    (root / "empty").mkdir()
    for f in ("top.txt", "-n", "a folder/x y.txt", "a folder/.hidden/z"):
        (root / f).write_text("x")
    try:
        (root / "link").symlink_to("not there")
    except OSError:
        pass                                            # Windows needs a permission for links; Linux tests them
    entries = sorted([root, *root.rglob("*")])
    for n, p in enumerate(reversed(entries)):           # a folder last, because writing into it changes its date
        os.utime(p, (when(n), when(n)), **({"follow_symlinks": False} if p.is_symlink() else {}))
    script = code_stage()[3][4:].replace("/opt/strathe", root.as_posix())
    run = subprocess.run([shutil.which("sh"), "-c", script], env={**os.environ, "SOURCE_DATE_EPOCH": epoch}, capture_output=True, text=True)
    return run.returncode, {p.relative_to(root).as_posix(): p.lstat().st_mtime for p in entries}


def test_every_date_becomes_the_commits(tmp_path):
    """1798305479 is the commit's time. Older, newer and mixed dates, of files, folders and links, all give the same tree."""
    old, new = 1577836800, 2051222400                   # 1 January 2020 and 1 January 2035
    trees = [dates(tmp_path, name, when) for name, when in
             (("old", lambda n: old), ("new", lambda n: new), ("mixed", lambda n: old if n % 2 else new), ("each", lambda n: old + 86400 * n))]
    assert all(t == trees[0] for t in trees) and trees[0][0] == 0
    assert set(trees[0][1].values()) == {1798305479} and len(trees[0][1]) >= 8


def test_a_missing_commit_time_stops_the_build(tmp_path):
    assert dates(tmp_path, "none", lambda n: 1577836800, epoch="")[0] != 0


def test_git_and_everything_git_ignores_stay_out():
    ignored = set(pins(read(".dockerignore").splitlines()))
    assert ".git" in ignored
    assert [i for i in ignored if i.startswith("!")] == []
    for line in pins(read(".gitignore").splitlines()):
        path = line.strip("/")
        anywhere = "/" not in line.rstrip("/")          # Git matches a name without a slash at any depth
        assert (f"**/{path}" if anywhere else path) in ignored, line


# ---- the build refuses wrong labels: the Dockerfile's own check, run in a shell ----

GOOD = {"TARGETPLATFORM": "linux/amd64", "GIT_SHA": "0123456789abcdef" * 2 + "01234567", "SOURCE_DATE_EPOCH": "1798305479",
        "COMMIT_TIME": "2026-12-26T17:17:59Z", "UV_LOCK_SHA256": hashlib.sha256(b"lock\n").hexdigest()}


def refusal(tmp_path, **change):
    if sys.platform == "darwin" or not shutil.which("sh"):
        pytest.skip("needs a shell with GNU date, as in the image")
    script = next(i for i in instructions() if i.startswith("RUN set -eu"))[4:]
    (tmp_path / "uv.lock").write_bytes(b"lock\n")
    env = {k: v for k, v in {**os.environ, **GOOD, **change}.items() if v is not None}
    for k in ("SOURCE_DATE_EPOCH", "GIT_SHA"):
        env.setdefault(k, "")                           # what Docker gives a declared ARG that nobody passed
    run = subprocess.run([shutil.which("sh"), "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert (run.returncode == 0) == (run.stderr == ""), run.stderr
    return run.stderr


def test_right_labels_are_accepted(tmp_path):
    assert refusal(tmp_path) == ""


@pytest.mark.parametrize("name, value, why", [
    ("TARGETPLATFORM", "linux/arm64", "platform"),
    ("GIT_SHA", "", "full commit SHA"), ("GIT_SHA", "0123456", "full commit SHA"), ("GIT_SHA", "g" * 40, "full commit SHA"),
    ("GIT_SHA", "A" * 40, "full commit SHA"), ("GIT_SHA", "a" * 41, "full commit SHA"), ("GIT_SHA", "main", "full commit SHA"),
    ("SOURCE_DATE_EPOCH", "", "in seconds"), ("SOURCE_DATE_EPOCH", "0", "in seconds"), ("SOURCE_DATE_EPOCH", "-1", "in seconds"),
    ("SOURCE_DATE_EPOCH", "now", "in seconds"), ("SOURCE_DATE_EPOCH", "1798305479.5", "in seconds"),
    ("COMMIT_TIME", "", "COMMIT_TIME"), ("COMMIT_TIME", "2026-12-26T17:18:00Z", "COMMIT_TIME"),
    ("COMMIT_TIME", "2026-12-26T12:17:59-05:00", "COMMIT_TIME"),
    ("UV_LOCK_SHA256", "", "UV_LOCK_SHA256"), ("UV_LOCK_SHA256", "0" * 64, "UV_LOCK_SHA256")])
def test_wrong_labels_are_refused(tmp_path, name, value, why):
    assert why in refusal(tmp_path, **{name: value})
