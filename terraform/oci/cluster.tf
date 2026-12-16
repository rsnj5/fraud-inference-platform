data "oci_containerengine_cluster_option" "this" {
  cluster_option_id = "all"
}

data "oci_containerengine_node_pool_option" "this" {
  node_pool_option_id = "all"
  compartment_id      = local.compartment_id
}

locals {
  # newest offered version unless pinned (compare minor/patch numerically, not as strings)
  version_by_rank = {
    for v in data.oci_containerengine_cluster_option.this.kubernetes_versions :
    format("%04d%04d", tonumber(split(".", trimprefix(v, "v"))[1]), tonumber(split(".", trimprefix(v, "v"))[2])) => v
  }
  kubernetes_version = var.kubernetes_version != "" ? var.kubernetes_version : local.version_by_rank[reverse(sort(keys(local.version_by_rank)))[0]]

  # OKE-optimised Oracle Linux image for ARM that matches the cluster version
  node_images = [
    for s in data.oci_containerengine_node_pool_option.this.sources : s.image_id
    if s.source_type == "IMAGE"
    && strcontains(s.source_name, "aarch64")
    && strcontains(s.source_name, "OKE-${trimprefix(local.kubernetes_version, "v")}-")
    && !strcontains(s.source_name, "GPU")
  ]

  free_tier = {
    ocpus   = var.node_count * var.node_ocpus
    memory  = var.node_count * var.node_memory_gbs
    storage = var.node_count * var.node_boot_volume_gbs + var.prometheus_volume_gbs
  }
}

# BASIC_CLUSTER: the control plane is free
resource "oci_containerengine_cluster" "this" {
  compartment_id     = local.compartment_id
  name               = var.project
  kubernetes_version = local.kubernetes_version
  vcn_id             = oci_core_vcn.this.id
  type               = "BASIC_CLUSTER"

  cluster_pod_network_options {
    cni_type = "FLANNEL_OVERLAY" # pods don't consume VCN IPs
  }

  endpoint_config {
    is_public_ip_enabled = true
    subnet_id            = oci_core_subnet.api.id
  }

  options {
    service_lb_subnet_ids = [oci_core_subnet.lb.id]
    kubernetes_network_config {
      pods_cidr     = "10.244.0.0/16"
      services_cidr = "10.96.0.0/16"
    }
  }
}

resource "oci_containerengine_node_pool" "a1" {
  compartment_id     = local.compartment_id
  cluster_id         = oci_containerengine_cluster.this.id
  name               = "${var.project}-a1"
  kubernetes_version = local.kubernetes_version
  node_shape         = "VM.Standard.A1.Flex" # Ampere ARM, Always Free eligible

  node_shape_config {
    ocpus         = var.node_ocpus
    memory_in_gbs = var.node_memory_gbs
  }

  node_config_details {
    size = var.node_count
    # spread over every AD: free A1 capacity is often short in one of them
    dynamic "placement_configs" {
      for_each = data.oci_identity_availability_domains.ads.availability_domains
      content {
        availability_domain = placement_configs.value.name
        subnet_id           = oci_core_subnet.workers.id
      }
    }
    node_pool_pod_network_option_details {
      cni_type = "FLANNEL_OVERLAY"
    }
  }

  node_source_details {
    source_type             = "IMAGE"
    image_id                = local.node_images[0]
    boot_volume_size_in_gbs = var.node_boot_volume_gbs
  }

  initial_node_labels {
    key   = "workload"
    value = "general"
  }

  lifecycle {
    precondition {
      condition     = length(local.node_images) > 0
      error_message = "No aarch64 OKE node image found for ${local.kubernetes_version}; pin kubernetes_version to one OKE offers for ARM."
    }
    precondition {
      condition     = !var.stay_within_always_free || (local.free_tier.ocpus <= 4 && local.free_tier.memory <= 24 && local.free_tier.storage <= 200)
      error_message = "Exceeds Always Free (4 OCPU / 24 GB A1, 200 GB storage): ${local.free_tier.ocpus} OCPU, ${local.free_tier.memory} GB, ${local.free_tier.storage} GB. Set stay_within_always_free = false to allow paid capacity."
    }
  }
}

data "oci_containerengine_cluster_kube_config" "this" {
  cluster_id    = oci_containerengine_cluster.this.id
  token_version = "2.0.0"
}

# ---------- Container registry (OCIR) ----------
data "oci_objectstorage_namespace" "this" {
  compartment_id = var.tenancy_ocid
}

data "oci_identity_regions" "all" {}

locals {
  region_key    = lower([for r in data.oci_identity_regions.all.regions : r.key if r.name == var.region][0])
  ocir_registry = "${local.region_key}.ocir.io"
  ocir_prefix   = "${local.ocir_registry}/${data.oci_objectstorage_namespace.this.namespace}"
}

resource "oci_artifacts_container_repository" "service" {
  for_each       = toset(["fraud-inference", "fraud-transaction-api"])
  compartment_id = local.compartment_id
  display_name   = each.value
  is_public      = false
}
