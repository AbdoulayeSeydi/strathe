# Strathe: instructions for Claude Code agents

Strathe is a marine/AUV simulation and calibration toolkit. `REMEDIATION_PLAN.md` (v8.7) is the
specification for fixing it and proving that it works. It is frozen: it changes only by numbered
amendments (§16). Read its §0 to §2 before any task, and the section your task names.

## How work is organised
- `AGENT_WORKFLOW.md`: who runs where, worktrees, how work is handed back.
- `AGENT_TASKS.md`: the task board. Work only on a task assigned to you there.
- `AGENT_LOGS/<workstream>.md`: append what you did, what you tested, and what is left.

## Rules (all agents)
1. **One task, its files only.** Change only the files your task owns (AGENT_TASKS.md). If you
   need a change elsewhere, write it in your log and stop.
2. **Your own branch.** Work in your worktree on `agent/<workstream>`. Never commit to `main`,
   never merge, never force-push, never rewrite history. A human reviews and merges.
3. **Tests before handing back.** Run the tests your task lists, plus `cd calibration && python -m pytest tests -q` (as CI runs it)
   for anything under `calibration/`. Paste the summary line into your log.
4. **New features are opt-in.** Off by default, with identical outputs when off.
5. **No credentials.** You have no Google Cloud login and must not ask for one. Cloud changes are
   written as scripts or config; the owner runs them. Never print, store or commit keys or tokens.
6. **No restricted data.** Never read, copy or commit partner data, sealed data, or anything derived
   from them. Never quote the AES keys in OOI `.ini` files. The HoloOcean source (`/holoocean/`) is
   private: never commit it. Work on open data, synthetic data and code.
7. **No downloads** without the owner's yes (name, source, size). No new OOI downloads.
8. **Heavy jobs** (fits, long simulations) don't run on the Mac. Put them on the PC, or write them up
   as a job for the owner.
9. **The plan is evidence-first.** A claim is done only when its proof check (P-x.y) passes and is
   recorded; "it ran" isn't a result.
10. **Stop and ask** when a task is ambiguous, needs a decision in the plan's §14, or would touch
    another agent's files.
