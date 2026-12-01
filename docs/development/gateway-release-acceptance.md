# Accept a Gateway browser release

## TL;DR

- Review the Gateway and UI image digests, release tags, source revisions, and
  Sigstore trust root independently of the deployment handoffs.
- Verify the signed release pair offline. The gate checks the Gateway browser
  runtime, the proxy route, and both Browser API version and digest pins.
- Use this evidence for one Gateway and UI pair. Promotion also requires the
  target profile and coexistence and rollback checks in [ADR-0003][rollout].

## Prepare release evidence

Set `gateway_image` to the reviewed
`ghcr.io/stanimirivanov/edge-agent-gateway@sha256:…` reference. Obtain the raw
manifest and the Sigstore bundles attached to that digest. The following
example uses Docker Buildx, jq, and [Cosign 3.1.3][cosign]:

```bash
set -euo pipefail
mkdir -p gateway-evidence
docker buildx imagetools inspect --raw "$gateway_image" > gateway-evidence/manifest.json
cosign download signature "$gateway_image" > gateway-evidence/bundles.jsonl

extract_bundle() {
  jq -ecs --arg type "$2" '
    map(select((.dsseEnvelope.payload | @base64d | fromjson).predicateType == $type))
    | if length == 1 then .[0] else error("Expected one " + $type + " bundle") end
  ' gateway-evidence/bundles.jsonl > "gateway-evidence/$1.sigstore.json"
}

extract_bundle image https://sigstore.dev/cosign/sign/v1
extract_bundle provenance https://slsa.dev/provenance/v1
extract_bundle sbom https://cyclonedx.org/bom
extract_bundle deployment-handoff \
  https://github.com/stanimirivanov/edge-agent/attestations/gateway-deployment-handoff/v1
```

Keep the original manifest bytes for verification. The gate reads the Gateway
handoff from the authenticated predicate. Collect the UI evidence and reviewed
Sigstore root using the [UI release acceptance procedure](ui-release-acceptance.md).

## Run offline

Pass the independently reviewed coordinates for both releases:

```bash
uv run --locked python -m scripts.verify_gateway_release \
  --evidence-dir gateway-evidence --trusted-root "$reviewed_root" \
  --image "$gateway_image" --tag "$gateway_tag" --source-revision "$gateway_revision" \
  --ui-evidence-dir ui-evidence --ui-image "$ui_image" --ui-tag "$ui_tag" \
  --ui-source-revision "$ui_revision"
```

The gate hashes each OCI manifest and verifies both sets of signatures and
attestations with GitHub CLI 2.106.0. It restricts signers to each source
repository's tagged release workflow, reviewed revision, and GitHub-hosted
runners. The Gateway handoff is tied to that digest and to the named image.

The authenticated Gateway runtime must match the [reviewed browser-session
policy](../../policy/gateway-browser-runtime-v1.json), which records the
[requirements from the Gateway v0.1.0 source][gateway-runtime]. Review any
runtime change alongside the policy and the target profile. The UI route
must cover the Gateway proxy prefix. Both handoffs must agree on the exact
Research Outcome and Browser Session schema versions and SHA-256 digests.

Success prints the two authenticated handoffs. A mismatch or missing evidence
returns a nonzero status and leaves stdout empty. Retain the output, selected
image references, and reviewed trust inputs with the promotion proposal.

## Regression fixture

`make test` verifies the [Gateway v0.1.0 release][gateway-release] and the signed
UI v0.1.0 release using retained manifests and bundles. The shared Sigstore
root snapshot is suitable for replaying those fixtures. Review current trust
material for new promotion proposals.

[rollout]: ../decisions/0003-verify-rollout-and-rollback-compatibility.md
[cosign]: https://github.com/sigstore/cosign/releases/tag/v3.1.3
[gateway-runtime]: https://github.com/stanimirivanov/edge-agent/blob/1535181fe8f7698c41bf88688a2d056f0fb5b17e/deploy/gateway-browser.toml
[gateway-release]: https://github.com/stanimirivanov/edge-agent/actions/runs/46724495856/job/142932876878
