locals {
  monitoring_dir = "${path.module}/../../monitoring"
}

resource "helm_release" "metrics_server" {
  name       = "metrics-server"
  namespace  = "kube-system"
  repository = "https://kubernetes-sigs.github.io/metrics-server/"
  chart      = "metrics-server"
  version    = "3.12.2"
  depends_on = [oci_containerengine_node_pool.a1]
}

resource "kubernetes_namespace_v1" "observability" {
  metadata { name = "observability" }
  depends_on = [oci_containerengine_node_pool.a1]
}

resource "random_password" "grafana_admin" {
  length  = 24
  special = false
}

# Sized for two small ARM nodes; all images in the chart are multi-arch.
resource "helm_release" "kube_prometheus_stack" {
  name       = "kube-prometheus-stack"
  namespace  = kubernetes_namespace_v1.observability.metadata[0].name
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "kube-prometheus-stack"
  version    = "65.5.0"
  timeout    = 900

  values = [yamlencode({
    prometheus = {
      prometheusSpec = {
        retention                               = "7d"
        retentionSize                           = "${var.prometheus_volume_gbs - 10}GB"
        serviceMonitorSelectorNilUsesHelmValues = false
        podMonitorSelectorNilUsesHelmValues     = false
        ruleSelectorNilUsesHelmValues           = false
        resources = {
          requests = { cpu = "200m", memory = "512Mi" }
          limits   = { memory = "1536Mi" }
        }
        storageSpec = {
          volumeClaimTemplate = {
            spec = {
              storageClassName = "oci-bv" # OCI block volume; counts toward the free 200 GB
              accessModes      = ["ReadWriteOnce"]
              resources        = { requests = { storage = "${var.prometheus_volume_gbs}Gi" } }
            }
          }
        }
      }
    }
    alertmanager = {
      alertmanagerSpec = { resources = { requests = { cpu = "10m", memory = "64Mi" } } }
    }
    additionalPrometheusRulesMap = {
      fraud-platform = yamldecode(file("${local.monitoring_dir}/prometheus/alerts.yml"))
    }
    grafana = {
      adminPassword = random_password.grafana_admin.result
      resources     = { requests = { cpu = "50m", memory = "128Mi" } }
      sidecar = {
        dashboards = { enabled = true, label = "grafana_dashboard", searchNamespace = "ALL" }
      }
    }
  })]
}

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
