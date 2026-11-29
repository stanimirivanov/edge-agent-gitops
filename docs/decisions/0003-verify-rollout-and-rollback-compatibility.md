# ADR-0003: Verify rollout and rollback compatibility

- Status: Accepted
- Date: 2026-11-29
- Milestone: M09 - Multi-cloud deployment profiles

## Context

[ADR-0001](0001-own-edgeagent-consumer-desired-state.md) establishes reviewed
desired state and immutable release selection. An in-progress rollout can serve
a previous UI against a new backend. A database can also advance to a state in
which the previously deployed image can no longer run safely.

## Decision

- Require each promoted image's machine-readable, source-owned deployment
  handoff and verify its binding to the selected image digest. Verify its runtime
  and migration requirements against the target profile.
- Record the backend and UI versions that can actually coexist in the proposed
  rollout, including previously loaded browser clients within the supported
  transition. Require compatibility evidence for those combinations and their
  pinned browser API contracts. When neither release order is safe, qualify an
  intermediate backend release that supports both contracts first.
- Recheck a rollback candidate against the backend and UI versions that would
  coexist and the current database state. Use the source-owned migration
  compatibility declaration and profile evidence. Where the old image cannot
  operate safely, prefer a forward fix. A data restore needs separate
  authorization and review of changes that could be lost.

## Consequences

Independent releases remain possible when supported by evidence. Final-state
checks alone cannot authorize a rollout. Prior acceptance alone cannot authorize
a rollback. Promotion evidence must retain the relevant digest, contract, and
profile bindings. This ADR defines the verification boundary for future rollout
tooling and workload promotion.

## Alternatives considered

- **Test only the final combination.** This takes less work and misses clients
  or workloads that are still running during the transition.
- **Treat reversing image selection as sufficient rollback.** This is simple
  and can start a binary that is incompatible with the state already migrated.
