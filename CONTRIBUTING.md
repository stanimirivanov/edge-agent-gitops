# Contributing to edge-agent-gitops

## TL;DR

- Use the installed `mattpocock/skills` through [AGENTS.md](AGENTS.md) for planning,
  ticketing, test-driven development, and review.
- Keep rendering and validation offline. Live operations require an exact target
  and explicit authorization.
- Run `make validate` and record the outcome of applicable checks.
- Use the exact EdgeAgent milestone titles.

## Policy language and sources of truth

- **MUST** and **MUST NOT** identify requirements. A deviation requires an
  explicit reviewer-approved exception.
- **SHOULD** and **SHOULD NOT** identify strong defaults. A deviation records
  its reason and trade-off.
- **MAY** identifies an optional choice.

Lowercase guidance does not create hidden normative requirements.

| Concern | Canonical source |
| --- | --- |
| Contributor workflow | [Agent skills](AGENTS.md#agent-skills) |
| Technical and operational requirements | This document |
| Repository ownership and artifact flow | [Ownership and promotion](docs/architecture/ownership-and-promotion.md) |
| GitOps engineering rules | [Engineering standards](docs/development/engineering-standards.md) |
| Durable decisions | [Architecture decisions](docs/decisions/README.md) |
| Planned outcomes | [Milestones](docs/roadmap/milestones.md) |
| Product semantics and releases | [`edge-agent`](https://github.com/stanimirivanov/edge-agent) |
| Substrate capability and lifecycle | [`k8s-infrastructure`](https://github.com/stanimirivanov/k8s-infrastructure) |

The narrower source governs its stated concern. Accepted ADRs remain binding
until superseded. Contributors MUST surface an unresolved conflict instead of
silently choosing one source.

## Before starting

Read the [ownership and promotion contract](docs/architecture/ownership-and-promotion.md)
for work affecting an environment, release, or reconciler. Preserve unrelated
changes. For live work, identify the affected environments, artifact digests,
identities, state, cost, rollout, and rollback before requesting authorization.

An ADR is required for a durable change to repository ownership, promotion,
secret handling, deployment topology, environment compatibility, foundational
tooling, or reconciliation authority.

## Ambiguity and escalation

A documented assumption is allowed only when it is local, reversible,
inexpensive, within scope, and does not change external state, security,
compatibility, cost, ownership, or acceptance.

Stop and request a decision when missing information can materially change:

- the target cluster, cloud account, region, namespace, or environment;
- resource ownership, replacement, deletion, state, or persistent data;
- credentials, identity, network exposure, policy, or authorization;
- billable resources or provider selection;
- artifact compatibility, release promotion, rollback, or migration; or
- the boundary between application, UI, GitOps, and substrate repositories.

## Issue timing and structure

Use the [GitHub tracker conventions](docs/agents/issue-tracker.md) for ticketing.
Include the exact milestone and the affected environments, evidence, and
operational constraints relevant to the issue.

## External operations

Validation and rendering are offline and non-mutating. A live sync, bootstrap,
secret operation, registry write, provider action, or cluster mutation requires
explicit authorization and MUST:

- name and verify the exact repository revision, environment, cluster context,
  namespace, and intended resource owner;
- use a dedicated kubeconfig and bounded timeout;
- avoid credentials in arguments, logs, generated manifests, or Git;
- preserve non-secret diagnostic evidence for partial failure; and
- define a safe retry or rollback before execution.

Deletion, pruning, state migration, namespace replacement, credential rotation,
and persistent-data changes require separate explicit review. A Git merge is
not implicit authorization to perform a manual cluster mutation.

## Verification and constrained environments

Run:

```text
uv sync --locked
bash scripts/install_profile_tools.sh .local/profile-tools
make validate
```

`make validate` runs formatting, linting, type checking, repository tests,
and local documentation-link validation. It also checks the browser proof's
deterministic render, Kubernetes schemas, policy, secrets and signed releases.
The installation step fetches checksum-pinned inputs before offline validation.

When a required check cannot run, report it as **not run**, including the exact
command, blocker, safe attempts, evidence that did run, residual risk, and where
the missing check must run. Never weaken a check or report an unexecuted check
as passed. A failing check remains **failed**, even if unrelated.

## Documentation and review

Long architecture, security, operational, migration, and end-to-end documents
MUST include a `## TL;DR` near the start. Public configuration, failure
semantics, rollout, rollback, and troubleshooting change with behavior.

A pull request states its issue and milestone, outcome, exclusions,
assumptions, identity and state effects, security and cost effects, verification,
rollout, recovery, rollback, external authorization, and limitations.

Reviewers verify:

- one repository and one reconciler own every resource;
- every deployed artifact and external input is immutable and verified;
- secrets, state, kubeconfigs, plans, credentials, and machine paths are absent;
- destination, namespace, resource-kind, network, and identity permissions are
  least privilege;
- important rejection and recovery behavior is tested; and
- documentation and validation agree with the rendered desired state.
