# Accept a UI release

## TL;DR

- Review the candidate image digest, release tag, source revision, and trust
  root independently of its deployment handoff.
- Run the gate on local release evidence. Success prints the authenticated
  handoff, including both Browser API schema pins.
- Promotion also requires profile compatibility, rollout, and rollback evidence.

## Prepare release evidence

Use the exact OCI manifest bytes stored by the registry. A reserialized
manifest has a different digest. Set `image`, `tag`, and `revision` from the
reviewed proposal. `image` must be a `ghcr.io/stanimirivanov/edge-agent-ui@sha256:…`
reference.

Retrieve the public evidence before the offline check. For example, with Skopeo
and GitHub CLI 2.106.0 installed:

```bash
set -euo pipefail
mkdir -p evidence
skopeo inspect --raw "docker://$image" > evidence/manifest.json
gh release download "$tag" --repo stanimirivanov/edge-agent-ui --dir evidence \
  --pattern deployment-handoff.json --pattern '*.sigstore.json'
```

Obtain the trusted root separately through the approved Sigstore trust source.
For qualification, `gh attestation trusted-root` obtains the root through TUF.
Review and retain the root alongside the independently selected promotion
inputs. The candidate evidence directory supplies the handoff and bundles.

## Run offline

```sh
uv run --locked python -m scripts.verify_ui_release \
  --evidence-dir evidence --trusted-root "$reviewed_root" \
  --image "$image" --tag "$tag" --source-revision "$revision"
```

The gate hashes the raw manifest and checks the named image, tag, source
revision, and both Browser API pin identities. GitHub CLI verifies the image
signature and the provenance, CycloneDX SBOM, and handoff attestations for the
same manifest. The trust policy binds all four to the UI release workflow, the
reviewed source commit and tag, and a GitHub-hosted runner. The gate checks the
handoff against the verified predicate before printing it. Failure returns a
nonzero status and leaves stdout empty. See the [GitHub CLI attestation
verification manual](https://cli.github.com/manual/gh_attestation_verify).

Retain the selected digest, authenticated handoff, and verification inputs for
review. Check both pins against the Gateway versions that can coexist at
rollout and rollback, and verify the target profile can satisfy the runtime
requirements. Follow [ADR-0003](../decisions/0003-verify-rollout-and-rollback-compatibility.md).

## Regression fixture

`make test` replays the [signed UI v0.1.0 release](https://github.com/stanimirivanov/edge-agent-ui/releases/tag/v0.1.0)
from local evidence in `tests/fixtures/ui-v0.1.0`. The fixture retains the
release's four signature bundles, the deployment handoff asset, and its raw
manifest. `tests/fixtures/sigstore-trusted-root.jsonl` is the Sigstore trust root
snapshot obtained independently with GitHub CLI 2.106.0 for that replay. Use
current reviewed trust material for new promotion proposals.
