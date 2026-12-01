#!/usr/bin/env bash
# Run only against the verified, freshly delegated proof cluster.
set -euo pipefail
source scripts/browser_routing_probe.sh

if [[ $# -ne 1 && $# -ne 4 ]]; then
  echo 'Usage: run_browser_argo_proof.sh PRIVATE_KUBECONFIG [PROFILE RELEASE_SELECTION TRUSTED_ROOT]' >&2
  exit 2
fi
kubeconfig=$1
[[ -f $kubeconfig && ! -L $kubeconfig ]]
tools=${PROFILE_TOOLS:-.local/profile-tools}
profile=${2:-profiles/browser-argo}
release_args=()
if [[ $# -eq 4 ]]; then release_args=(--selection "$3" --trusted-root "$4"); fi
consumer=edgeagent-browser-argo
system=$consumer-gitops-system
namespace=$consumer-apps
context=kind-$consumer-local
app=signed-browser-v010
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/profile"
cp -- "$profile"/{project,application,namespaces,delegation}.json "$scratch/profile/"
profile=$scratch/profile

kl() { timeout 30 "$tools/kubectl" --kubeconfig "$kubeconfig" --context "$context" "$@"; }
argo() { kl -n "$system" "$@"; }

server=$(kl config view --minify -o jsonpath='{.clusters[0].cluster.server}')
[[ $server =~ ^https://127[.]0[.]0[.]1:[0-9]+$ ]]
kl get nodes -o json | jq -e --arg cluster "$consumer-local" '
  ([.items[].metadata.name] | sort) == [$cluster + "-control-plane", $cluster + "-worker"]
  and all(.items[]; .status.nodeInfo.kubeletVersion == "v1.35.0")
' >/dev/null
kl get namespace "$namespace" -o json | jq -e --arg owner "$consumer" '
  .metadata.labels["k8s-infrastructure.io/consumer"] == $owner
  and .metadata.labels["pod-security.kubernetes.io/enforce"] == "restricted"
' >/dev/null
bash scripts/check_browser_argo.sh "${release_args[@]}" "$profile" "$scratch/desired.yaml" \
  "$scratch/releases.json" >&2
revision=$(jq -er '.revision' "$scratch/releases.json")

bash scripts/run_browser_kind_proof.sh seed "$kubeconfig" "$context" "$namespace" >&2
argo create -f "$profile/project.json" -f "$profile/application.json" >&2
jq --arg forbidden "$consumer-forbidden" '
  .metadata.name = "browser-forbidden-destination" | .spec.destination.namespace = $forbidden
' "$profile/application.json" | argo create -f - >&2
jq '
  .metadata.name = "browser-forbidden-namespace" | del(.spec.source.kustomize.patches)
' "$profile/application.json" | argo create -f - >&2

observe() {
  local name=$1 expression=$2
  for _ in {1..90}; do
    argo get application "$name" -o json > "$scratch/observation.json"
    if jq -e --arg rev "$revision" --arg ns "$namespace" "$expression" "$scratch/observation.json" >/dev/null; then
      return 0
    fi
    if jq -e 'any(.status.conditions[]?; .type == "ComparisonError"
      and (.message | contains("cannot list resource")))' "$scratch/observation.json" >/dev/null; then
      break
    fi
    sleep 2
  done
  jq -c '{sync:.status.sync, health:.status.health, conditions:.status.conditions,
          operation:.status.operationState.phase, message:.status.operationState.message,
          resourceMessages:[.status.operationState.syncResult.resources[]?.message]}' \
    "$scratch/observation.json" >&2
  printf 'Argo CD did not report the expected state for %s.\n' "$name" >&2
  return 1
}

observe "$app" '
  .status.sync.status == "OutOfSync" and .status.sync.revision == $rev
  and .operation == null and .status.operationState == null
'
existing=$(kl -n "$namespace" get deployment/browser-gateway deployment/browser-ui --ignore-not-found -o name)
[[ -z $existing ]]
observe browser-forbidden-destination '
  any(.status.conditions[]?; .type == "InvalidSpecError"
      and (.message | test("destination.*(not permitted|do not match)"; "i")))
'
observe browser-forbidden-namespace '.status.sync.revision == $rev'
# Retaining the source Namespace makes Kustomize name it after the destination.
namespace_identity() {
  kl get namespace "$namespace" -o jsonpath='{.metadata.uid}/{.metadata.resourceVersion}'
}
before_namespace=$(namespace_identity)
dry_run=$(jq -nc --arg rev "$revision" --arg ns "$namespace" '{
  operation:{sync:{revision:$rev, prune:false, dryRun:true,
    resources:[{group:"", kind:"Namespace", name:$ns}]}}
}')
argo patch application browser-forbidden-namespace --type merge -p "$dry_run" >&2
observe browser-forbidden-namespace '
  .operation == null
  and .status.operationState.phase == "Error"
  and .status.operationState.operation.sync.dryRun == true
  and .status.operationState.operation.sync.resources == [{kind:"Namespace", name:$ns}]
  and (.status.operationState.message | contains(
    "cluster level Namespace \"" + $ns + "\" can not be managed when in namespaced mode"))
'
[[ $(namespace_identity) == "$before_namespace" ]]
existing=$(kl get namespace edgeagent-browser-proof --ignore-not-found -o name)
[[ -z $existing ]]

# This explicit operation is the only write that requests reconciliation.
operation=$(jq -nc --arg rev "$revision" '{operation:{sync:{revision:$rev, prune:false}}}')
argo patch application "$app" --type merge -p "$operation" >&2
observe "$app" '
  .status.sync.status == "Synced" and .status.sync.revision == $rev and .status.health.status == "Healthy"
  and .status.operationState.phase == "Succeeded" and .status.operationState.syncResult.revision == $rev
  and (.status.operationState.operation.sync.prune // false) == false
'
kl -n "$namespace" get -f "$scratch/desired.yaml" -o json | jq -e --arg app "$app" '
  (.items | length) == 5
  and all(.items[]; (.metadata.annotations["argocd.argoproj.io/tracking-id"] // "") | startswith($app + ":"))
' >/dev/null
probe_browser "$kubeconfig" "$context" "$namespace" "$scratch/desired.yaml" \
  "$scratch/releases.json" > "$scratch/probes.json"

jq --arg app "$app" --arg revision "$revision" --arg namespace "$namespace" \
  --slurpfile releases "$scratch/releases.json" '
  . + {namespace:$namespace, argo:{application:$app, revision:$revision, before:"OutOfSync",
    operation:"manual", prune:false, sync:"Synced", health:"Healthy", trackedResources:5,
    refusedDestination:true, refusedClusterKind:"Namespace"},
    releaseSelection:($releases[0] | {profileTree, images, releaseTags, sourceRevisions})}
' "$scratch/probes.json"
