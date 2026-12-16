terraform {
  required_version = ">= 1.10"
  required_providers {
    oci        = { source = "oracle/oci", version = "~> 6.20" }
    helm       = { source = "hashicorp/helm", version = "~> 2.16" }
    kubernetes = { source = "hashicorp/kubernetes", version = "~> 2.33" }
    random     = { source = "hashicorp/random", version = "~> 3.6" }
  }
  # State is local by default (terraform.tfstate here, git-ignored); back it up.
  # To share it, use an Object Storage bucket through the S3-compatible API:
  # see README "Oracle Cloud > Remote state".
}

# Reads ~/.oci/config (the API key you created in the console)
provider "oci" {
  config_file_profile = var.oci_profile
  region              = var.region
}

locals {
  # kubectl/helm get a short-lived token from the OCI CLI; nothing is stored in state
  k8s_exec = {
    api_version = "client.authentication.k8s.io/v1beta1"
    command     = "oci"
    args = ["ce", "cluster", "generate-token", "--cluster-id", oci_containerengine_cluster.this.id,
    "--region", var.region, "--profile", var.oci_profile]
  }
  k8s_host = "https://${split(":", oci_containerengine_cluster.this.endpoints[0].public_endpoint)[0]}:6443"
}

provider "kubernetes" {
  host                   = local.k8s_host
  cluster_ca_certificate = base64decode(yamldecode(data.oci_containerengine_cluster_kube_config.this.content).clusters[0].cluster["certificate-authority-data"])
  exec {
    api_version = local.k8s_exec.api_version
    command     = local.k8s_exec.command
    args        = local.k8s_exec.args
  }
}

provider "helm" {
  kubernetes {
    host                   = local.k8s_host
    cluster_ca_certificate = base64decode(yamldecode(data.oci_containerengine_cluster_kube_config.this.content).clusters[0].cluster["certificate-authority-data"])
    exec {
      api_version = local.k8s_exec.api_version
      command     = local.k8s_exec.command
      args        = local.k8s_exec.args
    }
  }
}
