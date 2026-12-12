#!/usr/bin/env bash
# Deploy one kustomize overlay with images pinned to a tag, wait for the rollout,
# smoke-test through a port-forward, and roll back if either step fails.
#
#   scripts/k8s_deploy.sh <overlay> <namespace> <image-prefix> <tag>
#   e.g. scripts/k8s_deploy.sh oci-prod fraud-prod iad.ocir.io/abc123 1a2b3c4d5e6f
#
# Uses the current kubectl context. Shared by the AWS (EKS) and Oracle (OKE) workflows.
set -euo pipefail

overlay=$1 ns=$2 prefix=$3 tag=$4
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d "$root/.deploy.XXXXXX")
pf=""
cleanup() { [ -n "$pf" ] && kill "$pf" 2>/dev/null; rm -rf "$work"; }
trap cleanup EXIT

cat > "$work/kustomization.yaml" <<YAML
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../k8s/overlays/$overlay
images:
  - name: fraud-inference
    newName: $prefix/fraud-inference
    newTag: "$tag"
  - name: fraud-transaction-api
    newName: $prefix/fraud-transaction-api
    newTag: "$tag"
YAML

echo "--- images"
kubectl kustomize "$work" | grep 'image:'

rollback() {
  echo "--- deploy failed, rolling back"
  kubectl -n "$ns" get pods -o wide || true
  for d in inference transaction-api; do
    # the very first deploy has no previous revision to return to
    kubectl -n "$ns" rollout undo "deploy/$d" || true
    kubectl -n "$ns" rollout status "deploy/$d" --timeout=5m || true
  done
  exit 1
}

echo "--- apply"
kubectl apply -k "$work"

echo "--- rollout"
# In-cluster Redis (dev, OCI): inference fails open without it, so a ready
# inference pod doesn't mean caching works. Wait for it before smoke-testing.
if kubectl -n "$ns" get deploy/redis >/dev/null 2>&1; then
  kubectl -n "$ns" rollout status deploy/redis --timeout=5m || rollback
fi
kubectl -n "$ns" rollout status deploy/inference --timeout=5m || rollback
kubectl -n "$ns" rollout status deploy/transaction-api --timeout=5m || rollback

echo "--- smoke test"
port=$((20000 + RANDOM % 10000))
kubectl -n "$ns" port-forward svc/transaction-api "$port:8001" >/dev/null 2>&1 &
pf=$!
sleep 3
python3 "$root/scripts/smoke_test.py" "http://localhost:$port" || rollback
echo "--- deployed $tag to $ns"
