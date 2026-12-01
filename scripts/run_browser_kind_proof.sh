#!/usr/bin/env bash
# Run only after verifying ownership and readiness through the substrate handoff.
set -euo pipefail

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
forward=
cleanup() {
  if [[ -n $forward ]]; then kill "$forward" 2>/dev/null || true; wait "$forward" || true; fi
  rm -rf -- "$scratch"
}
trap cleanup EXIT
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
  browser get secret browser-proof-tls -o jsonpath='{.data.tls\.crt}' | base64 --decode > "$scratch/tls.crt"
else
  "$tools/kubectl" kustomize profiles/browser-proof > "$rendered"
  bash scripts/check_browser_profile.sh "$rendered" >&2
  if [[ $mode == create ]]; then
    kubectl create --field-manager=edgeagent-browser-proof -f "$rendered" >&2
    seed_settings
  else
    browser get secret browser-proof-tls -o jsonpath='{.data.tls\.crt}' | base64 --decode > "$scratch/tls.crt"
    kubectl apply --server-side --field-manager=edgeagent-browser-proof -f "$rendered" >&2
  fi
fi
browser rollout status deployment/browser-ui --timeout=100s >&2
browser rollout status deployment/browser-gateway --timeout=100s >&2

timeout 120 "$tools/kubectl" --kubeconfig "$kubeconfig" --context "$context" --namespace "$namespace" \
  port-forward --address 127.0.0.1 service/browser-gateway :443 > "$scratch/forward.log" 2>&1 &
forward=$!
port=
for _ in {1..30}; do
  port=$(sed -n 's/^Forwarding from 127\.0\.0\.1:\([0-9][0-9]*\) -> .*/\1/p' "$scratch/forward.log")
  if [[ -n $port ]]; then break; fi
  kill -0 "$forward"
  sleep 0.3
done
[[ $port =~ ^[0-9]+$ ]]

fetch() {
  curl --noproxy '*' --silent --show-error --max-time 10 --cacert "$scratch/tls.crt" \
    --connect-to "browser-proof.test:443:127.0.0.1:$port" "https://browser-proof.test$1" \
    --output "$2" --dump-header "$3" --write-out '%{http_code}'
}
test "$(fetch /research "$scratch/ui.html" "$scratch/ui.headers")" = 200
grep -Fq '<title>EdgeAgent</title>' "$scratch/ui.html"
test "$(fetch /browser/v1/session "$scratch/session.json" "$scratch/session.headers")" = 401
jq -e '.status == "sign_in_required"' "$scratch/session.json" >/dev/null
grep -Eiq '^Content-Type:[[:space:]]*application/json' "$scratch/session.headers"
grep -Eiq '^Cache-Control:[[:space:]]*no-store[[:space:]]*$' "$scratch/session.headers"

ip=$(browser get pod -l app=browser-gateway -o jsonpath='{.items[0].status.podIP}')
[[ $ip =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]
browser exec deploy/browser-ui -- /bin/sh -eu -c '
  /bin/busybox nc -znw 3 "$1" 8443
  if /bin/busybox nc -znw 3 "$1" 8081; then
    echo "Gateway listener reached from the separate UI pod" >&2
    exit 1
  fi
' probe "$ip"

running=$(browser get pods -l 'app in (browser-gateway,browser-ui)' -o json)
jq -e '
  [.items[].status.containerStatuses[] |
    select(.name == "gateway" or .name == "ui") | {name, image, imageID}] | sort_by(.name)
' <<<"$running" > "$scratch/images.json"
jq -e 'map(.imageID | split("@")[-1]) == [
    "sha256:9fe46d66460cfd655b386cb4f17b7ee6ee99728821e5aeef98ff07b2a029d130",
    "sha256:bca80a686ad516a06707f3a4b28b04143b1360dbe7da2e2c0ac43b13f7aaab23"
]' "$scratch/images.json" >/dev/null

read -r render_digest _ < <(sha256sum "$rendered")
jq -n --arg context "$context" --arg revision "$render_digest" --slurpfile images "$scratch/images.json" '{
  kindContext: $context, renderedSha256: $revision, kubernetesVersion: "v1.35.0",
  runningImages: $images[0],
  sameOrigin: {research: 200, session: 401, response: "sign_in_required", cacheControl: "no-store"},
  separatePod: {proxyPortReachable: true, gatewayListenerReachable: false}
}'
