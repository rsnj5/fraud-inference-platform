.PHONY: help install train test up down load smoke dashboard kind-up kind-down

PY ?= python3
KIND_CLUSTER ?= fraud

help: ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

install: ## install service deps into the current venv
	pip install -r services/inference/requirements.txt -r services/transaction-api/requirements.txt

train: ## train the model (synthetic data unless ml/data/creditcard.csv exists)
	$(PY) ml/train.py

test: ## unit tests for both services
	cd services/inference && $(PY) -m pytest -q
	cd services/transaction-api && $(PY) -m pytest -q

up: ## full local stack: services, Redis, Prometheus, Grafana, Jaeger
	docker compose up -d --build --wait

down:
	docker compose down

load: ## send N transactions through the API (make load N=1000)
	$(PY) scripts/load.py $(or $(N),300)

smoke: ## post-deploy smoke test (make smoke URL=http://...)
	$(PY) scripts/smoke_test.py $(or $(URL),http://localhost:8001)

dashboard: ## regenerate the Grafana dashboard JSON
	$(PY) scripts/make_dashboard.py

kind-up: ## run the dev overlay on a local kind cluster
	kind get clusters | grep -qx $(KIND_CLUSTER) || kind create cluster --name $(KIND_CLUSTER)
	docker build -t fraud-inference:local -f services/inference/Dockerfile .
	docker build -t fraud-transaction-api:local services/transaction-api
	kind load docker-image --name $(KIND_CLUSTER) fraud-inference:local fraud-transaction-api:local
	kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.7.2/components.yaml
	kubectl -n kube-system patch deploy metrics-server --type=json \
	  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
	kubectl create namespace observability --dry-run=client -o yaml | kubectl apply -f -
	kubectl -n observability apply -f k8s/observability/jaeger.yaml
	kubectl apply -k k8s/overlays/dev
	kubectl -n fraud rollout status deploy/inference --timeout=180s
	kubectl -n fraud rollout status deploy/transaction-api --timeout=180s
	@echo "kubectl -n fraud port-forward svc/transaction-api 8001:8001 && make smoke"

kind-down:
	kind delete cluster --name $(KIND_CLUSTER)
