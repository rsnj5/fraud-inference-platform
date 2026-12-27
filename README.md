# Fraud Inference Platform

Real-time fraud scoring as two FastAPI microservices, with Redis caching, Prometheus/Grafana/OpenTelemetry observability, Kubernetes manifests with autoscaling, Terraform for Oracle Cloud (Always Free) and AWS, and GitHub Actions CI/CD.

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

- Web page: http://localhost:8001/. Enter a transaction and see APPROVE / REVIEW / DECLINE, the fraud score and recent checks. Its **Monitoring** view (http://localhost:8001/#monitoring) shows the Grafana dashboard and the Jaeger traces in the same page, and every check links to its own trace. The tool addresses come from `GRAFANA_URL`, `JAEGER_URL` and `PROMETHEUS_URL` on the transaction API; where they're unset (Kubernetes) the view says so. It's one self-contained file (`services/transaction-api/app/static/index.html`) served by the transaction API, so it deploys wherever the API does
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

- `base/`: Deployments, Services, HPAs and PodDisruptionBudgets for both services. Each pod has startup, readiness and liveness probes, resource requests and limits, a non-root read-only filesystem, zero-downtime rolling updates with a `preStop` drain, and topology spread across nodes. The HPA targets 70% CPU and scales up fast and down slowly. Services find each other by short DNS name (`http://inference:8000`, `redis:6379`), so the same manifests work in any namespace.
- `components/in-cluster-redis/`: a cache-only Redis for dev and Oracle Cloud.
- `components/ocir-pull-secret/`: pulls images from Oracle's private registry.
- `overlays/dev`: 1 replica, HPA 1–4, in-cluster Redis.
- `overlays/prod`: 3 replicas, HPA 3–20 (inference) and 3–12 (API). Uses ElastiCache: Terraform writes `REDIS_URL` into the `redis-config` ConfigMap.
- `overlays/oci-dev`, `overlays/oci-prod`: Oracle Cloud. One cluster, namespaces `fraud-dev` and `fraud-prod`. Prod has 2 replicas (HPA 2–4) and a public load balancer.
- `observability/`: Jaeger plus ServiceMonitors for the Prometheus Operator.

