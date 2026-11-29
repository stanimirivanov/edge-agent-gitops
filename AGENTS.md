# EdgeAgent GitOps contributor instructions

## Agent skills

Use the installed `mattpocock/skills` as the workflow for planning, issue
preparation, test-driven development, and review.

### Issue tracker

Use GitHub Issues. Read the [tracker conventions](docs/agents/issue-tracker.md)
before creating or updating issues or linking pull requests.

### Triage labels

Use the [five triage labels](docs/agents/triage-labels.md) when triaging issues.

### Domain docs

Read the [domain documentation map](docs/agents/domain.md) before work that
changes terminology, domain behavior, or an architecture decision.

## Technical constraints

- Own declarative workload desired state, promotion, and rollback. Read the
  [ownership and promotion contract](docs/architecture/ownership-and-promotion.md)
  when changing an environment, artifact, or reconciliation boundary. Use one
  reconciler per resource and supported runtime contracts.
- Promote verified, immutable image digests and pin external inputs. Keep
  credentials, kubeconfigs, state, and secret payloads outside Git. Use
  workload identity and external secret references.
- Validate offline. Live operations require explicit authorization and a
  verified target. Follow the [external operations rules](CONTRIBUTING.md#external-operations)
  for live changes and recovery.
- Run `uv sync --locked` and `make validate`. Read the
  [GitOps engineering standards](docs/development/engineering-standards.md)
  for rendering, policy, and promotion evidence.
