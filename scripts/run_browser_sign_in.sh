#!/usr/bin/env bash
# Requires the provider's healthy ownership handoff for a fresh disposable target.
set -euo pipefail

[[ $# -eq 5 && $1 =~ ^(create|resume)$ ]] || {
  echo 'Usage: run_browser_sign_in.sh {create|resume} BACKEND KUBECONFIG CONTEXT PLAYWRIGHT_MODULE' >&2
  exit 2
}
mode=$1
backend=$(realpath "$2")
kubeconfig=$3
context=$4
playwright=$5
[[ $context =~ ^kind-edgeagent-browser-[a-z0-9-]+-local$ ]]
[[ -f $kubeconfig && ! -L $kubeconfig ]]
tools=${PROFILE_TOOLS:-.local/profile-tools}
umask 077
scratch=$(mktemp -d)
forward=
trap 'if [[ -n $forward ]]; then kill "$forward" 2>/dev/null || true; wait "$forward" || true; fi; rm -rf -- "$scratch"' EXIT
trap 'printf "Sign-in proof stopped at line %s. Inspect the disposable workload before retrying.\n" "$LINENO" >&2' ERR

kube=("$tools/kubectl" --kubeconfig "$kubeconfig" --context "$context")
kl() { timeout 120 "${kube[@]}" "$@"; }
ns() { kl --namespace edgeagent-browser-proof "$@"; }

[[ $(kl config view --minify -o jsonpath='{.clusters[0].cluster.server}') =~ ^https://127[.]0[.]0[.]1:[0-9]+$ ]]
cluster=${context#kind-}
kl get nodes -o json | jq -e --arg cluster "$cluster" '
  ([.items[].metadata.name] | sort) == [$cluster + "-control-plane", $cluster + "-worker"]
  and all(.items[]; .status.nodeInfo.kubeletVersion == "v1.35.0")
' >/dev/null
existing=$(kl get namespace edgeagent-browser-proof --ignore-not-found -o json)
if [[ $mode == create ]]; then
  [[ -z $existing ]]
else
  jq -e '.metadata.labels["edgeagent.io/browser-proof"] == "sign-in"' <<<"$existing" >/dev/null
fi

"$tools/kubectl" kustomize profiles/browser-sign-in > "$scratch/rendered.yaml"
bash scripts/check_browser_profile.sh --sign-in "$scratch/rendered.yaml" >&2
openssl req -new -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc -days 1 \
  -subj '/CN=EdgeAgent disposable browser proof CA' -addext 'basicConstraints=critical,CA:TRUE' \
  -keyout "$scratch/ca.key" -out "$scratch/ca.crt" >/dev/null 2>&1
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc \
  -subj '/CN=browser-proof.test' -keyout "$scratch/tls.key" -out "$scratch/tls.csr" >/dev/null 2>&1
printf '%s\n' 'subjectAltName=DNS:browser-proof.test,DNS:keycloak-proof.test' 'extendedKeyUsage=serverAuth' > "$scratch/extensions"
openssl x509 -req -in "$scratch/tls.csr" -CA "$scratch/ca.crt" -CAkey "$scratch/ca.key" \
  -days 1 -extfile "$scratch/extensions" -out "$scratch/tls.crt" >/dev/null 2>&1

bash scripts/prepare_browser_fixture.sh "$backend" "$scratch" >&2
python3 scripts/prepare_browser_realm.py "$backend" "$scratch"
kl apply --server-side --field-manager=edgeagent-browser-sign-in -f "$scratch/rendered.yaml" >&2
secret() {
  ns create secret "$@" --dry-run=client -o yaml |
    ns apply --server-side --field-manager=edgeagent-browser-sign-in -f - >&2
}
secret tls browser-proof-tls --cert="$scratch/tls.crt" --key="$scratch/tls.key"
secret generic browser-proof-realm --from-file=realm.json="$scratch/realm.json"
secret generic browser-proof-retained --from-file=owner.sql.gz="$scratch/owner.sql.gz" --from-file=market.tgz="$scratch/market.tgz"
secret generic browser-proof-ca --from-file=ca.crt="$scratch/ca.crt"
secret generic browser-proof-settings --from-env-file="$scratch/settings.env"
if [[ $mode == resume ]]; then
  ns rollout restart --field-manager=edgeagent-browser-sign-in deploy/browser-gateway >&2
fi

ns rollout status deploy/browser-gateway --timeout=90s >&2
ready=false
for _ in {1..55}; do
  # Probing a closed target port can terminate kubectl port-forward.
  if timeout 4 "${kube[@]}" -n edgeagent-browser-proof exec deploy/browser-gateway -c proxy -- \
    /bin/sh -ec 'for port in 8081 9443 19090; do /bin/busybox nc -znw 1 127.0.0.1 "$port"; done' \
    >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 1
done
if [[ $ready != true ]]; then
  echo 'The disposable pod listeners did not become ready in time.' >&2
  exit 1
fi
timeout 110 "${kube[@]}" -n edgeagent-browser-proof \
  port-forward --address 127.0.0.1 deployment/browser-gateway :8443 :9443 > "$scratch/forward.log" 2>&1 &
forward=$!
port() { sed -n "s/^Forwarding from 127\\.0\\.0\\.1:\\([0-9]*\\) -> $1$/\\1/p" "$scratch/forward.log"; }
for _ in {1..30}; do
  browser_port=$(port 8443)
  keycloak_port=$(port 9443)
  if [[ -n $browser_port && -n $keycloak_port ]]; then break; fi
  kill -0 "$forward"
  sleep 0.2
done
[[ $browser_port =~ ^[0-9]+$ && $keycloak_port =~ ^[0-9]+$ ]]
curl --noproxy '*' -fsS --max-time 8 --cacert "$scratch/ca.crt" \
  --connect-to "keycloak-proof.test:9443:127.0.0.1:$keycloak_port" \
  https://keycloak-proof.test:9443/realms/gateway-631/.well-known/openid-configuration \
  > "$scratch/discovery.json"
jq -e '.issuer == "https://keycloak-proof.test:9443/realms/gateway-631"' "$scratch/discovery.json" >/dev/null || {
  echo 'The isolated Keycloak issuer did not become ready in time.' >&2
  exit 1
}
timeout 65 node scripts/browser_sign_in.mjs "$playwright" "$scratch/browser.json" "$browser_port" "$keycloak_port" > "$scratch/results.json"

ns get pods -l 'app in (browser-gateway,browser-ui)' -o json | jq -e '
  [.items[].status.containerStatuses[] | {name, imageID}] | sort_by(.name)
' > "$scratch/images.json"
jq -e '
   any(.[]; .name == "gateway" and (.imageID | endswith("9fe46d66460cfd655b386cb4f17b7ee6ee99728821e5aeef98ff07b2a029d130")))
   and any(.[]; .name == "ui" and (.imageID | endswith("bca80a686ad516a06707f3a4b28b04143b1360dbe7da2e2c0ac43b13f7aaab23")))
' "$scratch/images.json" >/dev/null
read -r digest _ < <(sha256sum "$scratch/rendered.yaml")
jq --arg context "$context" --arg digest "$digest" --slurpfile images "$scratch/images.json" \
  '. + {kindContext: $context, renderedSha256: $digest, kubernetesVersion: "v1.35.0", runningImages: $images[0]}' \
  "$scratch/results.json"
