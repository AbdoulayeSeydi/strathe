"""T0-11Y: services/cloud/registry.py on a stand-in for Artifact Registry, made from the OCI pages. No network.
BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import contextlib
import hashlib
import json
import random
import sys
import types
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SOURCE = (ROOT / "services" / "cloud" / "registry.py").read_text(encoding="utf-8")

from scripts import cloud_batch_runner as runner  # noqa: E402
from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Missing, Transient  # noqa: E402

REPO = "us-central1-docker.pkg.dev/strathe-ci/strathe/strathe"
BASE = "https://us-central1-docker.pkg.dev/v2/strathe-ci/strathe/strathe"
ELSEWHERE = "https://storage.googleapis.com/some/blob?signature=x"
OCI, OCI_CONFIG = "application/vnd.oci.image.manifest.v1+json", "application/vnd.oci.image.config.v1+json"
SHA = "a" * 40


def module(source):
    m = types.ModuleType("registry_under_test")
    exec(compile(source, "registry_under_test.py", "exec"), m.__dict__)
    return m


reg: Any = module(SOURCE)


@contextlib.contextmanager
def gives_up(m):
    """While it is open, the module's json.loads gives up on deep nesting. At which depth the real one does depends on the machine's C stack:
    100,000 brackets raise RecursionError on one and a ValueError on another (GitHub's Linux, Python 3.14). This makes it certain."""
    def loads(*_, **__):
        raise RecursionError("maximum recursion depth exceeded")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(m, "json", types.SimpleNamespace(dumps=json.dumps, loads=loads))
        yield


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def heads(**given):
    out = Message()
    for k, v in given.items():
        out[k.lower()] = v
    return out


class Store:
    """`moves`: the status with which a blob is answered from another address, or None. `change(url, answer)` may damage an answer."""

    def __init__(self):
        self.asked = ""                                                     # the blob that has moved
        self.manifests, self.blobs, self.moves, self.seen = {}, {}, None, []
        self.where, self.change = ELSEWHERE, lambda url, answer: answer

    def add(self, labels, config=None, **manifest):
        inner = {} if labels is None else {"Labels": labels}
        raw = json.dumps(config if config is not None else {"os": "linux", "config": {"Env": [], **inner}}).encode()
        self.blobs[digest(raw)] = raw
        m = json.dumps({"schemaVersion": 2, "mediaType": OCI, "config": {"mediaType": OCI_CONFIG, "digest": digest(raw), "size": len(raw)}, "layers": [], **manifest}).encode()
        self.manifests[digest(m)] = m
        return f"{REPO}@{digest(m)}"

    def fetch(self, method, url, query={}, headers={}, data=None, token=True):
        self.seen.append((url, token))
        assert method == "GET" and data is None and not query
        return self.change(url, self.answer(url, headers))

    def answer(self, url, given):
        if url == self.where:
            return 200, heads(), self.blobs[self.asked]
        kind, name = url[len(BASE) + 1:].split("/")
        assert url.startswith(BASE + "/") and kind in ("manifests", "blobs")
        found = getattr(self, kind)
        if name not in found:
            raise Missing
        if kind == "manifests":
            assert OCI in given["Accept"]                                   # otherwise a registry may give another form
        elif self.moves:
            self.asked = name
            return self.moves, heads(Location=self.where), b"moved"
        return 200, heads(), found[name]


def world(m):
    s = Store()
    return s, m.Registry(s.fetch, REPO)


def refused(act, *args, kind=Refused):
    with pytest.raises(kind) as e:
        act(*args)
    assert type(e.value) is kind


def right_labels(m):
    r = random.Random(3)
    for moves in (None, 301, 302, 303, 307, 308):
        s, client = world(m)
        s.moves = moves
        images = {s.add(x): x for x in ({f"k{r.randrange(9)}": f"v{r.random()}" for _ in range(n)} for n in (1, 1, 2, 5))}
        for image, labels in images.items():
            assert client.labels(image) == labels
        good = s.add({runner.REVISION: SHA})
        assert runner.image_errors(client.labels(good), SHA) == []
        assert client.labels(s.add(None)) == {} == client.labels(s.add(None, config={"os": "linux", "config": {"Labels": None}}))
        assert runner.image_errors(client.labels(s.add(None)), SHA)


def token_stays(m):
    """Only the registry itself gets our token, and one other address is the most that is asked."""
    s, client = world(m)
    s.moves = 302
    client.labels(s.add({"a": "b"}))
    assert [(u.split("?")[0].rsplit("/", 1)[0], t) for u, t in s.seen] == [(BASE + "/manifests", True), (BASE + "/blobs", True), (ELSEWHERE.split("?")[0].rsplit("/", 1)[0], False)]
    s, client = world(m)
    s.moves = 302
    s.change = lambda url, a: (302, heads(Location=ELSEWHERE), b"") if url == ELSEWHERE else a
    refused(client.labels, s.add({"a": "b"}))
    assert len(s.seen) == 3
    for where in ("http://storage.googleapis.com/x", "/v2/other", "", None):
        s, client = world(m)
        s.moves = 302
        s.change = lambda url, a: (302, heads(**({"Location": where} if where is not None else {})), b"") if "/blobs/" in url else a
        refused(client.labels, s.add({"a": "b"}))
        assert len(s.seen) == 2


def exactly_the_digest(m):
    for part in ("/manifests/", "/blobs/", ELSEWHERE):
        for damage in (lambda d: d + b" ", lambda d: d[:-1], lambda d: b"", lambda d: d.replace(b"{", b"{ ", 1)):
            s, client = world(m)
            s.moves = 302 if part == ELSEWHERE else None
            image = s.add({"a": "b"})
            client.labels(image)
            s.change = lambda url, a: (a[0], a[1], damage(a[2])) if part in url else a
            refused(client.labels, image)
    s, client = world(m)
    s.change = lambda url, a: (206, *a[1:])                                 # any other success isn't the whole of it
    refused(client.labels, s.add({"a": "b"}))
    s, client = world(m)
    s.change = lambda url, a: (302, heads(Location=ELSEWHERE), b"") if "/manifests/" in url else a
    refused(client.labels, s.add({"a": "b"}))


def only_ours(m):
    s, client = world(m)
    d = s.add({"a": "b"}).split("@")[1]
    for image in (REPO, REPO + ":latest", f"{REPO}:tag@{d}", f"docker.io/x/y@{d}", f"{REPO}2@{d}", f"{REPO}@{d}x", f"{REPO}@{d}\n", f"{REPO}@{d}@{d}", f"@{d}", "", f"{REPO}@{d.upper()}", f"{REPO}@{d[:-1]}"):
        refused(client.labels, image)
    assert not s.seen
    for repo in ("docker.io/x/y/z", "us-central1-docker.pkg.dev/a/b", "https://us-central1-docker.pkg.dev/a/b/c", REPO + "/", REPO + "@x", "evil.com/us-central1-docker.pkg.dev/a/b/c"):
        with pytest.raises(ValueError):
            m.Registry(s.fetch, repo)


def one_image_only(m):
    s, client = world(m)
    d = digest(b"{}")
    s.blobs[d] = b"{}"
    readable = s.add(None, config={})
    assert client.labels(readable) == {}
    with gives_up(m):
        refused(client.labels, readable)
    config: Any
    for config in (None, [], "x", {"digest": d}, {"mediaType": OCI, "digest": d}, {"mediaType": OCI_CONFIG}, {"mediaType": OCI_CONFIG, "digest": 1},
                   {"mediaType": OCI_CONFIG, "digest": "sha256:../../other"}):
        refused(client.labels, _with(s, config))
    for labels in ({"a": 1}, ["a"], "a", 0):
        refused(client.labels, s.add(labels))
    for raw in (b"[]", b"x", b"1", b"[" * 100_000):
        s.manifests[digest(raw)] = raw
        refused(client.labels, f"{REPO}@{digest(raw)}")


def _with(s, config):
    raw = json.dumps({"schemaVersion": 2, "config": config, "manifests": []}).encode()
    s.manifests[digest(raw)] = raw
    return f"{REPO}@{digest(raw)}"


def failures_pass(m):
    s, client = world(m)
    refused(client.labels, f"{REPO}@sha256:{'0' * 64}")                     # 404: Refused, not Missing
    s, client = world(m)
    image = s.add({"a": "b"})
    s.blobs.clear()
    refused(client.labels, image)
    for part in ("/manifests/", "/blobs/", ELSEWHERE):
        for kind in (Transient, Refused):
            s, client = world(m)
            s.moves = 302 if part == ELSEWHERE else None

            def fail(url, a):
                if part in url:
                    raise kind("docker.pkg.dev: 503")
                return a
            s.change = fail
            refused(client.labels, s.add({"a": "b"}), kind=kind)


TESTS = [right_labels, token_stays, exactly_the_digest, only_ours, one_image_only, failures_pass]


@pytest.mark.parametrize("test", TESTS, ids=lambda t: t.__name__)
def test_registry(test):
    test(reg)


BREAKS = [
    (right_labels, "(301, 302, 303, 307, 308)", "(302, 307)"),
    (right_labels, "        if labels is None:", "        if False:"),
    (right_labels, '{"Accept": ", ".join(MANIFESTS)}', '{"Accept": "*/*"}'),
    (token_stays, "there, token=False)", "there)"),
    (token_stays, 'there.startswith("https://")', "True"),
    (exactly_the_digest, """_need(f"sha256:{hashlib.sha256(data).hexdigest()}" == digest, f"what it gave isn't what the digest names ({path})")""", "pass"),
    (exactly_the_digest, '_need(status == 200, f"{status} ({path})")', "pass"),
    (exactly_the_digest, 'if path == "blobs" and status', "if status"),
    (only_ours, "_need(name == self._name and ", "_need("),
    (only_ours, "DIGEST.fullmatch(digest)", "DIGEST.match(digest)"),
    (only_ours, "if m is None:", "if False:"),
    (one_image_only, 'config.get("mediaType") in CONFIGS and ', ""),
    (one_image_only, 'and DIGEST.fullmatch(config["digest"])', ""),
    (one_image_only, "isinstance(config, dict) and ", ""),
    (one_image_only, "_need(isinstance(labels, dict) and all(isinstance(x, str) for x in labels.values())", "_need(True"),
    (one_image_only, "all(isinstance(x, str) for x in labels.values())", "True"),
    (one_image_only, "(ValueError, RecursionError)", "ValueError"),
    (one_image_only, "_need(isinstance(answer, dict)", "_need(True"),
    (failures_pass, "except Missing:", "except KeyError:"),
    (failures_pass, "except Missing:", "except Exception:"),
]


@pytest.mark.parametrize("test, old, new", BREAKS, ids=range(len(BREAKS)))
def test_a_broken_rule_is_noticed(test, old, new):
    assert SOURCE.count(old) >= 1 and old != new
    test(reg)
    try:
        test(module(SOURCE.replace(old, new)))
    except (Exception, pytest.fail.Exception):
        return
    pytest.fail(f"{test.__name__} doesn't notice {old!r} -> {new!r}")
