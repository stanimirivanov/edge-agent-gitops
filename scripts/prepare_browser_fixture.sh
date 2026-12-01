#!/usr/bin/env bash
# Run the pinned backend's existing owner journey against freshly owned fixtures.
set -euo pipefail

[[ $# -eq 2 ]] || { echo 'Usage: prepare_browser_fixture.sh BACKEND_CHECKOUT PRIVATE_OUTPUT' >&2; exit 2; }
backend=$(realpath "$1")
out=$(realpath "$2")
root=$(pwd)
[[ $(git -C "$backend" rev-parse HEAD) == 1535181fe8f7698c41bf88688a2d056f0fb5b17e ]]
[[ -z $(git -C "$backend" status --porcelain) && -d $out && $(stat -c %a "$out") == 700 ]]
umask 077
scratch=$(mktemp -d)
cleanup() {
  for fixture in nats pg; do
    if [[ -s $scratch/$fixture.cid ]]; then
      timeout 25 docker --context default rm -fv "$(cat "$scratch/$fixture.cid")" >/dev/null || true
    fi
  done
  rm -rf -- "$scratch"
}
trap cleanup EXIT
unset DOCKER_HOST
export DOCKER_CONTEXT=default
password=$(openssl rand -hex 24)
printf 'POSTGRES_USER=edgeagent\nPOSTGRES_DB=edgeagent\nPOSTGRES_PASSWORD=%s\n' "$password" > "$scratch/pg.env"
docker run -d --cidfile "$scratch/pg.cid" --env-file "$scratch/pg.env" -p 127.0.0.1::5432 \
  docker.io/library/postgres@sha256:1a0c23d53c1ad77468c8653fa6eed4f4105cfbef9e6f027bc1dfeb16949a8c29 >/dev/null
docker run -d --cidfile "$scratch/nats.cid" -p 127.0.0.1::4222 \
  docker.io/library/nats@sha256:4063edae0717ba5f7501bfde75f97fd9b57f5b93597b92c70b6a6fbbf6a74e06 -js >/dev/null
pg=$(cat "$scratch/pg.cid")
export EDGEAGENT_BROWSER_FIXTURE_POSTGRES="$pg" EDGEAGENT_BROWSER_FIXTURE_OUT="$out"
for _ in {1..30}; do
  if docker exec "$pg" pg_isready -h 127.0.0.1 -U edgeagent >/dev/null; then break; fi
  sleep 1
done
docker exec "$pg" pg_isready -h 127.0.0.1 -U edgeagent >/dev/null
pg_port=$(docker port "$pg" 5432)
nats_port=$(docker port "$(cat "$scratch/nats.cid")" 4222)
export EDGEAGENT_POSTGRES_URL="postgresql://edgeagent:$password@$pg_port/edgeagent"
export EDGEAGENT_NATS_URL="nats://$nats_port"
export EDGEAGENT_RESEARCH_IMAGE=ghcr.io/stanimirivanov/edge-agent-research@sha256:47d243bd51fac069766b059d5e505e0895f7cac8a6227cfd99135a55d774ccbd
export EDGEAGENT_GATEWAY_BROWSER_IMAGE_PROOF=ghcr.io/stanimirivanov/edge-agent-gateway@sha256:9fe46d66460cfd655b386cb4f17b7ee6ee99728821e5aeef98ff07b2a029d130
export EDGEAGENT_GATEWAY_PROOF_PYTHON="$root/scripts/export_browser_fixture.py"
export EDGEAGENT_GATEWAY_PROOF_PLAYWRIGHT=fixture-export
export TMPDIR=/tmp

cd "$backend"
timeout 900 python3 scripts/verify_research_processes.py \
  test --locked -p edgeagent-research --test image_owner -- \
  --ignored --exact packaged_owner_read_completes_and_foreign_evidence_fails_closed
test -s "$out/outcome.json"
