"""The code that talks to Google and rclone, against a local HTTP server and a fake rclone. This shows that our side is
consistent with their documentation, not that Google or rclone behave so: T0-14 checks that for real."""
import base64
import hashlib
import json
import os
import subprocess
import tarfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import FILES, ap


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body=b"", **headers):
        self.send_response(code)
        for k, v in {"Content-Length": len(body), **headers}.items():
            self.send_header(k.replace("_", "-"), str(v))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        s, u = self.server, urllib.parse.urlsplit(self.path)
        s.seen.append((self.command, self.path, self.headers.get("Authorization")))
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path in s.blobs:
            return self.reply(200, s.blobs[u.path])
        if u.path in s.redirects:
            return self.reply(307, Location=s.redirects[u.path])
        if u.path == "/storage/v1/b/bkt/o":
            if "delimiter" in q:                        # as Google does: folders and loose objects, over two pages
                pages = {"": {"prefixes": ["results/"], "items": [{"name": "loose"}], "nextPageToken": "2"},
                         "2": {"prefixes": ["ledger/"]}} if q.get("prefix", "") == "" else \
                    {"": {"items": [{"name": "results/"}, {"name": "results/x"}], "nextPageToken": "2"},
                     "2": {"prefixes": ["results/job1/", "results//"]}}
                return self.reply(200, json.dumps(pages[q.get("pageToken", "")]).encode())
            names = [n for n in sorted(s.objects) if n.startswith(q["prefix"])]
            i = int(q.get("pageToken", 0))
            page = {"items": [{"name": n, "size": str(len(s.objects[n])), "timeCreated": "2026-12-20T00:00:00.5Z",
                               "generation": "7", "md5Hash": base64.b64encode(hashlib.md5(s.objects[n]).digest()).decode()}
                              | ({"metadata": s.metadata[n]} if n in s.metadata else {}) for n in names[i:i + 2]]}
            if i + 2 < len(names):
                page["nextPageToken"] = str(i + 2)
            return self.reply(200, json.dumps(page if names else {}).encode())
        name = urllib.parse.unquote(u.path.rsplit("/o/", 1)[-1])
        if name in s.objects and q.get("alt") == "media" and "/" not in u.path.rsplit("/o/", 1)[-1]:
            body = s.objects[name]
            if name == "short":
                return self.reply(200, body[:-1], **{"Content-Length": len(body)})
            return self.reply(200, body)
        self.reply(403 if name == "secret" else 404)

    def do_POST(self):
        s, u = self.server, urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        body = self.rfile.read(int(self.headers["Content-Length"]))
        s.seen.append((self.command, self.path, self.headers.get("Authorization")))
        if q.get("ifGenerationMatch") == "0" and q["name"] in s.objects:
            return self.reply(412)
        s.objects[q["name"]] = body
        self.reply(200, b"{}")


@pytest.fixture
def server():
    made = []

    def make():
        s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        s.objects, s.blobs, s.redirects, s.seen, s.metadata = {}, {}, {}, [], {}
        s.url = f"http://127.0.0.1:{s.server_port}"
        threading.Thread(target=s.serve_forever, daemon=True).start()
        made.append(s)
        return s
    yield make
    for s in made:
        s.shutdown()
        s.server_close()


def test_cloud_storage_calls(server):
    s = server()
    g = ap.GcsStore(lambda: "tok", s.url)
    names = ["job1/a b/#x?.csv", "job1/b", "job1/c", "job1/d", "job1/e"]
    for n in names:
        s.objects[n] = n.encode()
    listed = g.list("bkt", "job1/")
    assert [o.name for o in listed] == sorted(names)                            # over three pages
    assert listed[0].md5 == hashlib.md5(names[0].encode()).hexdigest() and listed[0].generation == "7"
    assert g.list("bkt", "none/") == []
    assert g.level("bkt", "") == (["results", "ledger"], ["loose"])
    assert g.level("bkt", "results/") == (["job1", ""], ["x"])                  # not the placeholder of the folder itself
    assert b"".join(g.read("bkt", names[0])) == names[0].encode()
    g.create("bkt", "ledger/r.json", b"1")
    with pytest.raises(ap.Exists):
        g.create("bkt", "ledger/r.json", b"2")
    assert s.objects["ledger/r.json"] == b"1"
    assert {a for _, _, a in s.seen} == {"Bearer tok"} and not any("tok" in p for _, p, _ in s.seen)


