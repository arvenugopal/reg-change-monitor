output "reg_archive_bucket_name" {
  description = "Name of the KMS-encrypted S3 bucket archiving MAS/BNM PDFs and weekly digests."
  value       = aws_s3_bucket.artifacts.bucket
}

output "aurora_endpoint" {
  description = "Writer endpoint for the Aurora PostgreSQL 16 Serverless v2 cluster."
  value       = aws_rds_cluster.pgvector.endpoint
}

output "bedrock_guardrail_id" {
  description = "Identifier of the Amazon Bedrock Guardrail protecting external regulatory text ingestion."
  value       = aws_bedrock_guardrail.rcm.guardrail_id
}

output "crawler_schedule_arn" {
  description = "ARN of the EventBridge Scheduler cron triggering daily MAS/BNM crawling."
  value       = aws_scheduler_schedule.daily_crawl.arn
}

output "kms_key_arn" {
  description = "ARN of the customer-managed KMS key encrypting stateful services."
  value       = aws_kms_key.rcm.arn
}
