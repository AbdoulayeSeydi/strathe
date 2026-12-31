"""A stand-in for Cloud Storage, and a made-up job. No network, no real data."""
import datetime as dt
import hashlib
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from services.task import attempt as a  # noqa: E402
from services.task import finalize as f  # noqa: E402
from services.task import storage as s  # noqa: E402

GIB, RESULTS, OPEN = 2**30, "strathe-results", "strathe-data-open"
FILES = ["fit.json", "tables/a.csv", "tables/b.csv", "trace.bin"]
T0 = dt.datetime(2027, 1, 10, 12, tzinfo=dt.timezone.utc)
RULES = {"philox-6c": lambda job_seed, index: 1000 * job_seed + index}      # for the tests only, so that a seed is easy to read


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Killed(BaseException):
    """The VM is gone. Not an Exception, so that no code of the task runs after it, except `finally`."""


class Bucket:
    """Create-only objects, as the task's token allows (A-060): it creates below the job's two prefixes, and reads those and the
    declared inputs. Overwriting is refused, and there is no delete. Listings come in small pages. `hook(op, name, done)` runs before
    and after each request, and may raise."""

    def __init__(self, job="pilot-1", page=3):
        self.objects, self.log, self.page, self.lock, self.hook = {}, [], page, threading.Lock(), lambda op, name, done: None
        self.own = ((RESULTS, f"results/{job}/"), ("strathe-checkpoints", f"checkpoints/{job}/"))
        self.inputs = []

    def _may(self, bucket, name, read):
        if not any(bucket == b and name.startswith(p) for b, p in (*self.own, *(self.inputs if read else ()))):
            raise PermissionError(f"403: {bucket}/{name}")

    def create(self, bucket, name, data):
        self._may(bucket, name, False)
        self.log.append(("create", name))
        self.hook("create", name, False)
        data = data if isinstance(data, bytes) else Path(data).read_bytes()
        with self.lock:
            if (bucket, name) in self.objects:
                raise s.Exists(name)
            self.objects[bucket, name] = data
        self.hook("create", name, True)
        return hashlib.md5(data).hexdigest()

    def get(self, bucket, name, sink):
        self._may(bucket, name, True)
        self.log.append(("get", name))
        self.hook("get", name, False)
        if (bucket, name) not in self.objects:
            raise s.Missing(name)
        data = self.objects[bucket, name]
        for i in range(0, len(data), 7):
            sink.write(data[i:i + 7])
            self.hook("get", name, True)

    def list(self, bucket, prefix, page):
        self._may(bucket, prefix, True)
        self.log.append(("list", prefix))
        self.hook("list", prefix, False)
        found = sorted(n for b, n in list(self.objects) if b == bucket and n.startswith(prefix))
        at = page or 0
        items = [s.Item(n, len(self.objects[bucket, n]), hashlib.md5(self.objects[bucket, n]).hexdigest()) for n in found[at:at + self.page]]
        return items, at + self.page if at + self.page < len(found) else None

    def names(self, part=""):
        return sorted(n for _, n in self.objects if part in n)

    def count(self, *ops):
        return sum(op in ops for op, _ in self.log)


