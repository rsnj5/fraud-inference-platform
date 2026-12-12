# Fraud Inference Platform

Real-time fraud scoring as two FastAPI microservices, with Redis caching, Prometheus/Grafana/OpenTelemetry observability, Kubernetes manifests with autoscaling, Terraform for AWS, and GitHub Actions CI/CD.

```
client ──► transaction-api ──► inference ──► Redis (prediction cache)
           :8001  decision     :8000  model
             │  APPROVE/REVIEW/DECLINE   │
             └──── OTLP traces ──► Jaeger ◄──┘
             └──── /metrics ◄── Prometheus ──► Grafana
```

| Service | What it does |
|---|---|
| `services/inference` | Loads the trained model (`ml/models`) and scores a transaction. Results are cached in Redis, keyed on model version + features. If Redis is unreachable, the service keeps scoring without the cache. `/health` (liveness), `/ready` (model loaded), `/predict`, `/metrics` |
| `services/transaction-api` | Public API. Assigns an ID, calls inference over HTTP (service discovery through Docker/Kubernetes DNS), and maps the probability to `APPROVE` / `REVIEW` / `DECLINE` |
| `ml/train.py` | Trains a `HistGradientBoostingClassifier` on the Kaggle credit-card dataset if `ml/data/creditcard.csv` exists. Otherwise it uses synthetic data with the same schema. Picks the threshold that maximises F1 |

## Run locally

```bash
python3 -m venv .venv && source .venv/bin/activate
make install train test
make up          # inference, transaction-api, redis, prometheus, grafana, jaeger
make smoke       # end-to-end check incl. cache hit
make load N=1000 # generate traffic for the dashboards
```

- API: http://localhost:8001/docs
- Grafana: http://localhost:3000, dashboard "Fraud Inference Platform". Panels: throughput, p95 latency, 5xx rate, availability, success rate, cache hit ratio, decisions/s, model scoring p95
- Prometheus: http://localhost:9090 (alert rules in `monitoring/prometheus/alerts.yml`)
- Jaeger: http://localhost:16686. Traces span transaction-api → inference → Redis

```bash
curl -s localhost:8001/transactions -H 'content-type: application/json' \
  -d '{"time": 1000, "amount": 42.5, "v": [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0]}'
```

## Kubernetes (`k8s/`)

Kustomize layout:

- `base/`: Deployments, Services, HPAs and PodDisruptionBudgets for both services. Each pod has startup, readiness and liveness probes, resource requests and limits, a non-root read-only filesystem, zero-downtime rolling updates with a `preStop` drain, and topology spread across nodes. The HPA targets 70% CPU and scales up fast and down slowly. `transaction-api` finds inference via `inference.fraud.svc.cluster.local`.
- `components/in-cluster-redis/`: a cache-only Redis for dev.
- `overlays/dev`: 1 replica, HPA 1–4, in-cluster Redis.
- `overlays/prod`: 3 replicas, HPA 3–20 (inference) and 3–12 (API). Uses ElastiCache: Terraform writes `REDIS_URL` into the `redis-config` ConfigMap.
- `observability/`: Jaeger plus ServiceMonitors for the Prometheus Operator.

Try it on a local [kind](https://kind.sigs.k8s.io/) cluster with `make kind-up`.

## Infrastructure (`terraform/`, AWS)

1. **`bootstrap/`** is run once by hand and keeps local state. It creates the S3 state bucket (native lockfile), ECR repositories (immutable tags, scan on push), and two IAM roles that GitHub Actions assumes over OIDC, so CI stores no AWS keys:
   - `gha-deploy`: pushes images, deploys.
   - `gha-terraform`: plans and applies.

   ```bash
   cd terraform/bootstrap
   cp terraform.tfvars.example terraform.tfvars   # set github_repository
   terraform init && terraform apply
   ```
2. **`platform/`** is one stack per environment, each with its own state key. It creates:
   - a VPC (multi-AZ, private subnets, NAT)
   - EKS with a managed node group
   - ElastiCache Redis in prod (TLS, multi-AZ, reachable only from the nodes)
   - metrics-server for the HPA
   - kube-prometheus-stack (Prometheus, Alertmanager, Grafana). The alert rules and dashboard are loaded from `monitoring/`, so docker-compose and the cluster share them.

   ```bash
   cd terraform/platform
   terraform init -backend-config=environments/dev.s3.tfbackend -backend-config="bucket=<state_bucket>"
   terraform apply -var-file=environments/dev.tfvars -var github_deploy_role_arn=<github_deploy_role_arn>
   ```

## CI/CD (`.github/workflows/`)

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | PRs, pushes to `main` | Runs the unit tests for both services. Validates the kustomize output with kubeconform. Runs `terraform fmt` and `validate`. Trains the model, starts the full docker-compose stack, runs the smoke test, and checks that Prometheus is scraping both services |
| `cd.yml` | pushes to `main` | Tests, then builds both images once (tagged with the commit SHA) and pushes them to ECR. Deploys to **dev**, then promotes the same images to **production** after approval |
| `deploy.yml` | called by `cd.yml` | Pins image tags, runs `kubectl apply -k`, waits for the rollout, runs the smoke test through a port-forward, and automatically runs `rollout undo` if anything fails |
| `terraform.yml` | PRs and pushes touching `terraform/` or `monitoring/` | Posts dev and prod plans on PRs. Applies dev on `main`. Prod is applied by manual dispatch with environment approval |

GitHub setup:

- **Repository variables:** `AWS_REGION`, `AWS_DEPLOY_ROLE_ARN`, `AWS_TERRAFORM_ROLE_ARN`, `TF_STATE_BUCKET`. The role ARNs and bucket name come from the bootstrap outputs.
- **Environments:** `dev` and `production`, each with an `EKS_CLUSTER_NAME` variable (`fraud-platform-dev`, `fraud-platform-prod`). Add required reviewers on `production`.

## Not included yet

- Node autoscaling (Cluster Autoscaler or Karpenter). The HPA scales pods within the node group's limits.
- An ingress or load balancer for the public API. Reach it with `kubectl port-forward svc/transaction-api 8001:8001`.
- Durable trace storage. Jaeger runs with in-memory storage.
- A least-privilege policy for `gha-terraform`, which currently has `AdministratorAccess`.
