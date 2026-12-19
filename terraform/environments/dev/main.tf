terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.70.0"
    }
  }
}

provider "aws" {
  region = "ap-southeast-1"
}

module "rcm" {
  source = "../../modules/rcm_stack"

  environment               = "dev"
  aws_region                = "ap-southeast-1"
  vpc_cidr                  = "10.52.0.0/16"
  api_image_uri             = "111122223333.dkr.ecr.ap-southeast-1.amazonaws.com/rcm-api:dev"
  ui_image_uri              = "111122223333.dkr.ecr.ap-southeast-1.amazonaws.com/rcm-ui:dev"
  crawl_schedule_expression = "cron(0 1 * * ? *)"
  aurora_min_capacity       = 0.5
  aurora_max_capacity       = 2.0
  deletion_protection       = true
  log_retention_days        = 365
}

output "reg_archive_bucket_name" {
  description = "Dev S3 bucket archiving MAS/BNM PDFs and digests."
  value       = module.rcm.reg_archive_bucket_name
}

output "crawler_schedule_arn" {
  description = "Dev EventBridge Scheduler ARN."
  value       = module.rcm.crawler_schedule_arn
}