def definition():
    folder = {"uri": f"gs://{OPEN}/pool/", "rights_record": "ntnu_ariel", "data_use_entry": "use-1",
              "files": [{"path": "one.csv", "sha256": sha(b"1,2")}, {"path": "deep/two.csv", "sha256": sha(b"3,4")}]}
    return {
        "name": "coverage_pilot", "purpose": "Made up", "ledger_claims": ["P-0.7"], "tier": "T2",
        "image": f"us-central1-docker.pkg.dev/strathe-ci/strathe/strathe@sha256:{'a' * 64}", "git_sha": "1" * 40,
        "command": "python", "args": ["-m", "study"],
        "machine": {"type": "n9-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "Test Lake"},
        "threads": {"OMP_NUM_THREADS": 1, "OPENBLAS_NUM_THREADS": 1, "OPENBLAS_CORETYPE": "Haswell"},
        "region": "us-central1", "provisioning": "SPOT", "task_count": 2, "parallelism": 2, "timeout_per_task": 1200,
        "max_retry_count": 3, "retry_exit_codes": [50001, 50003],
        "checkpoint": {"interval": 300, "uri_prefix": "gs://strathe-checkpoints/checkpoints/pilot-1/", "fingerprint_fields": ["seeds"]},
        "inputs": [{"uri": f"gs://{OPEN}/ntnu/run1.csv", "sha256": sha(b"5,6"), "rights_record": "ntnu_ariel", "data_use_entry": "use-1"}, folder],
        "seeds": {"job_seed": 7, "task_seed_rule": "philox-6c"},
        "outputs": {"prefix": "results/pilot-1/", "files": list(FILES)},
        "resource_gate": {"runtime_per_task": 640, "memory_bytes": 8 * GIB, "failure_rate": 0.02, "agent_log_bytes": 2**14,
                          "output_bytes": 100, "checkpoint_bytes": 40},
        "max_estimated_cost_usd": "2.50", "max_cost_usd_hard": "9.00", "max_wall_clock": 4500, "boot_allowance": 360, "vm_overhead": "0.10",
        "tasks_per_vm": 1, "disks": [{"kind": "boot", "type": "pd-balanced", "size_bytes": 50 * GIB}], "resources": ["cpu_vm", "boot_disk"],
        "max_output_bytes": GIB, "max_checkpoint_bytes": GIB, "max_objects": 400, "max_class_a_ops": 1000, "max_class_b_ops": 1000,
        "max_log_bytes": 2**20, "network": {"external_ip": False, "private_google_access": True, "region_only": True},
        "approval": "none", "labels": {"job_id": "pilot-1", "tier": "t2", "ledger_claim": "p-0_7"}}


def study(task, steps=6, save=True):
    """Deterministic work with a checkpoint after each step: a chain of hashes from the seed and the inputs."""
    if task.state is None:
        data = b"".join(p.read_bytes() for x in task.inputs for p in (sorted(x.rglob("*.csv")) if x.is_dir() else [x]))
        done, value = 0, sha(b"%d" % task.seed + data).encode()
    else:
        done, value = int(task.state[:1]), task.state[1:]
    for i in range(done, steps):
        value = sha(value).encode()
        if save:
            task.checkpoint(b"%d" % (i + 1) + value)
    (task.out / "tables").mkdir()
    for name in FILES:
        (task.out / name).write_bytes(name.encode() + value)


class Job:
    """The job, its bucket and a clock that the test moves. run() is one attempt, and may be called from several threads."""

    def __init__(self, tmp_path):
        self.d, self.store, self.tmp, self.now, self.said = definition(), Bucket(), tmp_path, T0, []
        self.log = b"{}\n"                                                   # the exported log
        self.reservation = "e" * 32
        self.end, self.lock, self.n, self.slept = T0 + dt.timedelta(seconds=4500), threading.Lock(), 0, []
        self.events, self.tries = {}, {}                                     # Batch's own list and count of attempts, by task
        self.put("ntnu/run1.csv", b"5,6")
        self.put("pool/one.csv", b"1,2")
        self.put("pool/deep/two.csv", b"3,4")
        self.store.inputs = [(OPEN, "ntnu/run1.csv"), (OPEN, "pool/")]

    def put(self, name, data, bucket=OPEN):
        self.store.objects[bucket, name] = data

    def deadline(self):
        return s.Deadline(self.end, lambda: self.now, kill=lambda code: None)

    def new_id(self, now):
        with self.lock:
            self.n += 1
            return f"{now:%Y%m%dT%H%M%SZ}-01234567-89ab-4cde-8f01-{self.n:012x}"

    def event(self, index, state, code=None):
        """Batch notes a change of a task's state, in the form of its StatusEvent."""
        with self.lock:
            e = {"type": "STATUS_CHANGED", "description": f"Task state is {state}", "eventTime": f"{self.now:%Y-%m-%dT%H:%M:%S.123456789Z}", "taskState": state}
            self.events.setdefault(index, []).append(e | ({"taskExecution": {"exitCode": code}} if code else {}))

    def run(self, index=0, work=study, **more):
        with self.lock:
            self.now += dt.timedelta(seconds=1)
            again = self.tries.get(index, 0)
            self.tries[index] = again + 1
        self.event(index, "ASSIGNED")
        self.event(index, "RUNNING")
        code = 50001                                                         # what Batch says if the VM is gone
        try:
            code = self._run(index, work, {"environ": {"BATCH_TASK_RETRY_ATTEMPT": str(again)}, **more})
            return code
        finally:
            self.event(index, "FAILED" if code else "SUCCEEDED", code)

    def _run(self, index, work, more):
        options = {"reservation": self.reservation, "store": self.store, "bucket": RESULTS, "deadline": self.deadline(), "folder": self.tmp / "disk", "work": work,
                   "seed_rules": RULES, "cpu": lambda: "Test CPU @ 2 GHz", "new_id": self.new_id, "sleep": self.slept.append,
                   "say": self.said.append, **more}
        return a.run_task(self.d, index, **options)

    def attempt(self, n):
        return next(x.split("/")[5] for x in self.store.names("/attempts/") if f"{n:012x}" in x)

    def commit(self, index=0):
        return f"results/pilot-1/tasks/{index}/COMPLETE.json"

    def outputs(self, n, index=0):
        at = f"results/pilot-1/tasks/{index}/attempts/{self.attempt(n)}/"
        return {f: self.store.objects.get((RESULTS, at + f)) for f in FILES}

    def facts(self, **more):
        """All that the coordinator knows, and the log export. `events` may be given instead of Batch's own."""
        events = more.pop("events", self.events)
        self.put("results/pilot-1/logs/batch.jsonl", self.log, RESULTS)
        log = {"path": "logs/batch.jsonl", **s.hashes(self.log)}
        return {"project": "strathe-ci", "job_definition_sha256": sha(a.encode(self.d)[:-1]), "uv_lock_sha256": "c" * 64, "approval": None, "cancellation": None,
                "logs": [log], "classes": {"fit.json": "C", "tables/a.csv": "B", "tables/b.csv": "B", "trace.bin": "B"}, "registry_codes": [],
                "batch": [a.limits.batch_events(self.d, events.get(i, [])) for i in range(self.d["task_count"])],
                "cost": {"e_usd": "2.10", "w_usd": "8.70", "w_wall_usd": "8.00", "deadline": "2027-01-10T13:15:00Z", "accrued_usd": "1.02",
                         "actual_usd": None}, **more}

    def finalize(self, **more):
        self.now += dt.timedelta(seconds=60)
        self.fixed(self.facts(**more))
        return self.last(reservation=self.reservation)

    def finalize_again(self, **more):
        """The manifest with Batch's own list, at the same moment."""
        del self.store.objects[RESULTS, "results/pilot-1/manifest.json"]
        self.now -= dt.timedelta(seconds=60)
        return self.finalize(**more)

    def fixed(self, facts):
        """What the coordinator puts into the job's folder. Create-only there; a test may finalize again with other facts."""
        self.put("results/pilot-1/definition.json", a.encode(self.d), RESULTS)
        self.put("results/pilot-1/facts.json", a.encode(facts), RESULTS)

    def last(self, **more):
        return f.finalize("pilot-1", **{"reservation": self.reservation, "store": self.store, "bucket": RESULTS, "seed_rules": RULES,
                                        "now": lambda: self.now, "sleep": self.slept.append, **more})


@pytest.fixture
def job(tmp_path):
    return Job(tmp_path)
