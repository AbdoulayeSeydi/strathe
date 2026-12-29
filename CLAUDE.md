# Strathe: instructions for Claude Code agents

Strathe is a marine/AUV simulation and calibration toolkit. `REMEDIATION_PLAN.md` (v8.16) is the
specification for fixing it and proving that it works. It is frozen: it changes only by numbered
amendments (§16). Read its §0 to §2 before any task, and the section your task names.

## How work is organised
- `AGENT_ORCHESTRATION.md`: the three environments (Mac, PC, Google Cloud), the agents, the loop.
- `AGENT_DEPENDENCIES.md`: the waves and shared interfaces.
- `AGENT_TASKS.yaml`: the task registry. Work only on a task owned by you that is `ready` or
  `in_progress` (`python scripts/agent_tasks.py ready`).
- `.claude/agents/<role>.md`: your role. `AGENT_LOGS/<log>.md`: your implementation packages.

## Rules (all agents)
1. **One task, its files only.** Change only the files your task lists in `AGENT_TASKS.yaml`. If you
   need a change elsewhere, write it in your log and stop.
2. **Your own branch.** Work in your own worktree and branch (`agent/<role>`, see AGENT_ORCHESTRATION.md). Never commit to `main`,
   never merge, never force-push, never rewrite history. A human reviews and merges.
3. **Tests before handing back.** Run the tests your task lists, plus `cd calibration && python -m pytest tests -q` (as CI runs it)
   for anything under `calibration/`. Write the implementation package in your log. Cloud CI (`strathe-t1`
   on the exact head) decides whether a PR can merge, not a local green run.
4. **New features are opt-in.** Off by default, with identical outputs when off.
5. **No credentials, no cloud jobs.** You have no Google Cloud login and must not ask for one. Cloud
   changes are scripts or config the owner runs; studies are requested, never started. Google Cloud is
   used only inside the $300 Free Trial credit (A-090). Never print, store or commit keys or tokens.
   **Never write `/gcbrun` in a pull request,** not even as an example: it starts a paid build, and only
   the owner's session does that (A-097).
6. **No restricted data.** Never read, copy or commit partner data, sealed data, or anything derived
   from them. Never quote the AES keys in OOI `.ini` files. The HoloOcean source (`/holoocean/`) is
   private: never commit it. Work on open data, synthetic data and code.
7. **No downloads** without the owner's yes (name, source, size). No new OOI downloads.
8. **Heavy jobs** (fits, long simulations, Docker builds) don't run on the Mac. Local runs, on the PC
   or with its GPU, are exploratory and never cited in the proof ledger (plan rule 9).
9. **The plan is evidence-first.** A claim is done only when its proof check (P-x.y) passes and is
   recorded; "it ran" isn't a result.
10. **Stop and ask** when a task is ambiguous, needs a decision in the plan's §14, or would touch
    another agent's files.