Try it on a local [kind](https://kind.sigs.k8s.io/) cluster with `make kind-up`. `scripts/k8s_deploy.sh` is the deploy step CI runs on every cluster: pin images, apply, wait for Redis and the services, smoke-test, roll back on failure.

## Hosting for free on Oracle Cloud (`terraform/oci/`)

Oracle's Always Free tier includes a free OKE control plane, 4 ARM (Ampere A1) CPUs with 24 GB RAM, 200 GB of block storage and one small load balancer. That's enough to run the whole platform, with a public URL, at no cost. The stack refuses to plan anything bigger (`stay_within_always_free = true`).

| Resource | Always Free usage |
|---|---|
| OKE basic cluster | free control plane |
| 2 × `VM.Standard.A1.Flex` nodes, 2 OCPU / 12 GB each | 4/4 OCPU, 24/24 GB |
| 2 × 50 GB boot volumes + 50 GB Prometheus volume | 150/200 GB |
| 1 flexible load balancer, 10 Mbps | the public API |
| VCN, internet, NAT and service gateways, OCIR | no charge |

### 1. Account (once)

1. Sign up at cloud.oracle.com. **Pick your home region carefully**: it can't be changed, and free A1 capacity varies by region.
2. *Billing → Budgets*: create a $1 budget with an alert, so any charge emails you.
3. *Profile → My profile → API keys → Add API key*: download the private key and save the configuration preview as `~/.oci/config`, with `key_file` pointing at the key. Run `chmod 600` on both.
4. *My profile → Auth tokens → Generate token*: this is the Docker password for OCIR. It's shown only once.
5. Install the CLI: `pip install oci-cli`, then check that `oci iam region list` works.

### 2. Provision

```bash
cd terraform/oci
cp terraform.tfvars.example terraform.tfvars   # tenancy_ocid + region from ~/.oci/config
terraform init && terraform apply              # about 15 minutes
terraform output                               # values for GitHub, below
```

This creates a compartment, a VCN (public API and load-balancer subnets, private node subnet), the OKE cluster and ARM node pool, OCIR repositories, metrics-server, kube-prometheus-stack, the Grafana dashboard and the alert rules.

**"Out of host capacity"** means Oracle's free A1 pool in your region is full right now. Re-run `terraform apply` later; the node pool is spread over every availability domain to improve the odds.

State is local (`terraform.tfstate`, git-ignored), so back it up. To keep it remotely instead, create an Object Storage bucket and a *Customer Secret Key*, and use the `s3` backend with `endpoints = { s3 = "https://<namespace>.compat.objectstorage.<region>.oraclecloud.com" }`, `use_path_style = true` and the `skip_*` validation flags.

### 3. Connect GitHub Actions

| Kind | Name | Value |
|---|---|---|
| Variable | `OCI_REGION` | your region, e.g. `us-ashburn-1` |
| Variable | `OKE_CLUSTER_ID` | `terraform output cluster_id` |
| Variable | `OCIR_REGISTRY` | `terraform output ocir_registry` |
| Variable | `OCIR_IMAGE_PREFIX` | `terraform output ocir_image_prefix` |
| Secret | `OCI_USER_OCID`, `OCI_TENANCY_OCID`, `OCI_FINGERPRINT` | from `~/.oci/config` |
| Secret | `OCI_PRIVATE_KEY` | the contents of the API private key (`.pem`) |
| Secret | `OCIR_USERNAME` | `<namespace>/<your OCI username>` (see `terraform output ocir_username_hint`) |
| Secret | `OCIR_AUTH_TOKEN` | the auth token from step 1.4 |

Create the environments `oci-dev` and `oci-production`, and add required reviewers to `oci-production`. The next push to `main` builds arm64 images, deploys to `fraud-dev`, then (after approval) to `fraud-prod`, and prints the public URL in the run summary.

### Use it

```bash
$(terraform -chdir=terraform/oci output -raw kubeconfig_command)
kubectl -n fraud-prod get svc transaction-api-public        # EXTERNAL-IP = public API
kubectl -n observability port-forward svc/kube-prometheus-stack-grafana 3000:80
terraform -chdir=terraform/oci output -raw grafana_admin_password
```

To tear everything down: `terraform -chdir=terraform/oci destroy`. Delete the `fraud-prod` namespace first, so the load balancer the cluster created is removed too.

## AWS (`terraform/bootstrap`, `terraform/platform`)

The same platform on AWS (EKS, ECR, ElastiCache). This costs money: EKS and NAT alone are around $100/month.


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
| `deploy.yml` | called by `cd.yml` | Gets EKS credentials, then runs `scripts/k8s_deploy.sh`: pins image tags, applies, waits for the rollout, smoke-tests through a port-forward, and runs `rollout undo` if anything fails |
| `cd-oci.yml` | pushes to `main` | Same flow on Oracle Cloud: tests, builds **arm64** images and pushes them to OCIR, deploys to `fraud-dev`, then promotes to `fraud-prod` after approval |
| `deploy-oke.yml` | called by `cd-oci.yml` | Gets OKE credentials with the OCI CLI, creates the OCIR pull secret, runs `scripts/k8s_deploy.sh`, then smoke-tests the public load balancer (prod) |
| `terraform.yml` | PRs and pushes touching `terraform/` or `monitoring/` | Posts dev and prod plans on PRs. Applies dev on `main`. Prod is applied by manual dispatch with environment approval |

Every AWS and Oracle job skips itself until its variables are set, so CI stays green on a fresh fork.

GitHub setup for AWS (for Oracle, see above):

- **Repository variables:** `AWS_REGION`, `AWS_DEPLOY_ROLE_ARN`, `AWS_TERRAFORM_ROLE_ARN`, `TF_STATE_BUCKET`. The role ARNs and bucket name come from the bootstrap outputs.
- **Environments:** `dev` and `production`, each with an `EKS_CLUSTER_NAME` variable (`fraud-platform-dev`, `fraud-platform-prod`). Add required reviewers on `production`.

## Not included yet

- Node autoscaling (Cluster Autoscaler or Karpenter). The HPA scales pods within the node group's limits.
- A public endpoint on AWS. Oracle prod has one; on EKS, use `kubectl port-forward svc/transaction-api 8001:8001`.
- Remote Terraform state for `terraform/oci` by default (see above).
- Durable trace storage. Jaeger runs with in-memory storage.
- A least-privilege policy for `gha-terraform`, which currently has `AdministratorAccess`.