def test_a_listing_brings_the_metadata_along(server):
    """As Google's object resource gives it: https://docs.cloud.google.com/storage/docs/json_api/v1/objects (`metadata`,
    "User-provided metadata, in key/value pairs"); it is left out if there is none."""
    s = server()
    s.objects, s.metadata = {"j/a": b"", "j/definition.json": b"{}"}, {"j/definition.json": {ap.CODES: '["partner_a_pool"]'}}
    a, d = ap.GcsStore(lambda: "tok", s.url).list("bkt", "j/")
    assert a.meta == {} and ap.registry_codes("j", d) == {"partner_a_pool"}
    with pytest.raises(ap.Refused, match="doesn't say whose data"):
        ap.registry_codes("j", a)


def test_cloud_storage_errors_are_refusals(server):
    s = server()
    g = ap.GcsStore(lambda: "tok", s.url)
    for name, why in (("secret", "403"), ("absent", "404")):
        with pytest.raises(ap.Refused, match=why):
            list(g.read("bkt", name))
    s.objects["short"] = b"12345"
    with pytest.raises(ap.Refused, match="cut short"):
        list(g.read("bkt", "short"))


def test_the_store_cant_delete():
    assert not [m for m in dir(ap.GcsStore) + dir(ap.RcloneCopy) if "delete" in m or "remove" in m]


def test_tokens_are_impersonated_renewed_and_never_on_a_command_line():
    calls, clock = [], [0.0]

    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, f"tok{len(calls)}\n", "")
    t = ap.Token("sa@fake.test", run, lambda: clock[0])
    assert t() == t() == "tok1"
    clock[0] = 41 * 60
    assert t() == "tok2"
    assert calls[0] == ["gcloud", "auth", "print-access-token", "--impersonate-service-account=sa@fake.test"]
    with pytest.raises(ap.Refused):
        ap.Token("x", lambda c, **k: subprocess.CompletedProcess(c, 1, "", "no"))()


# ---------------------------------------------------------------- images

def image(s, layers=(b"layer1", b"layer2")):
    def dig(b):
        return "sha256:" + hashlib.sha256(b).hexdigest()
    config = b'{"os":"linux"}'
    m = json.dumps({"mediaType": "application/vnd.oci.image.manifest.v1+json",
                    "config": {"digest": dig(config), "size": len(config)},
                    "layers": [{"digest": dig(b), "size": len(b)} for b in layers]}).encode()
    s.blobs[f"/v2/p/r/img/manifests/{dig(m)}"] = m
    for b in (config, *layers):
        s.blobs[f"/v2/p/r/img/blobs/{dig(b)}"] = b
    return f"host.test/p/r/img@{dig(m)}", dig(layers[0])


def test_an_image_is_pulled_archived_and_restored(w, server, tmp_path):
    s, other = server(), server()
    ref, layer = image(s)
    path = f"/v2/p/r/img/blobs/{layer}"
    other.blobs["/signed"] = s.blobs.pop(path)          # registries send blobs from another host
    s.redirects[path] = other.url.replace("127.0.0.1", "localhost") + "/signed"
    (tmp_path / "uv.lock").write_text("lock")

    def pull(r, p):
        ap.pull_image(lambda: "tok", r, p, s.url)
    assert w.archive.export_image(ref, tmp_path / "uv.lock", pull) == "SAFE"
    assert other.seen[0][2] is None                     # our token didn't go there
    w.cloud.add_job("open", "job1", FILES, image=ref)
    w.archive.export_job("open", "job1")
    out = []
    assert ap.restore(w.roots["open"], "job1", tmp_path / "clean", ap.Deleted(), out.append)
    assert "image is verified" in out[1] and (tmp_path / "clean/image/uv.lock").read_text() == "lock"
    n = len(s.seen)
    assert w.archive.export_image(ref, tmp_path / "uv.lock", pull) == "SAFE" and len(s.seen) == n       # not pulled again


def test_a_wrong_image_is_refused(w, server, tmp_path):
    s = server()
    ref, layer = image(s)
    lock = tmp_path / "uv.lock"
    lock.write_text("lock")
    with pytest.raises(ap.Refused, match="by digest"):
        w.archive.export_image("host.test/p/r/img:latest", lock, None)
    s.blobs[f"/v2/p/r/img/blobs/{layer}"] = b"LAYER1"   # the right size, other content
    with pytest.raises(ap.Refused, match="doesn't have its hash"):
        w.archive.export_image(ref, lock, lambda r, p: ap.pull_image(lambda: "tok", r, p, s.url))
    assert not any("06_images" in r for r in w.on_drive())
    good, _ = image(s)
    tar = tmp_path / "i.tar"
    s.blobs[f"/v2/p/r/img/blobs/{layer}"] = b"layer1"
    ap.pull_image(lambda: "tok", good, tar, s.url)
    ap.verify_image(tar, good[-64:])
    with pytest.raises(ap.Refused, match="another digest"):
        ap.verify_image(tar, "0" * 64)
    with tarfile.open(tar) as t:
        members = [(m, t.extractfile(m).read()) for m in t.getmembers()][:-1]
    with tarfile.open(tar, "w") as t:                   # without its last layer
        for m, b in members:
            t.addfile(m, ap.io.BytesIO(b))
    with pytest.raises(ap.Refused, match="isn't complete"):
        ap.verify_image(tar, good[-64:])


