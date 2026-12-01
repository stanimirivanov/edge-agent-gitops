#!/usr/bin/env bash
# Fetch reviewed Linux amd64 validation inputs. The validation gate itself is offline.
set -euo pipefail

destination=${1:?Pass a directory for the validation tools}
mkdir -p "$destination/schemas"
staging=$(mktemp -d)
trap 'rm -rf -- "$staging"' EXIT

fetch() {
  curl --fail --silent --show-error --location --retry 3 --max-time 90 "$1" --output "$3"
  printf '%s  %s\n' "$2" "$3" | sha256sum --check
}

binary() {
  fetch "$1" "$2" "$staging/tool.tar.gz"
  tar -xOzf "$staging/tool.tar.gz" "$3" > "$staging/$3"
  install -m 755 "$staging/$3" "$destination/$3"
}

fetch https://dl.k8s.io/release/v1.35.0/bin/linux/amd64/kubectl \
  a2e984a18a0c063279d692533031c1eff93a262afcc0afdc517375432d060989 "$staging/kubectl"
install -m 755 "$staging/kubectl" "$destination/kubectl"
binary https://github.com/yannh/kubeconform/releases/download/v0.8.0/kubeconform-linux-amd64.tar.gz \
  9bc2bffbf71f261128533edaf912153948b7ff238f9a531ae6d34466ec287883 kubeconform
binary https://github.com/open-policy-agent/conftest/releases/download/v0.71.1/conftest_0.71.1_Linux_x86_64.tar.gz \
  c3f6b2a753bd56e377a1e51a95ae3e057f926f2e9139f7d5b5dfbbaf810f7985 conftest
binary https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
  551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb gitleaks

origin=https://raw.githubusercontent.com/yannh/kubernetes-json-schema/e62c03bd5a52fd34ff6ac28d083e2a300e0ae7c1/v1.35.0-standalone-strict
while read -r hash file; do
  fetch "$origin/$file.json" "$hash" "$staging/$file.json"
  case $file in
    deployment-apps-v1) target=$file ;;
    *) target=$file-v1 ;;
  esac
  install -m 644 "$staging/$file.json" "$destination/schemas/$target.json"
done <<'SCHEMAS'
46dc7cc4bec2c9a62400491e2b8057635afbfa6838999c518f7bea5c621a989b deployment-apps-v1
67995b5af5be6b179c6ce8833864282e901f1ba0f604d97a67e57f1d93db2deb service
99301bb4ecb85094c9708ee076b5bdcc23465a1352dd0f1d9189e39d2fbeeac3 namespace
14bf6e296c189e0414464c734c384a53dd2e0aae12589b030340f6079e7473b4 configmap
SCHEMAS

# Same API asset and digest as the provider's pinned Argo CD 3.5.2 selection.
fetch https://raw.githubusercontent.com/argoproj/argo-cd/v3.5.2/manifests/install.yaml \
  9a87f2b3e14c278f12501eb0ef5c3955b27cf05370ca425381c6a908cf85a5c5 "$staging/argocd.yaml"
"$destination/conftest" parse "$staging/argocd.yaml" > "$staging/argocd.json"
for kind in Application AppProject; do
  jq -e --arg kind "$kind" '
    [ .[] | select(.kind == "CustomResourceDefinition" and .spec.group == "argoproj.io"
      and .spec.names.kind == $kind) | .spec.versions[]
      | select(.name == "v1alpha1" and .served) | .schema.openAPIV3Schema ]
    | if length == 1 then .[0] else error("Expected one served Argo CD schema") end
  ' "$staging/argocd.json" > "$destination/schemas/${kind,,}-argoproj-v1alpha1.json"
done
