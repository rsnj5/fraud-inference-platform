# Managed Redis for the prediction cache (prod). Inference fails open if it is
# unreachable, so this is a latency optimisation, not a hard dependency.

resource "aws_elasticache_subnet_group" "redis" {
  count      = var.enable_elasticache ? 1 : 0
  name       = local.name
  subnet_ids = module.vpc.private_subnets
}

resource "aws_security_group" "redis" {
  count       = var.enable_elasticache ? 1 : 0
  name        = "${local.name}-redis"
  description = "Redis access from EKS nodes only"
  vpc_id      = module.vpc.vpc_id

  ingress {
    description     = "Redis from EKS nodes"
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [module.eks.node_security_group_id]
  }
}

resource "aws_elasticache_replication_group" "redis" {
  count                = var.enable_elasticache ? 1 : 0
  replication_group_id = local.name
  description          = "Fraud prediction cache (${var.environment})"

  engine               = "redis"
  engine_version       = "7.1"
  node_type            = var.redis_node_type
  num_cache_clusters   = var.redis_replicas
  parameter_group_name = "default.redis7"
  port                 = 6379

  automatic_failover_enabled = var.redis_replicas > 1
  multi_az_enabled           = var.redis_replicas > 1
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true

  subnet_group_name  = aws_elasticache_subnet_group.redis[0].name
  security_group_ids = [aws_security_group.redis[0].id]

  apply_immediately = var.environment != "prod"
}

# With ElastiCache, Terraform owns the app namespace and hands the endpoint to
# the pods through the `redis-config` ConfigMap (see k8s/overlays/prod).
resource "kubernetes_namespace_v1" "fraud" {
  count = var.enable_elasticache ? 1 : 0
  metadata { name = "fraud" }
  depends_on = [module.eks]
}

resource "kubernetes_config_map_v1" "redis" {
  count = var.enable_elasticache ? 1 : 0
  metadata {
    name      = "redis-config"
    namespace = kubernetes_namespace_v1.fraud[0].metadata[0].name
  }
  data = {
    REDIS_URL = "rediss://${aws_elasticache_replication_group.redis[0].primary_endpoint_address}:6379/0"
  }
}
