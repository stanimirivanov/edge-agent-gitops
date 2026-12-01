# Qualify the browser routes in disposable kind

## TL;DR

- `make browser-profile` verifies the exact signed release pair and validates
  the rendered proof offline.
- Use a fresh, authorized isolated kind target. The test uses an ephemeral
  certificate and synthetic configuration for the signed-out path.
- The same HTTPS origin serves the UI and Gateway API. A peer pod can reach
  the proxy but cannot reach the Gateway browser listener directly.

## Validate offline

Install the tools once before validation. Checksum verification covers
kubectl 1.35.0, Kubeconform 0.8.0, Conftest 0.71.1, Gitleaks 8.30.1, and the
four Kubernetes 1.35.0 schemas used by the profile.

```sh
uv sync --locked
bash scripts/install_profile_tools.sh .local/profile-tools
make validate
```

[Gateway release acceptance](gateway-release-acceptance.md) supplies the
authenticated handoffs for the policy check. The profile uses only ClusterIP
Services. A named proxy port receives HTTPS and routes UI requests to
`browser-ui:8080` and Browser API requests to `127.0.0.1:8081` in the same
pod. The proxy forwards the original request URI and separate Set-Cookie
headers, with caching and access logs disabled for the browser routes.

## Run in kind

Use the provider's [isolated local consumer procedure][provider] to preview,
create, and verify a fresh `edgeagent-browser-<id>-local` target. Use the
`isolated-argo-local` allocation for this proof. It provides control-plane
headroom and creation of that base profile leaves Argo CD uninstalled. Keep
the dedicated kubeconfig and provider ownership record private. Confirm
provider health with the exact context and namespace before applying.

From the GitOps checkout, set `kubeconfig` to the verified private path and
`context` to its exact `kind-edgeagent-browser-<id>-local` context. After
authorization for that target:

```sh
bash scripts/run_browser_kind_proof.sh create "$kubeconfig" "$context" > browser-proof.json
```

The runner validates the candidate before creating the dedicated namespace
and synthetic runtime settings. It opens a loopback-only port-forward to
the proxy Service and verifies HTTPS with the generated certificate. A
successful result records the manifest hash, observed image digests, HTTP
results and a separate-pod TCP control. The runner removes its temporary
private files and stops the port-forward.

On failure, inspect pod status and the static startup diagnostics in the
proof namespace. After re-verifying the exact owned target, use the same
command with `resume` to apply the corrected profile to the same test
namespace while reusing its test certificate and settings. Apply conflicts
stop the retry. Provider-owned cluster removal follows the provider's
separate preview and authorization procedure.

## Recorded run

The [v0.1.0 result](evidence/browser-kind-v0.1.0.json) records the exact
render SHA-256, provider revision and running image manifests. The first
base allocation refused the system pod requests. After owner-checked
removal, the larger disposable allocation passed provider readiness.
The runner completed the final render after correcting the invented
Research audience to the Gateway's required evidence identifier format.
Provider-owned removal verified that the disposable nodes and kubeconfig
were gone.

## Evidence scope

The profile qualifies loopback isolation and the signed-out route. The
[sign-in overlay](browser-sign-in-proof.md) covers Keycloak and authorized
synthetic reads. The [Argo CD proof](browser-argo-proof.md) verifies
manual reconciliation of the routing workload. Stable ingress, network policy, and database compatibility
require separate qualification.

[provider]: https://github.com/stanimirivanov/k8s-infrastructure/blob/70e0570314f133b5ac59a3b296b15d9f52de59a5/docs/isolated-local-consumers.md
