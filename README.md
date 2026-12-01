# edge-agent-gitops

## TL;DR

- Development and CI require Linux; see [host support](docs/decisions/0002-support-linux-development-hosts.md).
- This repository owns reviewed desired state and immutable release selection
  for EdgeAgent environments.
- It does not build EdgeAgent, provision clusters, install Argo CD, or contain
  credentials, kubeconfigs, provider state, or Secret values.
- The [browser routing proof](docs/development/browser-kind-proof.md) uses the
  signed Gateway and UI releases in a disposable Kubernetes profile.
- `make validate` runs the locked, offline repository checks on Linux.
- M09 will add one thin, rendered, policy-checked portable Kubernetes profile
  before any managed-cloud profile is claimed as supported.

## Responsibility

`edge-agent-gitops` is the consumer-owned continuous-delivery boundary for
[EdgeAgent](https://github.com/stanimirivanov/edge-agent). It will own:

- Argo CD Projects, root and child Applications;
- workload namespaces, policies, service accounts, and configuration;
- exact verified backend and UI image digests;
- consumer instances of messaging, database, object storage, and telemetry;
- workload identity and external secret references; and
- promotion, rollback, drift, rendering, policy, and acceptance evidence.

[`k8s-infrastructure`](https://github.com/stanimirivanov/k8s-infrastructure)
owns project-neutral clusters, access delivery, Argo CD installation, shared
substrate capabilities, provider controls, and substrate qualification.
[`edge-agent-ui`](https://github.com/stanimirivanov/edge-agent-ui) will own the
browser artifact. Neither repository transfers credentials or infrastructure
state into this one.

The binding boundary is documented in
[ADR-0001](docs/decisions/0001-own-edgeagent-consumer-desired-state.md) and the
[ownership and promotion contract](docs/architecture/ownership-and-promotion.md).

## Status

The browser proof covers the same-origin route and the signed-out Gateway
response. Portable deployment still requires supported dependency and runtime
contracts, reconciliation, and target-profile conformance.

## Planned layout

Directories are added only with exercised behavior:

```text
bootstrap/                 # consumer-owned AppProject and root Application
applications/              # independently reconciled dependency/workload apps
environments/
  local/                   # portable local profile
  managed-<provider>/      # one qualified managed profile at a time
profiles/browser-proof/    # disposable browser routing proof
policy/                    # release and rendered-resource policy
scripts/                   # small offline validation/orchestration helpers
tests/                     # deterministic harness and manifest tests
```

The browser proof renders with Kustomize via the pinned Kubernetes CLI.
See [ADR-0004](docs/decisions/0004-validate-browser-profile-offline.md).

## Development

Prerequisites:

- Python 3.13;
- [uv](https://docs.astral.sh/uv/) 0.12.18;
- [GitHub CLI](https://github.com/cli/cli/releases/tag/v2.106.0) 2.106.0 for
  offline attestation verification; and
- GNU Make for the convenience command surface.

Install and run all checks:

```text
uv sync --locked
bash scripts/install_profile_tools.sh .local/profile-tools
make validate
```

See the [contributor workflow](CONTRIBUTING.md),
[engineering standards](docs/development/engineering-standards.md), and
[milestones](docs/roadmap/milestones.md) before proposing desired state.

## UI release acceptance

Use the [UI release acceptance gate](docs/development/ui-release-acceptance.md)
to verify a selected UI digest and its deployment handoff before proposing
promotion. The offline regression suite uses the signed UI v0.1.0 release.

## Gateway release acceptance

Use the [Gateway release acceptance gate](docs/development/gateway-release-acceptance.md)
to verify the signed image, browser runtime, and both schema pins against the
authenticated UI handoff. The offline regression suite uses both v0.1.0 releases.

## License

See [LICENSE](LICENSE).
