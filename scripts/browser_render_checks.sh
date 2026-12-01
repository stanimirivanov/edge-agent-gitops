# Shared checks for a render with authenticated release handoffs.

check_browser_render() {
  local rendered=$1 releases=$2 mode=$3
  "$tools/kubeconform" -strict -summary -kubernetes-version 1.35.0 \
    -schema-location "$tools/schemas/{{.ResourceKind}}{{.KindSuffix}}.json" "$rendered"
  "$tools/gitleaks" stdin --redact --no-banner < "$rendered"
  "$tools/conftest" test --no-color --combine --policy policy/browser-proof.rego \
    --data "$releases" --data "$mode" "$rendered"
}
