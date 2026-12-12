resource "oci_identity_compartment" "this" {
  compartment_id = var.tenancy_ocid
  name           = var.project
  description    = "Fraud inference platform"
  enable_delete  = true
}

locals {
  compartment_id = oci_identity_compartment.this.id
  subnets = {
    api     = cidrsubnet(var.vcn_cidr, 12, 0) # /28, public: Kubernetes API endpoint
    lb      = cidrsubnet(var.vcn_cidr, 8, 1)  # /24, public: load balancers
    workers = cidrsubnet(var.vcn_cidr, 8, 2)  # /24, private: nodes
  }
}

data "oci_identity_availability_domains" "ads" {
  compartment_id = var.tenancy_ocid
}

data "oci_core_services" "all" {
  filter {
    name   = "name"
    values = ["All .* Services In Oracle Services Network"]
    regex  = true
  }
}

resource "oci_core_vcn" "this" {
  compartment_id = local.compartment_id
  display_name   = var.project
  cidr_blocks    = [var.vcn_cidr]
  dns_label      = "fraud"
}

# Internet, NAT and service gateways have no charge on OCI
resource "oci_core_internet_gateway" "this" {
  compartment_id = local.compartment_id
  vcn_id         = oci_core_vcn.this.id
  display_name   = "${var.project}-igw"
}

resource "oci_core_nat_gateway" "this" {
  compartment_id = local.compartment_id
  vcn_id         = oci_core_vcn.this.id
  display_name   = "${var.project}-nat"
}

resource "oci_core_service_gateway" "this" {
  compartment_id = local.compartment_id
  vcn_id         = oci_core_vcn.this.id
  display_name   = "${var.project}-sgw"
  services { service_id = data.oci_core_services.all.services[0].id }
}

resource "oci_core_route_table" "public" {
  compartment_id = local.compartment_id
  vcn_id         = oci_core_vcn.this.id
  display_name   = "${var.project}-public"
  route_rules {
    destination       = "0.0.0.0/0"
    network_entity_id = oci_core_internet_gateway.this.id
  }
}

resource "oci_core_route_table" "private" {
  compartment_id = local.compartment_id
  vcn_id         = oci_core_vcn.this.id
  display_name   = "${var.project}-private"
  route_rules {
    destination       = "0.0.0.0/0"
    network_entity_id = oci_core_nat_gateway.this.id
  }
  # OCIR, Object Storage etc. stay on Oracle's network
  route_rules {
    destination       = data.oci_core_services.all.services[0].cidr_block
    destination_type  = "SERVICE_CIDR_BLOCK"
    network_entity_id = oci_core_service_gateway.this.id
  }
}

# Everything inside the VCN may talk; only the API (6443) and HTTP on the load
# balancer subnet are reachable from outside. OCI's cloud controller adds the
# load balancer -> node port rules itself.
resource "oci_core_security_list" "cluster" {
  compartment_id = local.compartment_id
  vcn_id         = oci_core_vcn.this.id
  display_name   = "${var.project}-cluster"

  egress_security_rules {
    destination = "0.0.0.0/0"
    protocol    = "all"
  }
  ingress_security_rules {
    source   = var.vcn_cidr
    protocol = "all"
  }
  dynamic "ingress_security_rules" {
    for_each = var.api_allowed_cidrs
    content {
      source   = ingress_security_rules.value
      protocol = "6" # TCP
      tcp_options {
        min = 6443
        max = 6443
      }
    }
  }
  # path MTU discovery
  ingress_security_rules {
    source   = "0.0.0.0/0"
    protocol = "1" # ICMP
    icmp_options {
      type = 3
      code = 4
    }
  }
}

resource "oci_core_security_list" "lb" {
  compartment_id = local.compartment_id
  vcn_id         = oci_core_vcn.this.id
  display_name   = "${var.project}-lb"

  egress_security_rules {
    destination = var.vcn_cidr
    protocol    = "6"
  }
  ingress_security_rules {
    source   = "0.0.0.0/0"
    protocol = "6"
    tcp_options {
      min = 80
      max = 80
    }
  }
}

resource "oci_core_subnet" "api" {
  compartment_id    = local.compartment_id
  vcn_id            = oci_core_vcn.this.id
  display_name      = "${var.project}-api"
  cidr_block        = local.subnets.api
  dns_label         = "api"
  route_table_id    = oci_core_route_table.public.id
  security_list_ids = [oci_core_security_list.cluster.id]
}

resource "oci_core_subnet" "lb" {
  compartment_id    = local.compartment_id
  vcn_id            = oci_core_vcn.this.id
  display_name      = "${var.project}-lb"
  cidr_block        = local.subnets.lb
  dns_label         = "lb"
  route_table_id    = oci_core_route_table.public.id
  security_list_ids = [oci_core_security_list.lb.id]
}

resource "oci_core_subnet" "workers" {
  compartment_id             = local.compartment_id
  vcn_id                     = oci_core_vcn.this.id
  display_name               = "${var.project}-workers"
  cidr_block                 = local.subnets.workers
  dns_label                  = "workers"
  prohibit_public_ip_on_vnic = true
  route_table_id             = oci_core_route_table.private.id
  security_list_ids          = [oci_core_security_list.cluster.id]
}
