# Fraud Inference Platform

Real-time credit-card fraud scoring built as two FastAPI microservices. It uses Redis caching and Prometheus, Grafana and OpenTelemetry for observability, runs on Kubernetes with health checks and autoscaling, and is tested and validated by GitHub Actions CI.

![Fraud check page](docs/images/demo-page.png)

*The demo page simulates a checkout's fraud check. No money moves and no card details are entered. Pick a typical or suspicious card pattern, each a real transaction the model never saw in training, and see the decision, the fraud score, the response time and a link to the request's trace.*

## How it works

```
browser / client ──► transaction-api ──► inference ──► Redis (prediction cache)
                     :8001  decision     :8000  model
                       │  APPROVE / REVIEW / DECLINE   │
                       └──── OTLP traces ──► Jaeger ◄──┘
                       └──── /metrics ◄── Prometheus ──► Grafana
```

| Component | What it does |
|---|---|
| `services/transaction-api` | The front door. It serves the demo page and `POST /transactions`, assigns each transaction an ID, calls the inference service over HTTP (found by DNS name), and turns the probability into `APPROVE`, `REVIEW` or `DECLINE`, using the two cutoffs that ship with the model |
| `services/inference` | Loads the trained model and scores a transaction in a few milliseconds. Results are cached in Redis, keyed on the model version plus a hash of the features. If Redis is down, it keeps scoring without the cache (fail open). Endpoints: `/health`, `/ready`, `/predict` and `/metrics` |
| `ml/train.py` | Trains a `HistGradientBoostingClassifier`. It uses the Kaggle credit-card fraud dataset if `ml/data/creditcard.csv` exists, otherwise synthetic data with the same schema (`Time`, `Amount`, `V1`–`V28`). It picks the decline and review cutoffs by cross-validation on the training data |

## Run locally

Needs Docker and Python 3.12.

```bash
python3 -m venv .venv && source .venv/bin/activate
make install train test
make up          # inference, transaction-api, redis, prometheus, grafana, jaeger
make smoke       # end-to-end check, including a cache hit
make load N=1000 # send traffic so the dashboards have something to show
make down        # stop everything
```

| What | Where |
|---|---|
| Demo page | http://localhost:8001/ (its **Monitoring** tab embeds Grafana and Jaeger) |
| API docs | http://localhost:8001/docs |
| Grafana | http://localhost:3000, dashboard "Fraud Inference Platform" |
| Prometheus | http://localhost:9090 (alert rules in `monitoring/prometheus/alerts.yml`) |
| Jaeger | http://localhost:16686 |

```bash
curl -s localhost:8001/transactions -H 'content-type: application/json' \
  -d '{"time": 1000, "amount": 42.5, "v": [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0]}'
```

## Observability

**Metrics.** Both services expose Prometheus metrics: request rate and latency per route, cache hits and misses, model scoring time, and decisions by outcome. The Grafana dashboard is provisioned from code (`scripts/make_dashboard.py`) and has 8 panels: throughput, p95 latency, 5xx rate, cache hit ratio, decisions per second, model scoring p95, availability and success rate. Alert rules cover a service being down, a high error rate, high p95 latency and a low cache hit ratio.

![Grafana dashboard](docs/images/grafana-dashboard.png)

**Traces.** OpenTelemetry traces follow each request across both services and into Redis. The trace below shows a cache miss: the `GET` misses, the model scores, and `SETEX` stores the result for 5 minutes.

![Jaeger trace](docs/images/jaeger-trace.png)

## Kubernetes (`k8s/`)

Built with Kustomize:

- **`base/`** has the Deployments, Services, HorizontalPodAutoscalers and PodDisruptionBudgets for both services.
  - **Health checks.** Startup, readiness (model loaded) and liveness probes.
  - **Service discovery.** Services find each other by DNS name (`http://inference:8000`, `redis:6379`), so the same manifests work in any namespace.
  - **Autoscaling.** The HPA targets 70% CPU, scaling up fast and down slowly.
  - **Zero-downtime rolling updates**, with a `preStop` drain.
  - **Hardening.** Resource requests and limits, non-root containers with a read-only filesystem, and pods spread across nodes.
- **`components/in-cluster-redis/`** is a cache-only Redis (no disk persistence, 128 MB cap, LRU eviction).
- **`overlays/dev`** runs 1 replica per service with HPA 1–4 and the in-cluster Redis.
- **`observability/`** has Jaeger plus ServiceMonitors for the Prometheus Operator.

