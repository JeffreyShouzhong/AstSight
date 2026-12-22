## Agent skills

### Automated skill execution

When a task uses a Skill with a scripted framework, the framework owns the workflow and you operate it. Start from the current-stage prompt/context it generates, produce the candidate input it requests, submit it through the framework's commands, and let the framework own schemas, identifiers, quality gates, consistency checks, and final artifacts.

A rule or use-case deliverable is complete only after every required gate passes and the framework has materialized the result. When a gate fails, revise the candidate from the exact findings and resubmit; if a blocker remains, report it with the failed gate.

### Issue tracker

Issues and specs are tracked as Markdown files under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Triage labels

The repo uses the five canonical triage label strings without overrides. See `docs/agents/triage-labels.md`.

### Domain docs

Domain documentation uses a single-context layout. See `docs/agents/domain.md`.
