# Qualify Keycloak sign-in and a synthetic Research read

## TL;DR

- The sign-in overlay uses the signed Gateway and UI `v0.1.0` images and
  the proxy and loopback listener from the [routing proof](browser-kind-proof.md).
- Chromium signs in through an isolated Keycloak realm, manually reads a
  published synthetic Research artifact, and confirms that local sign-out
  hides the outcome and ends access.
- `make browser-profile` validates both renders and their release evidence
  offline. Run the browser journey on a fresh, authorized kind target.

## Fixture and trust boundaries

The Gateway pod contains the pinned Keycloak fixture, PostgreSQL, and the
signed Audit Projector from the same backend release. These processes bind to
pod loopback. The app proxy and the Keycloak fixture have distinct HTTPS host
names mapped to the workstation's loopback port-forwards. Gateway trusts the
run's temporary CA, and Chromium trusts the pinned test certificate key.
The signed UI and Gateway communicate over the app origin.

The harness uses the [backend's packaged owner test][owner-test] from the
exact released source. It runs that test against privately provisioned
PostgreSQL and JetStream and captures its prepared synthetic profile while
the test is running. It transfers the schema state and regular MarketData
files into kind. The packaged owner commands check the retained Research
grant and MarketData review during the read. The browser test checks the
returned ranking against the seed outcome. The Keycloak realm generator is
also [source-owned][realm-fixture]. Login credentials, TLS keys, and fixture
snapshots belong to the run's private temporary directory and namespace.

## Run

Install the tools described in the [routing proof](browser-kind-proof.md) and
run `make validate`. Use a clean backend checkout at the released source
revision `1535181fe8f7698c41bf88688a2d056f0fb5b17e` and the UI workspace's
locked Playwright and Chromium. The backend fixture builds its own test
tools against the released lockfile. A warm Cargo build and worker image
cache keep the owner data within the seed artifact's validity window.

Use the provider's [isolated consumer procedure][provider] with
`isolated-argo-local` and a fresh `edgeagent-browser-<id>-local` target.
Verify exact ownership and readiness using the private kubeconfig before
authorizing the run. Set `backend`, `kubeconfig`, `context`, and
`playwright_module` to the verified checkout, the target-specific kubeconfig,
its context, and the absolute path to the installed `@playwright/test`
module. From this checkout:

```sh
bash scripts/run_browser_sign_in.sh create "$backend" "$kubeconfig" "$context" \
  "$playwright_module" > browser-sign-in-evidence.json
```

The runner applies the validated overlay to the dedicated proof namespace.
It starts the port-forwards only on the workstation's loopback and stops them
on exit. A failing command reports the stage without printing credentials,
callback URLs, or browser request bodies. Inspect container status on the
verified disposable target before using `resume`. Resume generates a fresh
synthetic snapshot and realm, then replaces the proof pod's ephemeral
state. Use the provider's separate approval and removal procedure to dispose
of the target after retaining the non-secret result.

## Recorded run

The [v0.1.0 result](evidence/browser-sign-in-v0.1.0.json) records the manifest
hash, observed image digests, Chromium version and response outcomes.
The successful retry waited for the Keycloak, Gateway and Audit Projector
loopback listeners before opening the browser forwards. This avoided a
closed upstream port terminating the forward during Keycloak startup.

The proof covers the exact signed release pair and the synthetic owner path.
Stable ingress, operational identity, managed dependencies, Argo CD
reconciliation, and database-aware rollout and rollback require separate
evidence.

[owner-test]: https://github.com/stanimirivanov/edge-agent/blob/1535181fe8f7698c41bf88688a2d056f0fb5b17e/services/research/tests/image_owner.rs
[realm-fixture]: https://github.com/stanimirivanov/edge-agent/blob/1535181fe8f7698c41bf88688a2d056f0fb5b17e/scripts/gateway_keycloak/fixture.py
[provider]: https://github.com/stanimirivanov/k8s-infrastructure/blob/70e0570314f133b5ac59a3b296b15d9f52de59a5/docs/isolated-local-consumers.md
