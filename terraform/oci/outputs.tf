output "cluster_id" {
  description = "GitHub variable OKE_CLUSTER_ID"
  value       = oci_containerengine_cluster.this.id
}

output "kubernetes_version" {
  value = local.kubernetes_version
}

output "kubeconfig_command" {
  value = "oci ce cluster create-kubeconfig --cluster-id ${oci_containerengine_cluster.this.id} --region ${var.region} --token-version 2.0.0 --kube-endpoint PUBLIC_ENDPOINT --file $HOME/.kube/config"
}

output "ocir_registry" {
  description = "GitHub variable OCIR_REGISTRY (docker login host)"
  value       = local.ocir_registry
}

output "ocir_image_prefix" {
  description = "GitHub variable OCIR_IMAGE_PREFIX (images are <prefix>/fraud-inference:<tag>)"
  value       = local.ocir_prefix
}

output "ocir_username_hint" {
  description = "GitHub secret OCIR_USERNAME: <namespace>/<your OCI username>"
  value       = "${data.oci_objectstorage_namespace.this.namespace}/<your-oci-username>"
}

output "always_free_usage" {
  value = "${local.free_tier.ocpus}/4 OCPU, ${local.free_tier.memory}/24 GB RAM, ${local.free_tier.storage}/200 GB storage"
}

output "grafana_admin_password" {
  value     = random_password.grafana_admin.result
  sensitive = true
}
