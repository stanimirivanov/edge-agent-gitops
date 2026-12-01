# ADR-0004: Validate the browser profile offline

- Status: Accepted
- Date: 2026-12-01
- Milestone: M09 - Multi-cloud deployment profiles

## Context

The first Kubernetes manifests qualify a single browser release pair.
[ADR-0003](0003-verify-rollout-and-rollback-compatibility.md) requires verified
artifact selection and target-profile evidence. The [Gateway loopback
decision][gateway-loopback] places a same-origin proxy in the Gateway pod.

## Decision

Render the disposable proof with the Kustomize shipped by the pinned
Kubernetes CLI. Capture the proxy configuration in a generated ConfigMap so
its digest changes the pod template. Validate the render with local
Kubeconform schemas, Conftest policy supplied with the authenticated release
handoffs, and redacted Gitleaks scanning. Pin each validator and selected
schema by checksum. Run the same offline gates in CI and locally.

The live proof uses a disposable provider target and a private test
certificate. The proxy Service is reachable from the workstation through a
loopback port-forward. The untrusted browser sees one HTTPS origin. The
session listener stays within the Gateway pod network namespace.

## Alternatives considered

A chart adds values and templating before this profile needs variants. A
cluster-side dry run would require live access for routine validation. The
checked-in Kustomize resources and local tooling keep the proof reviewable
and reproducible.

## Consequences

The offline policy checks the selected images and explicit workload
constraints. The kind run tests the rendered routes, TLS, and the listener's
pod boundary using the real images. A supported deployment requires its own
ingress, identity, dependency, and rollback qualification.

[gateway-loopback]: https://github.com/stanimirivanov/edge-agent/blob/1535181fe8f7698c41bf88688a2d056f0fb5b17e/docs/decisions/0140-keep-the-gateway-browser-listener-on-pod-loopback.md
