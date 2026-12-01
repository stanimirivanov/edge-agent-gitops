# Qualify scoped Argo CD browser sync

## TL;DR

- The GitOps AppProject allows one repository, one local destination and
  the three browser workload kinds. The Application pins a reviewed commit
  and requires explicit manual sync.
- The provider owns Argo CD installation. Consumer bootstrap owns the
  restricted namespaces and ephemeral TLS and settings Secrets.
- The disposable proof exercises live project refusals, manual sync, the
  signed-out HTTPS route and the Gateway loopback boundary.

## Validate offline

Install the tools from the [browser routing guide](browser-kind-proof.md).
The installer also extracts the Application and AppProject schemas from
the provider-pinned Argo CD API asset. Keep the Application's pinned
commit available in local Git history for the offline render.

```sh
make browser-argo
make validate
```

The check authenticates the pinned source's browser render against the
signed Gateway and UI handoffs. It then applies the Application's Kustomize
options to that Git commit and compares the resulting five workloads with
the accepted render, scoped to the delegated namespace. The source Namespace
belongs to the bootstrap boundary described in [ADR-0005][decision].

## Verify a second signed UI release

Keep the checked-in AppProject and baseline Application for the v0.1.0
regression. Prepare a separate copy of the profile for the candidate. Pin its
Application to a reviewed Git commit that changes only the UI image reference
in `profiles/browser-proof`. Use a [release selection][selection] for that
revision with the signed candidate UI evidence and the v0.1.0 Gateway
coordinates. Use an independently reviewed trust root for both releases.

```sh
bash scripts/check_browser_argo.sh \
  --selection "$selection" --trusted-root "$reviewed_root" "$candidate_profile"
```

The selection must match the Application pin and the exact render. The check
requires the v0.1.0 Gateway release, both baseline Browser API pins, and the
qualified runtimes. Run the separate [transition gate](browser-transition-gate.md)
when reviewing a promotion or rollback.

## Run in disposable kind

Use a fresh `edgeagent-browser-argo-local` cluster with the provider's
`isolated-argo-local` allocation and a dedicated private kubeconfig. Follow
the [provider delegation procedure][provider] at the approved provider
revision. From this checkout, record the absolute path to the
[delegation input](../../profiles/browser-argo/delegation.json). Run offline
validation before creating the two consumer-owned namespaces from
[namespaces.json](../../profiles/browser-argo/namespaces.json).

After the operator verifies and authorizes the named target, create the
bootstrap namespaces on that target, then install and observe the provider's
delegated Argo capability using that delegation input. From this checkout,
run the proof with the approved private kubeconfig:

```sh
bash scripts/run_browser_argo_proof.sh "$kubeconfig" > browser-argo-evidence.json
```

For a fresh, authorized candidate qualification, pass the same profile,
selection and root used offline:

```sh
bash scripts/run_browser_argo_proof.sh "$kubeconfig" \
  "$candidate_profile" "$selection" "$reviewed_root" > browser-argo-evidence.json
```

The runner scopes all Kubernetes operations to the dedicated context. It
creates the synthetic Secrets and applies the AppProject and Application as
the test operator. It checks that Argo CD observes the desired revision while
both workloads remain absent. It exercises an Application with a forbidden
destination, then dry-runs a cluster-scoped Namespace sync. Kustomize names
that Namespace after the destination. The proof checks the controller's
namespaced-mode refusal and verifies the bootstrap Namespace did not change.
The operator then submits an explicit sync request for the allowed Application.

The proof checks the controller's reported exact revision and the resource
tracking annotations. The [existing probe](browser-kind-proof.md) then uses
the proxy Service on one HTTPS origin and checks loopback isolation from the
separate UI pod. It verifies the full running image references against the
verified release selection and records the image, tag, and source bindings.

The [v0.1.0 qualification](evidence/browser-argo-v0.1.0.json) resumed on the
same disposable target after applying the provider's RBAC-aware discovery fix.
The retry verified the existing AppProject and Application specs and reused
the existing synthetic settings and unexpired TLS certificate. After a
comparison refresh, the controller observed the pinned revision without
deploying either workload. The retained result records the manual sync and
the signed-out HTTPS and loopback probes. Use the
[transition gate](browser-transition-gate.md) to review digest promotions and
rollbacks for this fixture.

Keep the qualification JSON and safe status diagnostics on failure.
Inspect the exact owned target before retrying. The provider's distinct
removal procedure governs disposal of the cluster and its fixture state.

[decision]: ../decisions/0005-scope-browser-reconciliation-to-one-namespace.md
[provider]: https://github.com/stanimirivanov/k8s-infrastructure/blob/0eeeacb908e4076f39275ec8b2bfc98123549db0/docs/delegated-argo.md
[selection]: ../../tests/fixtures/browser-transition-v0.1.0.json
