#!/usr/bin/env bash
# Verify one rendered browser profile without consulting a cluster or registry.
set -euo pipefail

tools=${PROFILE_TOOLS:-.local/profile-tools}
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

profile=browser-proof
sign_in=false
if [[ ${1:-} == --sign-in ]]; then
  profile=browser-sign-in
  sign_in=true
  shift
fi
printf '{"browser_sign_in":%s}\n' "$sign_in" > "$scratch/mode.json"

if [[ $# -eq 1 ]]; then
  rendered=$1
elif [[ $# -eq 0 ]]; then
  rendered="$scratch/rendered.yaml"
  "$tools/kubectl" kustomize "profiles/$profile" > "$rendered"
  "$tools/kubectl" kustomize "profiles/$profile" | cmp "$rendered" -
else
  printf '%s\n' 'Usage: check_browser_profile.sh [--sign-in] [rendered.yaml]' >&2
  exit 2
fi

uv run --locked python -m scripts.verify_gateway_release \
  --evidence-dir tests/fixtures/gateway-v0.1.0 --trusted-root tests/fixtures/sigstore-trusted-root.jsonl \
  --image ghcr.io/stanimirivanov/edge-agent-gateway@sha256:9fe46d66460cfd655b386cb4f17b7ee6ee99728821e5aeef98ff07b2a029d130 \
  --tag v0.1.0 --source-revision 1535181fe8f7698c41bf88688a2d056f0fb5b17e \
  --ui-evidence-dir tests/fixtures/ui-v0.1.0 \
  --ui-image ghcr.io/stanimirivanov/edge-agent-ui@sha256:bca80a686ad516a06707f3a4b28b04143b1360dbe7da2e2c0ac43b13f7aaab23 \
  --ui-tag v0.1.0 --ui-source-revision 395a07ef8d97fb4aa2f3950e1d2450544b42f2d3 > "$scratch/releases.json"

"$tools/kubeconform" -strict -summary -kubernetes-version 1.35.0 \
  -schema-location "$tools/schemas/{{.ResourceKind}}{{.KindSuffix}}.json" "$rendered"
"$tools/gitleaks" stdin --redact --no-banner < "$rendered"
"$tools/conftest" test --no-color --combine --policy policy/browser-proof.rego \
  --data "$scratch/releases.json" --data "$scratch/mode.json" "$rendered"