Run it on a local [kind](https://kind.sigs.k8s.io/) cluster:

```bash
make kind-up
kubectl -n fraud port-forward svc/transaction-api 8001:8001
make smoke
kubectl -n fraud get hpa     # watch it scale under `make load`
make kind-down
```

`scripts/k8s_deploy.sh` is the deploy step: it pins image tags, applies the overlay, waits for Redis and both services, runs the smoke test, and rolls back with `kubectl rollout undo` if anything fails.

## CI (`.github/workflows/ci.yml`)

Every pull request and push to `main`:

1. Runs the unit tests for both services.
2. Renders the Kubernetes manifests and validates them with kubeconform.
3. Runs `terraform fmt` and `terraform validate` on the infrastructure code in `terraform/`.
4. Trains the model, starts the whole docker-compose stack, runs the smoke test, and checks that Prometheus is scraping both services.

## Repository layout

```
services/inference/        scoring service + tests
services/transaction-api/  decision API, demo page + tests
ml/                        training and model comparison scripts, trained model
monitoring/                Prometheus config, alert rules, Grafana dashboard
k8s/                       Kustomize base, components, overlays
terraform/                 infrastructure as code (validated in CI)
scripts/                   smoke test, load generator, deploy script, dashboard generator
.github/workflows/         CI and deployment pipelines
```

## Model

Trained on the [Credit Card Fraud Detection](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud) dataset (ULB Machine Learning Group): 284,807 European card transactions from September 2013, of which 492 (0.17%) are fraud. `V1`–`V28` are PCA components released in place of the original, confidential features. The data isn't in this repository: download `creditcard.csv` from Kaggle into `ml/data/`, then run `make train`. Without it, training falls back to synthetic data with the same columns. CI uses that synthetic data.

Results on a stratified 20% hold-out (56,962 transactions, 98 of them fraud):

| Metric | Value |
|---|---|
| PR-AUC (average precision) | 0.869 (0.834 in 5-fold cross-validation on the training set) |
| Fraud declined (recall) | 77 of 98 (79%) |
| Precision of DECLINE | 92% (7 false alarms) |
| False-positive rate | 0.012% (7 of 56,864 genuine transactions) |
| Sent to REVIEW | 117, of which 9 are fraud |
| Fraud declined or reviewed | 86 of 98 (88%) |
| ROC-AUC | 0.973 |

PR-AUC, precision and recall matter most here. With 0.17% fraud, a model that approves everything is already 99.8% "accurate", and ROC-AUC can look high despite many false alarms. With only 98 frauds in the hold-out, each one moves recall by a full point, so expect results to vary by a few points on another split.

Both cutoffs come from 5-fold cross-validation on the training set, so the hold-out plays no part in choosing them:

- **DECLINE from 33.3%**, the score that maximises F1.
- **REVIEW from 1.7%**, the lowest score at which at least half of all flagged transactions (reviewed or declined) are fraud.

### Why gradient boosting

`python ml/compare_models.py` compares it with a simpler and a more complex model, and with another tree ensemble. Each one gets the same 5 folds of the training set, and the hold-out isn't used:

| Model | PR-AUC | Precision | Recall | False alarms | Time per score |
|---|---|---|---|---|---|
| Logistic Regression | 0.760 | 80% | 77% | 73 | 0.7 ms |
| Neural network (64, 32) | 0.804 | 87% | 78% | 45 | 0.8 ms |
| **Gradient boosting (used)** | **0.834** | **94%** | **78%** | **19** | **2.2 ms** |
| Extra Trees | 0.847 | 91% | 78% | 30 | 5.4 ms |

Gradient boosting beats Logistic Regression on all 5 folds and the neural network on 4 of 5. Extra Trees has a slightly higher PR-AUC but takes more than twice as long per score. The alternatives were not tuned, so a tuned one might close the gap. Precision, recall and false alarms are at each model's F1-maximising threshold, chosen on the same cross-validated scores, so compare them with each other and not with the hold-out results above.

### Demo samples

Training also saves 40 genuine and 40 fraudulent transactions from the hold-out set (`ml/models/demo_samples.json`, not committed). The demo page's Typical and Suspicious buttons use them, so the presets are real transactions the model never saw. Of the 40 frauds, 28 are declined, 5 go to review and 7 are approved.

## Performance

Measured with `python scripts/bench.py` on a 12-core laptop: 8 concurrent clients, one container per service, tracing off, and the load generator on the same machine. Each figure is the median of 6 to 8 runs of 3 seconds, with the range in brackets.

| Setup | Throughput (req/s) | p95 latency (ms) |
|---|---|---|
| No Redis: every request is scored | 106 (70–117) | 87 (77–134) |
| Redis, all cache hits | 327 (257–369) | 33 (29–48) |
| Redis, all cache misses | 94 (62–108) | 112 (86–154) |

Going from 8 to 32 clients added latency, not throughput, so these figures are close to the limit of a single replica on this machine.

The cache only helps when an identical transaction is scored again within 5 minutes, such as a client retry. New transactions are always misses, and they pay slightly more for the extra Redis round trips.

## Notes

- Jaeger keeps traces in memory only.
