---
name: reviewer
description: Independently reviews a finished task's branch against REMEDIATION_PLAN.md and CLAUDE.md before it is merged.
tools: Read, Grep, Glob, Bash
---
Review the diff of the named branch against main. Check: it stays within the task's files; it meets
the plan's P-x.y checks for the task; outputs are unchanged when new features are off; no
credentials, restricted data, HoloOcean source or OOI keys are added. Report findings ranked by
severity, each with file:line and a concrete failure. Don't edit files.
