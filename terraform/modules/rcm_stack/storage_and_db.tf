resource "aws_s3_bucket" "access_logs" {
  # checkov:skip=CKV_AWS_144:Single-region ap-southeast-1 reference blueprint; cross-region replication omitted
  # checkov:skip=CKV2_AWS_62:Server access log sink bucket does not trigger recursive event notifications
  bucket        = "rcm-${var.environment}-access-logs-${data.aws_caller_identity.current.account_id}"
  force_destroy = var.environment == "dev"
}

resource "aws_s3_bucket_public_access_block" "access_logs" {
  bucket                  = aws_s3_bucket.access_logs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "access_logs" {
  bucket = aws_s3_bucket.access_logs.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "access_logs" {
  bucket = aws_s3_bucket.access_logs.id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.rcm.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "access_logs" {
  bucket = aws_s3_bucket.access_logs.id
  rule {
    id     = "archive-access-logs"
    status = "Enabled"
    transition {
      days          = 90
      storage_class = "GLACIER_IR"
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

resource "aws_s3_bucket" "artifacts" {
  # checkov:skip=CKV_AWS_144:Single-region ap-southeast-1 reference blueprint; cross-region replication omitted
  # checkov:skip=CKV2_AWS_62:Crawler triggers LangGraph pipeline directly via API/task rather than S3 events
  bucket        = "rcm-${var.environment}-reg-archive-${data.aws_caller_identity.current.account_id}"
  force_destroy = var.environment == "dev"

  tags = {
    Project     = "reg-change-monitor"
    Environment = var.environment
  }
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.rcm.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_logging" "artifacts" {
  bucket        = aws_s3_bucket.artifacts.id
  target_bucket = aws_s3_bucket.access_logs.id
  target_prefix = "reg-archive/"
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    id     = "archive-raw-pdfs"
    status = "Enabled"
    transition {
      days          = 90
      storage_class = "GLACIER_IR"
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

resource "aws_db_subnet_group" "aurora" {
  name       = "rcm-${var.environment}-aurora-subnets"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_rds_cluster_parameter_group" "pgvector" {
  name        = "rcm-${var.environment}-aurora-pg16"
  family      = "aurora-postgresql16"
  description = "Aurora PostgreSQL 16 parameter group supporting pgvector"

  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }

  parameter {
    name  = "log_statement"
    value = "ddl"
  }

  parameter {
    name  = "log_min_duration_statement"
    value = "1000"
  }
}

resource "aws_rds_cluster" "pgvector" {
  # checkov:skip=CKV2_AWS_8:AWS Backup vault plan is managed at account/landing-zone layer
  # checkov:skip=CKV2_AWS_27:DDL and slow-query logging enabled without dumping query payloads containing PII
  cluster_identifier                  = "rcm-${var.environment}-aurora"
  engine                              = "aurora-postgresql"
  engine_mode                         = "provisioned"
  engine_version                      = "16.4"
  database_name                       = "rcm"
  master_username                     = "rcm_admin"
  manage_master_user_password         = true
  master_user_secret_kms_key_id       = aws_kms_key.rcm.arn
  db_subnet_group_name                = aws_db_subnet_group.aurora.name
  db_cluster_parameter_group_name     = aws_rds_cluster_parameter_group.pgvector.name
  vpc_security_group_ids              = [aws_security_group.aurora.id]
  storage_encrypted                   = true
  kms_key_id                          = aws_kms_key.rcm.arn
  iam_database_authentication_enabled = true
  backup_retention_period             = 14
  copy_tags_to_snapshot               = true
  deletion_protection                 = var.deletion_protection
  skip_final_snapshot                 = var.environment == "dev"
  final_snapshot_identifier           = var.environment == "dev" ? null : "rcm-${var.environment}-final"
  enabled_cloudwatch_logs_exports     = ["postgresql"]

  serverlessv2_scaling_configuration {
    min_capacity = var.aurora_min_capacity
    max_capacity = var.aurora_max_capacity
  }

  tags = {
    Project     = "reg-change-monitor"
    Environment = var.environment
  }
}

data "aws_iam_policy_document" "rds_monitoring_assume" {
  statement {
    effect = "Allow"
    principals {
      type        = "Service"
      identifiers = ["monitoring.rds.amazonaws.com"]
    }
    actions = ["sts:AssumeRole"]
  }
}

resource "aws_iam_role" "rds_monitoring" {
  name               = "rcm-${var.environment}-rds-monitoring-role"
  assume_role_policy = data.aws_iam_policy_document.rds_monitoring_assume.json
}

resource "aws_iam_role_policy_attachment" "rds_monitoring" {
  role       = aws_iam_role.rds_monitoring.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonRDSEnhancedMonitoringRole"
}

resource "aws_rds_cluster_instance" "pgvector_writer" {
  identifier                      = "rcm-${var.environment}-aurora-writer"
  cluster_identifier              = aws_rds_cluster.pgvector.id
  instance_class                  = "db.serverless"
  engine                          = aws_rds_cluster.pgvector.engine
  engine_version                  = aws_rds_cluster.pgvector.engine_version
  auto_minor_version_upgrade      = true
  monitoring_interval             = 60
  monitoring_role_arn             = aws_iam_role.rds_monitoring.arn
  performance_insights_enabled    = true
  performance_insights_kms_key_id = aws_kms_key.rcm.arn
  publicly_accessible             = false
}
