"""T0-06: the official image's files follow plan §2c (A-047, A-056).

Domain: the root Dockerfile, .dockerignore, pyproject.toml, uv.lock and toolchain.lock, read as text. No Docker, uv or
network is needed, so these also run inside the image. That the image builds, and builds to the same digest twice, is
shown by building it (T0-06's log, P-0.8). The Dockerfiles under calibration/ are optional tools, not the official image.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tomllib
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
    pinned = {k: f"{t['image']}@{t['digest']}" for k, t in TOOLS.items()}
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


def test_system_packages_have_fixed_versions_from_the_base_images_own_day():
    run, = system_packages()                            # one instruction, so what it removes never gets into a layer
    assert re.findall(r"https?://[^/\s]+[^\s$]*", run) == ["https://snapshot.debian.org/archive/"]
    assert re.search(r"\bat=(\w+);", run).group(1) == "20261218T000000Z"
    parts = re.search(r"for part in (.*?); do", run).group(1)
    assert re.findall(r'"([^"]+)"', parts) == ["debian/$at trixie", "debian/$at trixie-updates", "debian-security/$at trixie-security"]
    assert "sourcelist=/tmp/snapshot.list" in run and "sourceparts=/dev/null" in run and "Error-Mode=any" in run
    assert "signed-by=/usr/share/keyrings/debian-archive-keyring.pgp" in run
    assert not re.search(r"(?i)unauthenticated|insecure|trusted=|allow-|--force|\b(curl|wget|pip)\b", run)
    assert re.findall(r"(?:\bapt|\"\$@\"; \};) +(update|install|\w*upgrade)\b", run) == ["update", "install"]
    names = re.search(r"\bapt install -y --no-install-recommends --no-remove ([^;]+);", run).group(1).split()
    assert [n for n in names if not re.fullmatch(r"[a-z0-9][a-z0-9.+-]+=[0-9][\w.+:~-]*", n)] == []
    assert len(names) == len({n.split("=")[0] for n in names}) == 31 and "git=1:2.47.3-0+deb13u1" in names
    # Left in place, each of these would hold the time of the build and change the digest.
    removed = run.split("rm -rf ")[1].split()
    assert set(removed) == {"/tmp/snapshot.list", "/var/lib/apt/lists/*", "/var/cache/apt/*", "/var/log/apt", "/var/log/*.log",
                            "/var/cache/ldconfig/aux-cache", "/var/cache/debconf/*-old"}


def test_nothing_unpinned_is_fetched_during_the_build():
    text = "\n".join(i for i in instructions() if i not in system_packages())
    assert re.findall(r"(?i)\b(apt|apt-get|apk|dpkg|curl|wget|git|pip|pip3|uvx|npm)\s", text) == []
    assert not re.search(r"(?im)^ADD\b", text)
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
    assert "COPY --chown=0:0 --chmod=0755 . /opt/strathe" in final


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
