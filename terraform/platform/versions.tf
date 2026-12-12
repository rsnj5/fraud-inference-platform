terraform {
  required_version = ">= 1.10"
  required_providers {
    aws        = { source = "hashicorp/aws", version = "~> 5.80" }
    helm       = { source = "hashicorp/helm", version = "~> 2.16" }
    kubernetes = { source = "hashicorp/kubernetes", version = "~> 2.33" }
    random     = { source = "hashicorp/random", version = "~> 3.6" }
  }

  # Partial config: `terraform init -backend-config=environments/<env>.s3.tfbackend`
  backend "s3" {}
}
