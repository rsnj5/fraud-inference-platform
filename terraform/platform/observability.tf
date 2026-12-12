locals {
  monitoring_dir = "${path.module}/../../monitoring"
}

# HPA needs resource metrics
resource "helm_release" "metrics_server" {
  name       = "metrics-server"
  namespace  = "kube-system"
  repository = "https://kubernetes-sigs.github.io/metrics-server/"
  chart      = "metrics-server"
  version    = var.metrics_server_version
  depends_on = [module.eks]
}

resource "kubernetes_namespace_v1" "observability" {
  metadata { name = "observability" }
  depends_on = [module.eks]
}

resource "random_password" "grafana_admin" {
  length  = 24
  special = false
}

# Prometheus Operator + Prometheus + Alertmanager + Grafana + node/kube-state exporters
resource "helm_release" "kube_prometheus_stack" {
  name       = "kube-prometheus-stack"
  namespace  = kubernetes_namespace_v1.observability.metadata[0].name
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "kube-prometheus-stack"
  version    = var.kube_prometheus_stack_version
  timeout    = 900

  values = [yamlencode({
    prometheus = {
      prometheusSpec = {
        retention = var.prometheus_retention
        # pick up ServiceMonitors / rules from k8s/observability without Helm release labels
        serviceMonitorSelectorNilUsesHelmValues = false
        podMonitorSelectorNilUsesHelmValues     = false
        ruleSelectorNilUsesHelmValues           = false
      }
    }
    # same alert rules docker-compose's Prometheus loads
    additionalPrometheusRulesMap = {
      fraud-platform = yamldecode(file("${local.monitoring_dir}/prometheus/alerts.yml"))
    }
    grafana = {
      adminPassword = random_password.grafana_admin.result
      sidecar = {
        dashboards = { enabled = true, label = "grafana_dashboard", searchNamespace = "ALL" }
      }
    }
  })]
}

# The dashboard docker-compose provisions, loaded by Grafana's sidecar
resource "kubernetes_config_map_v1" "grafana_dashboard" {
  metadata {
    name      = "fraud-platform-dashboard"
    namespace = kubernetes_namespace_v1.observability.metadata[0].name
    labels    = { grafana_dashboard = "1" }
  }
  data = {
    "fraud-platform.json" = file("${local.monitoring_dir}/grafana/dashboards/fraud-platform.json")
  }
}