# ---------------------------------------------------------------- rclone

class FakeRclone:
    """Understands the few commands we use, over a local folder. Encrypted names are reversed, contents are flipped."""

    def __init__(self, root):
        self.root, self.calls = Path(root), []

    def where(self, remote, env):
        name, _, path = remote.partition(":")
        if name == "STRATHE_GCS":
            return self.root / path, None
        raw = env[f"RCLONE_CONFIG_{name}_REMOTE"].partition(":")[2]
        assert env[f"RCLONE_CONFIG_{name}_TYPE"] == "crypt" and path == ""
        return self.root / raw, env[f"RCLONE_CONFIG_{name}_PASSWORD"]

    @staticmethod
    def enc(rel, key):
        return f"{key}~{rel[::-1].replace('/', '!')}" if key else rel

    @staticmethod
    def flip(b, key):
        return bytes(x ^ 0x5A for x in b) if key else b

    def __call__(self, cmd, input=None, env=None, **kw):
        assert cmd[0] == "rclone"
        self.calls.append((cmd, env))
        out, code = "", 0
        args = [a for a in cmd[2:] if not a.startswith("--")]
        flags = {a: cmd[i + 1] for i, a in enumerate(cmd[:-1]) if a.startswith("--")}
        rels = Path(flags["--files-from-raw"]).read_text("utf-8").splitlines() if "--files-from-raw" in flags else []
        op = cmd[1]
        if op == "obscure":
            out = "obs-" + hashlib.sha256(input.encode()).hexdigest()[:6]
        elif op in ("lsf", "lsjson"):
            folder, key = self.where(args[-1], env)
            if not folder.is_dir():
                return subprocess.CompletedProcess(cmd, 3, "", "directory not found")
            stored = [p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()]
            plain = {(s.split("~")[1].replace("!", "/")[::-1] if key else s): s for s in stored
                     if not key or s.startswith(key + "~")}
            out = "\n".join(plain) if op == "lsf" else json.dumps(
                [{"Path": p, "EncryptedPath": s} for p, s in plain.items()])
        elif op == "copy" and ":" in args[1] and not os.path.isabs(args[1]):
            dst, key = self.where(args[1], env)
            for r in rels:
                p = dst / self.enc(r, key)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(self.flip((Path(args[0]) / r).read_bytes(), key))
        elif op == "copy":
            src, key = self.where(args[0], env)
            for r in rels:
                if (src / self.enc(r, key)).is_file():
                    (Path(args[1]) / r).parent.mkdir(parents=True, exist_ok=True)
                    (Path(args[1]) / r).write_bytes(self.flip((src / self.enc(r, key)).read_bytes(), key))
                else:
                    code = 1
        elif op in ("check", "cryptcheck"):
            dst, key = self.where(args[1], env)
            assert (op == "cryptcheck") == bool(key)
            for r in rels:
                p = dst / self.enc(r, key)
                same = p.is_file() and self.flip(p.read_bytes(), key) == (Path(args[0]) / r).read_bytes()
                out += f"{'=' if same else '*' if p.is_file() else '+'} {r}\n"
                code = code if same else 1
        else:
            raise AssertionError(op)
        return subprocess.CompletedProcess(cmd, code, out, "")


@pytest.fixture
def rc(tmp_path):
    fake = FakeRclone(tmp_path / "gcs")
    return ap.RcloneCopy({"open": lambda: "TOKOPEN", "restricted": lambda: "TOKREST"}, fake), fake


def src(tmp_path):
    root = tmp_path / "src"
    for r in ("d/one.bin", "d/two.bin"):
        (root / r).parent.mkdir(parents=True, exist_ok=True)
        (root / r).write_bytes(r.encode())
    return root, ["d/one.bin", "d/two.bin"]


