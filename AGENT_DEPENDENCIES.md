# Agent dependencies

A task starts only when every task in its `depends_on` (in `AGENT_TASKS.yaml`) is `done`.
`python scripts/agent_tasks.py ready` lists what can start; `python scripts/agent_tasks.py check`
fails on unknown dependencies, duplicate IDs or cycles. This file explains the shape; the YAML is
the authority.

## Waves (plan §11)
```
Wave 1  Phase 0: foundation
        you/admin ─ cloud copy (T0-01) ─ encrypted volumes (T0-02) ─ archive export (T0-14) ─ deletion rehearsal (T0-15)
        data      ─ repository proofs (T0-05) ─┐
        platform  ─ packaging (T0-06) ─────────┴─ Cloud Build + strathe-t1 + merge script (T0-08) ─ P-0.8 (T0-09)
        platform  ─ projects/budgets (T0-07) ─ coordinator (T0-11) ─ watchdog (T0-12), runner accounts (T0-13)
        data      ─ registry tooling (T0-03) ─ registry records (T0-04)
        data      ─ CLEAN_REFERENCE (T0-16) after T0-09, T0-12, T0-13, T0-14
                    │
        ┌───────────┴ T0-08 (strathe-t1) is the gate for Wave 2: T1 fixes and Phase 1 need only it.
        │             T2 studies and partner uploads also need T0-11 to T0-15.
Wave 2  data      ─ Phase 1 splitter (P1) ─ 2a preprocessing (P2A) ─ 2b–2e calibration (P2B..P2E)
        physics   ─ Phase 3 physics (P3), parallel with Phase 2 where modules don't overlap
        platform  ─ Phase 4 reproducibility (P4)
Wave 3  statistician + data ─ Phase 5 reference vehicle (P5), after P2E, P3, P4
        you       ─ 5f physical validation, and the 29 fresh sessions Phase 5 needs (EXT-SESSIONS)
Wave 4  physics   ─ 6A actuation, 6B comms (after P5)
        statistician ─ 6C beliefs/randomness ─ pilot and power ─ 6D confirmatory study
        statistician + orchestrator ─ Phase 7 claims
```

## Non-compute dependencies
- **EXT-SESSIONS:** Phase 5 needs at least 29 new independent sessions (A-089). None exist; this is
  yours to arrange (pool time, partners). Without them Phase 5 is exploratory only.
- **Cloud credit (A-090):** every T2/T3 study depends on the remaining credit, checked at its pilot.
- **Decisions in plan §14** that a task needs are listed in its `decisions` field.

## Shared interfaces (owner decides, others consume)
| Interface | Owner | Consumers |
|---|---|---|
| Split manifest and recording identity (Phase 1) | data | physics, statistician |
| Vehicle Model Bundle schema (§3) | data | all |
| Dynamics model API (Phase 3) | physics | data (calibration), statistician |
| Job schema and runner (`jobs/schema/`, runner) | platform | data, physics, statistician |
| Proof ledger format (`LEDGER.md`, `proofs/`) | data | all |
