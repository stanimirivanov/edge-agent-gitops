# Run the shared routing probes with release references supplied by the proof runner.
probe_browser() (
  kubeconfig=$1
  context=$2
  namespace=$3
  rendered=$4
  releases=$5
  scratch=$(mktemp -d)
  forward=
  cleanup_probe() {
    if [[ -n $forward ]]; then kill "$forward" 2>/dev/null || true; wait "$forward" || true; fi
    rm -rf -- "$scratch"
  }
  trap cleanup_probe EXIT
  trap 'printf "Browser proof failed at line %s. Inspect the selected namespace before retrying.\n" "$LINENO" >&2' ERR

  browser() {
    timeout 120 "$tools/kubectl" --kubeconfig "$kubeconfig" --context "$context" --namespace "$namespace" "$@"
  }

  browser get secret browser-proof-tls -o jsonpath='{.data.tls\.crt}' | base64 --decode > "$scratch/tls.crt"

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

  browser get pods -l 'app in (browser-gateway,browser-ui)' -o json \
    | jq -e --slurpfile release "$releases" -f scripts/check_browser_images.jq > "$scratch/images.json"

  read -r render_digest _ < <(sha256sum "$rendered")
  jq -n --arg context "$context" --arg revision "$render_digest" --slurpfile images "$scratch/images.json" '{
    kindContext: $context, renderedSha256: $revision, kubernetesVersion: "v1.35.0",
    runningImages: $images[0],
    sameOrigin: {research: 200, session: 401, response: "sign_in_required", cacheControl: "no-store"},
    separatePod: {proxyPortReachable: true, gatewayListenerReachable: false}
  }'
)
