output "cluster_name" {
  value = module.eks.cluster_name
}

output "region" {
  value = var.region
}

output "kubeconfig_command" {
  value = "aws eks update-kubeconfig --name ${module.eks.cluster_name} --region ${var.region}"
}

output "redis_endpoint" {
  value = var.enable_elasticache ? aws_elasticache_replication_group.redis[0].primary_endpoint_address : "in-cluster (k8s/components/in-cluster-redis)"
}

output "grafana_admin_password" {
  value     = random_password.grafana_admin.result
  sensitive = true
}
