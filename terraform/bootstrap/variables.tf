variable "project" {
  type    = string
  default = "fraud-platform"
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "github_repository" {
  description = "GitHub repository allowed to assume the CI roles, as owner/name"
  type        = string
}

variable "services" {
  description = "One ECR repository is created per service image"
  type        = list(string)
  default     = ["fraud-inference", "fraud-transaction-api"]
}

variable "create_github_oidc_provider" {
  description = "Set false if the account already has the token.actions.githubusercontent.com provider"
  type        = bool
  default     = true
}
