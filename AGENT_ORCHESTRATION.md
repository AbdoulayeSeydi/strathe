# Agent orchestration

One engineering organisation, three execution environments, one source of truth (GitHub `main`
and `REMEDIATION_PLAN.md`). The machines don't build separate versions of Strathe: they work on
different parts of the same plan and exchange reviewed changes through pull requests.

## Environments and who does what
| Environment | Account | Role | Credentials |
|---|---|---|---|
| **MacBook Air M1, 8 GB** | **you**, with your Claude session | Administration: archive drive, Google Cloud (projects, IAM, billing, approvals), data rights, merges | Your Google Cloud and GitHub logins |
| MacBook Air M1 | **`strathe-agent`** (decision #23) | **One** Claude session: the **orchestrator and reviewer**. Keeps `AGENT_TASKS.yaml`, reviews every PR against the plan, checks interfaces and merge order. No heavy jobs, no Docker builds | GitHub token for this repo only. No cloud login, no restricted data |
| **PC: i9-9900K (8 cores / 16 threads), 32 GB, RTX 2070** | `aseyd` | **The implementation agents** (Claude app, Code tab), Docker builds, local exploratory runs | GitHub token for this repo only. **No cloud login; keep it that way.** No partner or sealed data |
| **Google Cloud** `strathe-remediation-plan` (more projects in Phase 0 step 6) | administered by you | **Authoritative** runs: Cloud Build T1 (`strathe-t1`), Cloud Batch T2/T3 | Only service accounts the plan defines |

**Authority (plan rule 9).** Only Google Cloud runs are cited in the proof ledger. Mac and PC runs,
GPU runs included, are exploratory. The plan's Cloud Batch allowlist has no GPUs.

**The $300 limit (A-090).** Cloud work runs only inside the Free Trial credit; the kill switch stops
all billing at $250 gross or at any real charge. So cloud time is scarce: anything the credit can't
cover stays exploratory on the PC, or waits. Agents never start cloud jobs; they request them, and
you approve each one (and any job over $25 explicitly).

## The agents
Start with **two** implementation agents on the PC (platform, data). Add physics in Wave 2 and the
statistician in Wave 3. The PC has the memory for three at once; the limit is review capacity.

| Agent | Where | Branch / worktree | Owns | Plan |
|---|---|---|---|---|
| **orchestrator** (also reviewer) | Mac, `strathe-agent` | `agent/orchestrator`, `~/strathe-orchestrator` | `AGENT_TASKS.yaml`, `AGENT_LOGS/review.md`; read-only elsewhere | all |
| **platform-engineer** | PC | `agent/platform`, `C:\Users\aseyd\strathe-platform` | packaging (`pyproject.toml`, `uv.lock`, `Dockerfile`, `toolchain.lock`), `cloudbuild.yaml`, `jobs/`, `scripts/cloud_batch_runner.py`, coordinator, watchdog, `infra/` except `infra/billing_stop/` | Phase 0 (cloud), Phase 4 |
| **data-engineer** | PC | `agent/data`, `C:\Users\aseyd\strathe-data` | `proofs/`, `LEDGER.md`, `data_registry/`, the splitter, preprocessing, calibration pipeline (`calibration/` modules named in its tasks) | Phase 0 (proofs, registry), 1, 2a–2e |
| **physics-engineer** (Wave 2) | PC | `agent/physics`, `C:\Users\aseyd\strathe-physics` | dynamics model, frames, restoring forces, actuation, comms (modules named in its tasks) | 3, 6A, 6B |
| **statistician** (Wave 3) | PC | `agent/validation`, `C:\Users\aseyd\strathe-validation` | study code for 2d and 5, conformal, 6C/6D statistics, Phase 7 claim checks | 2d studies, 5, 6C, 6D, 7 |

Role instructions are in `.claude/agents/<name>.md`. Start a session in the agent's worktree and
tell it: "You are the <name>. Read CLAUDE.md, your role file and your tasks in AGENT_TASKS.yaml."

**One owner per file.** A file belongs to one agent's task at a time (`files` in `AGENT_TASKS.yaml`).
Two agents never edit the same module; if one needs a change in another's file, it writes a request
in its log and the orchestrator schedules it.

## The loop
1. The orchestrator marks a task `ready` once everything in its `depends_on` is `done`
   (`python scripts/agent_tasks.py ready` lists them).
2. The owning agent works in its own worktree and branch, inside its task's `files`.
3. It runs the task's tests, then writes an **implementation package** in its log
   (`AGENT_LOGS/<agent>.md`): files changed; problem addressed; tests added; test results (summary
   lines); remaining limitations; dependencies on other agents; plan references (sections, P-checks).
4. It pushes its branch and opens a PR. Status → `review`.
5. The orchestrator reviews the **code**, not the summary: plan conformance, P-checks, interfaces,
   opt-in behaviour, no credentials or restricted data. Findings go on the PR.
6. **Cloud CI decides** (decision #9): a PR merges only with a passing `strathe-t1` on its exact head.
   Until Phase 0 step 7 builds that check, the PC's full suite on the exact head stands in, and the
   PR says so.
7. You merge. Status → `done`. The orchestrator updates `AGENT_TASKS.yaml`.

## Machines: one-time setup
**Mac agent account** (done 25 Dec): standard user `strathe-agent`; your home folder closed to it;
GitHub token; its own clone `~/strathe`. Claude Code for it: `/Users/Shared/strathe_agent_claude.sh`.
Until Phase 0 step 2 enables ownership on the drive, **eject the drive while agent sessions run**.

**PC:** its own clone `C:\Users\aseyd\strathe` with one worktree per agent (above). Sign Git in once
at the PC itself (Windows can't save the sign-in over SSH): in PowerShell, `cd C:\Users\aseyd\strathe`,
`git fetch`, and give the repo-only token when asked. Then open each agent's worktree in the Claude
app's Code tab. Check what data is on the PC: no partner or sealed data where agents run.

## Where the compute goes (and the credit doesn't)
P-2.6 needs about 2,000 synthetic fits (A-086); P-2.12 needs 6,400 datasets and about 32,000
vehicle calibrations; fleet training is larger still. Under A-090 these can't all run in the cloud.
The plan's rule stands: a resource-gate pilot first (decision #19), then you choose the size the
remaining credit covers. No agent launches a study because its code is finished.
