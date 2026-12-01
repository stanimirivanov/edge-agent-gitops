# ADR-0005: Scope browser reconciliation to one namespace

- Status: Accepted
- Date: 2026-12-01
- Milestone: M09 - Multi-cloud deployment profiles

## Context

The [routing proof](../development/browser-kind-proof.md) qualifies the
signed browser pair on disposable Kubernetes. The next qualification
covers reconciliation from reviewed Git under the provider's delegated
Argo CD controller.

## Decision

The consumer bootstraps the restricted workload namespace and supplies
synthetic TLS and settings Secrets outside Git. The provider owns Argo CD
installation and controller delegation. One GitOps-owned AppProject allows
the GitOps repository, the local API server, and the one delegated workload
namespace. It accepts Deployments, Services and ConfigMaps and denies
cluster-scoped resources.

The Application pins a full Git commit. Its inline Kustomize patch removes
the source Namespace before reconciliation. The bootstrap process keeps
namespace ownership. A dedicated operator explicitly requests sync of the
pinned revision with prune disabled. The Application has no cascading
deletion finalizer. Shared resource detection stops overlapping ownership.

## Alternatives considered

Giving the Application namespace creation or pruning authority would mix
bootstrap and workload lifecycle. A floating target revision would make
the deployed digest pair depend on branch state at sync time.

## Consequences

Proof evidence binds the exact Git revision, render, controller operation,
signed images and browser probes. The project is scoped to the disposable
routing fixture. A later promotion must qualify steady-state ingress,
dependencies and rollback for its target profile.