@pytest.mark.parametrize("group", ["open", "partner_a"])
def test_rclone_round_trip(rc, tmp_path, group):
    copy, fake = rc
    root, rels = src(tmp_path)
    if group != "open":
        copy.unlock(group, "correct horse")
    assert copy.listing(group) == set() and copy.uris(group, rels) == []
    copy.put(group, root, rels)
    assert copy.listing(group) == set(rels)
    copy.fetch(group, [*rels, "absent"], tmp_path / "back")
    assert (tmp_path / "back/d/one.bin").read_bytes() == b"d/one.bin" and not (tmp_path / "back/absent").exists()
    (root / "d/two.bin").write_bytes(b"changed")
    (root / "new").write_bytes(b"new")
    assert copy.compare(group, root, [*rels, "new"]) == {"d/one.bin": "same", "d/two.bin": "differs", "new": "missing"}
    uris = copy.uris(group, rels)
    if group == "open":
        assert uris == [f"gs://strathe-archive-open/Strathe_Data/{r}" for r in rels]
    else:
        assert all(u.startswith("gs://strathe-archive-restricted/partner_a/") for u in uris)
        assert not any("one.bin" in u for u in uris)
        assert (tmp_path / "gcs" / uris[0][5:]).read_bytes() != b"d/one.bin"
    for cmd, env in fake.calls:
        line = " ".join(cmd)
        assert "TOK" not in line and "horse" not in line and "one.bin" not in line
        assert env["RCLONE_CONFIG_STRATHE_GCS_ACCESS_TOKEN"] == ("TOKOPEN" if group == "open" else "TOKREST")
        assert env["RCLONE_CONFIG"] == os.devnull and "horse" not in json.dumps(dict(env))


def test_restricted_data_are_never_sent_without_a_key(rc, tmp_path):
    copy, fake = rc
    root, rels = src(tmp_path)
    with pytest.raises(ap.Refused, match="never sent unencrypted"):
        copy.put("partner_a", root, rels)
    assert fake.calls == []


def test_a_wrong_or_shared_passphrase_is_refused(rc, tmp_path):
    copy, _ = rc
    root, rels = src(tmp_path)
    copy.unlock("partner_a", "right")
    copy.put("partner_a", root, rels)
    with pytest.raises(ap.Refused, match="reads 0 of the 2"):
        copy.unlock("partner_a", "wrong")
    assert "partner_a" not in copy.crypt
    with pytest.raises(ap.Refused, match="same passphrase"):
        ap.unlock_groups(copy, ["partner_b", "partner_c"], lambda p: "the same long passphrase")


def test_the_first_passphrase_of_a_group_is_asked_twice(rc, tmp_path):
    """Nothing is stored yet, so nothing can show that it is mistyped."""
    copy, _ = rc
    good = "a long enough passphrase"

    def answers(*given):
        left = list(given)
        return lambda p: left.pop(0)
    with pytest.raises(ap.Refused, match="differ"):
        ap.unlock_groups(copy, ["partner_a"], answers(good, good + "x"))
    with pytest.raises(ap.Refused, match="shorter than 20"):
        ap.unlock_groups(copy, ["partner_a"], answers("x" * 19, "x" * 19))
    assert copy.crypt == {}
    ap.unlock_groups(copy, ["partner_a"], answers(good, good))
    root, rels = src(tmp_path)
    copy.put("partner_a", root, rels)
    ap.unlock_groups(copy, ["partner_a"], answers(good))                        # now a wrong one would show: asked once


def test_a_file_rclone_doesnt_report_isnt_called_the_same():
    quiet = ap.RcloneCopy({"open": lambda: "t"}, lambda cmd, **k: subprocess.CompletedProcess(cmd, 0, "= a\n", ""))
    assert quiet.compare("open", Path("."), ["a", "b"]) == {"a": "same", "b": "differs"}


def test_a_failed_rclone_is_a_refusal():
    bad = ap.RcloneCopy({"open": lambda: "t"}, lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, "", "denied"))
    for act in (lambda: bad.listing("open"), lambda: bad.put("open", Path("."), ["a"])):
        with pytest.raises(ap.Refused, match="denied"):
            act()


def test_the_whole_export_through_rclone(w, tmp_path):
    w.allow("partner_a_pool")
    w.copy = ap.RcloneCopy({"open": lambda: "a", "restricted": lambda: "b"}, FakeRclone(tmp_path / "gcs"))
    w.copy.unlock("partner_a", "right")
    a = w.new()
    w.cloud.add_job("restricted", "job2", {"r.csv": b"partner result"}, records=["partner_a_pool"])
    assert a.export_job("restricted", "job2") == "SAFE"
    w.damage("04_cloud/results/job2/r.csv", group="partner_a")
    rep = a.check(w.vol("partner_a"), sample=5)
    assert rep.repaired == ["04_cloud/results/job2/r.csv"] and rep.healthy() and rep.sample_ok == 3
    assert not any(b"partner result" in p.read_bytes() for p in (tmp_path / "gcs").rglob("*") if p.is_file())
