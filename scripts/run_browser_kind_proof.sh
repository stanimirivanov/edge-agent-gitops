#!/usr/bin/env bash
# Run only after verifying ownership and readiness through the substrate handoff.
set -euo pipefail
source scripts/browser_routing_probe.sh

mode=${1:-}
if ! [[ ( $# -eq 3 && $mode =~ ^(create|resume)$ ) ||
        ( $# -eq 4 && $mode == seed ) || ( $# -eq 5 && $mode == probe ) ]]; then
  printf '%s\n' 'Usage: run_browser_kind_proof.sh {create|resume} KUBECONFIG CONTEXT' \
    '       run_browser_kind_proof.sh seed KUBECONFIG CONTEXT NAMESPACE' \
    '       run_browser_kind_proof.sh probe KUBECONFIG CONTEXT NAMESPACE RENDER' >&2
  exit 2
fi
kubeconfig=$2
context=$3
[[ $context =~ ^kind-edgeagent-browser-[a-z0-9-]+-local$ ]]
[[ -f $kubeconfig && ! -L $kubeconfig ]]
tools=${PROFILE_TOOLS:-.local/profile-tools}
namespace=${4:-edgeagent-browser-proof}
if [[ $mode == seed || $mode == probe ]]; then
  consumer=${context#kind-}
  [[ $namespace == "${consumer%-local}-apps" ]]
fi
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
trap 'printf "Browser proof failed at line %s. Inspect the selected namespace before retrying.\n" "$LINENO" >&2' ERR

kubectl() {
  timeout 120 "$tools/kubectl" --kubeconfig "$kubeconfig" --context "$context" "$@"
}
browser() {
  kubectl --namespace "$namespace" "$@"
}

server=$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')
[[ $server =~ ^https://127[.]0[.]0[.]1:[0-9]+$ ]]
nodes=$(kubectl get nodes -o json)
cluster=${context#kind-}
jq -e --arg cluster "$cluster" '
  ([.items[].metadata.name] | sort) == [$cluster + "-control-plane", $cluster + "-worker"]
  and all(.items[]; .status.nodeInfo.kubeletVersion == "v1.35.0")
' <<<"$nodes" >/dev/null
existing=$(kubectl get namespace "$namespace" --ignore-not-found -o name)
if [[ $mode == create ]]; then
  [[ -z $existing ]]
else
  [[ $existing == "namespace/$namespace" ]]
fi

seed_settings() {
  umask 077
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc -days 1 \
    -subj '/CN=browser-proof.test' -addext 'subjectAltName=DNS:browser-proof.test' \
    -keyout "$scratch/tls.key" -out "$scratch/tls.crt" >/dev/null 2>&1
  {
    printf 'EDGEAGENT_GATEWAY_BROWSER_LOGIN_CLIENT_SECRET=%s\n' "$(openssl rand -hex 32)"
    printf 'EDGEAGENT_GATEWAY_BROWSER_INTROSPECTION_CLIENT_SECRET=%s\n' "$(openssl rand -hex 32)"
    printf '%s\n' \
      'EDGEAGENT_GATEWAY_BROWSER_RESEARCH_DATABASE_URL=postgresql://proof@127.0.0.1:6543/synthetic' \
      'EDGEAGENT_GATEWAY_BROWSER_MARKET_DATA_DATABASE_URL=postgresql://proof@127.0.0.1:6543/synthetic'
  } > "$scratch/settings.env"
  browser create secret tls browser-proof-tls --cert="$scratch/tls.crt" --key="$scratch/tls.key" >&2
  browser create secret generic browser-proof-settings --from-env-file="$scratch/settings.env" >&2
}

if [[ $mode == seed ]]; then
  seed_settings
  exit 0
fi
rendered=$scratch/rendered.yaml
if [[ $mode == probe ]]; then
  rendered=$5
else
  "$tools/kubectl" kustomize profiles/browser-proof > "$rendered"
  bash scripts/check_browser_profile.sh "$rendered" >&2
  if [[ $mode == create ]]; then
    kubectl create --field-manager=edgeagent-browser-proof -f "$rendered" >&2
    seed_settings
  else
    browser get secret browser-proof-tls -o name >/dev/null
    kubectl apply --server-side --field-manager=edgeagent-browser-proof -f "$rendered" >&2
  fi
fi
jq -e '{images:{gateway:.gateway.image,ui:.ui.image}}' tests/fixtures/browser-transition-v0.1.0.json \
  > "$scratch/releases.json"
probe_browser "$kubeconfig" "$context" "$namespace" "$rendered" "$scratch/releases.json"
