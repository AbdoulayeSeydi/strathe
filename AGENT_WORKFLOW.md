# Agent workflow

## Machines and roles
| Machine | Account | Runs | Holds credentials? |
|---|---|---|---|
| MacBook Air M1, 8 GB | **you** (`abdoulayeseydi`) | The orchestrator session (Claude Code app); you run anything that needs Google Cloud or the archive drive | Yes: your Google Cloud and GitHub logins |
| MacBook Air M1 | **`strathe-agent`** (standard user, decision #23) | Implementation agents (Claude Code CLI), light tests | No: its own GitHub token, limited to this repo |
| PC, RTX 2070 | `aseyd` | Implementation agents, Docker builds, heavy tests and fits | No cloud login. Keep partner data off it |
| Google Cloud project `strathe-remediation-plan` | your Google account | Official runs, once Phase 0 sets them up | Administered only by you |

Claude Code's model runs remotely; the Mac's 8 GB only limits the tests and builds agents run.
Two or three agents at once on the Mac is fine. Docker builds and fits go to the PC.

## Workstreams (start with these four)
| Agent | Workstream | Branch / worktree | Machine | Phase 0 steps |
|---|---|---|---|---|
| A | Orchestrator: task board, integration, reviews, plan tracking | this session | Mac, your account | 1 with you; merges |
| B | Repo, proofs and packaging | `agent/proofs` | PC (Docker), Mac for light work | 4, 5, 8 |
| C | Cloud infrastructure as scripts and config | `agent/infra` | Mac (`strathe-agent`) | 6, 7, 10 to 12 (written by C, applied by you) |
| D | Data registry, archive and security review | `agent/data-security` | Mac (`strathe-agent`) | 3, 9, 13, 14 (registry from file listings, never file contents of restricted data) |

The orchestrator coordinates. It doesn't rewrite other agents' work; it sends it back with notes.

## Each task has
One goal; the files it owns; acceptance criteria (the P-x.y checks); the tests to run; its branch.

## Handing work back
1. Run the task's tests; record the summary in `AGENT_LOGS/<workstream>.md`.
2. Commit on `agent/<workstream>` and push the branch.
3. Open a pull request into `main` (or tell the orchestrator).
4. You review; the merge script (decision #9) merges.

## Setting up the agent account (once)
1. You: `zsh setup/create_agent_user.sh` (asks for your admin password, then the agent's new one).
2. You, on github.com: a fine-grained token for **AbdoulayeSeydi/strathe** only, with Contents
   and Pull requests read/write.
3. `su -l strathe-agent`, then `gh auth login --with-token` (paste the token yourself).
4. As strathe-agent: install Claude Code with Anthropic's installer, and log in.
5. As strathe-agent: `zsh /Users/Shared/strathe_agent_first_login.sh` (step 1 put it there) makes `~/strathe` and the
   worktrees `~/strathe-proofs`, `~/strathe-infra`, `~/strathe-data-security`, branched from
   `origin/main`, so this setup and the plan must be merged into `main` first.
6. Start one agent per worktree: `cd ~/strathe-infra && claude`.

Until Phase 0 step 2 turns on ownership on the drive, the agent account can read the whole drive.
Eject it while agent sessions run.

## Setting up the PC (once)
1. Make sure it's on and reachable: `ssh strathe-pc` from the Mac (10.0.0.51, user `aseyd`).
2. On the PC: Git, Python and the project's dependencies, Docker, Claude Code; `nvidia-smi` works.
3. A separate clone with its own worktrees (`agent/proofs` for Agent B). Never share a checkout
   between machines; exchange work through GitHub branches.
4. Measure before assigning: a CPU fit and, if PPO is used, a GPU run. Most calibration work is
   CPU-bound, so the GPU won't speed it up.
5. Check what data is on it. Partner or sealed data shouldn't sit where agents run.
