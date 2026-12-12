variable "project" {
  type    = string
  default = "fraud-platform"
}

variable "environment" {
  description = "dev or prod"
  type        = string
  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be dev or prod"
  }
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "vpc_cidr" {
  type    = string
  default = "10.0.0.0/16"
}

variable "az_count" {
  type    = number
  default = 3
}

variable "single_nat_gateway" {
  description = "One shared NAT gateway (cheap) instead of one per AZ (resilient)"
  type        = bool
  default     = true
}

variable "kubernetes_version" {
  type    = string
  default = "1.31"
}

variable "cluster_endpoint_public_access_cidrs" {
  description = "Who can reach the EKS API (GitHub-hosted runners need it public)"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "node_instance_types" {
  type    = list(string)
  default = ["t3.large"]
}

variable "node_min_size" {
  type    = number
  default = 2
}

variable "node_max_size" {
  type    = number
  default = 4
}

variable "node_desired_size" {
  type    = number
  default = 2
}

variable "github_deploy_role_arn" {
  description = "IAM role GitHub Actions deploys with (output of terraform/bootstrap); gets cluster admin"
  type        = string
  default     = ""
}

variable "enable_elasticache" {
  description = "Managed Redis (ElastiCache). When false, the dev overlay runs Redis in-cluster."
  type        = bool
  default     = false
}

variable "redis_node_type" {
  type    = string
  default = "cache.t4g.small"
}

variable "redis_replicas" {
  description = "Cache nodes in the replication group (>= 2 enables automatic failover)"
  type        = number
  default     = 2
}

variable "kube_prometheus_stack_version" {
  type    = string
  default = "65.5.0"
}

variable "metrics_server_version" {
  type    = string
  default = "3.12.2"
}

variable "prometheus_retention" {
  type    = string
  default = "15d"
}
