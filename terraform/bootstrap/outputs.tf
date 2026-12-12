output "state_bucket" {
  value = aws_s3_bucket.tfstate.bucket
}

output "ecr_registry" {
  value = split("/", values(aws_ecr_repository.service)[0].repository_url)[0]
}

output "github_deploy_role_arn" {
  description = "Set as the AWS_DEPLOY_ROLE_ARN GitHub Actions variable"
  value       = aws_iam_role.github_deploy.arn
}

output "github_terraform_role_arn" {
  description = "Set as the AWS_TERRAFORM_ROLE_ARN GitHub Actions variable"
  value       = aws_iam_role.github_terraform.arn
}
