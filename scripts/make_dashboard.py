import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "prometheus"}
API = 'path=~"/predict|/transactions"'


def panel(pid, title, targets, x, y, unit=None):
    return {
        "id": pid,
        "type": "timeseries",
        "title": title,
        "datasource": DS,
        "gridPos": {"h": 8, "w": 12, "x": x, "y": y},
        "fieldConfig": {"defaults": {"unit": unit} if unit else {}, "overrides": []},
        "targets": [
            {"refId": chr(65 + i), "expr": e, "legendFormat": legend, "datasource": DS}
            for i, (e, legend) in enumerate(targets)
        ],
    }


panels = [
    panel(1, "Request throughput", [
        (f"sum by (service) (rate(http_requests_total{{{API}}}[1m]))", "{{service}}")
    ], 0, 0, "reqps"),
    panel(2, "p95 latency", [
        (f"histogram_quantile(0.95, sum by (le, service) "
         f"(rate(http_request_duration_seconds_bucket{{{API}}}[1m])))", "{{service}}")
    ], 12, 0, "s"),
    panel(3, "5xx errors per second", [
        ('sum(rate(http_requests_total{status=~"5.."}[1m])) or vector(0)', "5xx/s")
    ], 0, 8, "reqps"),
    panel(4, "Cache hit ratio", [
        ('sum(rate(inference_cache_requests_total{result="hit"}[1m])) '
         "/ sum(rate(inference_cache_requests_total[1m]))", "hit ratio")
    ], 12, 8, "percentunit"),
    panel(5, "Decisions per second", [
        ("sum by (decision) (rate(transaction_decisions_total[1m]))", "{{decision}}")
    ], 0, 16, "reqps"),
    panel(6, "Model scoring p95 (cache misses only)", [
        ("histogram_quantile(0.95, sum by (le) (rate(model_scoring_seconds_bucket[1m])))", "p95")
    ], 12, 16, "s"),
    panel(7, "Availability (share of targets up, 5m)", [
        ('avg by (job) (avg_over_time(up{job=~"inference|transaction-api"}[5m]))', "{{job}}")
    ], 0, 24, "percentunit"),
    panel(8, "Success rate (non-5xx share)", [
        (f'sum by (service) (rate(http_requests_total{{{API},status!~"5.."}}[5m]))'
         f" / sum by (service) (rate(http_requests_total{{{API}}}[5m]))", "{{service}}")
    ], 12, 24, "percentunit"),
]

dashboard = {
    "uid": "fraud-platform",
    "title": "Fraud Inference Platform",
    "schemaVersion": 39,
    "refresh": "5s",
    "time": {"from": "now-15m", "to": "now"},
    "panels": panels,
}

out = Path("monitoring/grafana/dashboards/fraud-platform.json")
out.write_text(json.dumps(dashboard, indent=2))
print("wrote", out)
