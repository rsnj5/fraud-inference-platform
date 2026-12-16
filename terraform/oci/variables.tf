variable "tenancy_ocid" {
  description = "Tenancy OCID (from ~/.oci/config or the console's Tenancy details)"
  type        = string
}

variable "region" {
  description = "Your home region, e.g. us-ashburn-1 (Always Free A1 capacity lives there)"
  type        = string
}

variable "oci_profile" {
  type    = string
  default = "DEFAULT"
}

variable "project" {
  type    = string
  default = "fraud-platform"
}

variable "vcn_cidr" {
  type    = string
  default = "10.0.0.0/16"
}

variable "api_allowed_cidrs" {
  description = "Who can reach the Kubernetes API (GitHub-hosted runners need it open)"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "kubernetes_version" {
  description = "e.g. v1.31.1. Empty = newest version OKE offers."
  type        = string
  default     = ""
}

# Always Free: 4 OCPUs + 24 GB across all A1 instances, 200 GB block storage total.
variable "node_count" {
  type    = number
  default = 2
}

variable "node_ocpus" {
  type    = number
  default = 2
}

variable "node_memory_gbs" {
  type    = number
  default = 12
}

variable "node_boot_volume_gbs" {
  description = "50 is the minimum; boot volumes count toward the 200 GB free storage"
  type        = number
  default     = 50
}

variable "prometheus_volume_gbs" {
  description = "50 is the minimum block volume size"
  type        = number
  default     = 50
}

variable "stay_within_always_free" {
  description = "Refuse to plan anything bigger than the Always Free A1 + storage limits"
  type        = bool
  default     = true
}
