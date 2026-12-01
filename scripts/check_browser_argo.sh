#!/usr/bin/env bash
# Verify the scoped Application and reproduce its exact pinned browser source offline.
set -euo pipefail

[[ $# -le 2 ]] || { echo 'Usage: check_browser_argo.sh [PROFILE [RENDER_OUTPUT]]' >&2; exit 2; }
tools=${PROFILE_TOOLS:-.local/profile-tools}
profile=${1:-profiles/browser-argo}
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

documents=("$profile/project.json" "$profile/application.json" "$profile/namespaces.json" "$profile/delegation.json")
"$tools/conftest" test --no-color --combine --policy policy/browser-argo.rego "${documents[@]}"
"$tools/kubeconform" -strict -summary -schema-location "$tools/schemas/{{.ResourceKind}}-argoproj-v1alpha1.json" "${documents[@]:0:2}"
"$tools/kubeconform" -strict -summary -kubernetes-version 1.35.0 \
  -schema-location "$tools/schemas/{{.ResourceKind}}{{.KindSuffix}}.json" "$profile/namespaces.json"
"$tools/gitleaks" dir --redact --no-banner "$profile"

application="$profile/application.json"
revision=$(jq -er '.spec.source.targetRevision' "$application")
namespace=$(jq -er '.spec.destination.namespace' "$application")
mkdir "$scratch/source"
git archive "$revision" profiles/browser-proof | tar -xf - -C "$scratch/source"
source="$scratch/source/profiles/browser-proof"
"$tools/kubectl" kustomize "$source" > "$scratch/accepted.yaml"
bash scripts/check_browser_profile.sh "$scratch/accepted.yaml"
"$tools/conftest" parse "$source/kustomization.yaml" | jq -e --slurpfile app "$application" '
  $app[0].spec.source.kustomize as $options
  | . + $options
' > "$scratch/kustomization.json"
mv "$scratch/kustomization.json" "$source/kustomization.yaml"
"$tools/kubectl" kustomize "$source" > "$scratch/rendered.yaml"
"$tools/conftest" parse "$scratch/accepted.yaml" | jq -S --arg ns "$namespace" '
  map(select(.kind != "Namespace") | .metadata.namespace = $ns)
  | sort_by(.kind, .metadata.name)
' > "$scratch/expected.json"
"$tools/conftest" parse "$scratch/rendered.yaml" | jq -S 'sort_by(.kind, .metadata.name)' > "$scratch/actual.json"
cmp "$scratch/expected.json" "$scratch/actual.json"
if [[ $# -eq 2 ]]; then cp "$scratch/rendered.yaml" "$2"; fi
