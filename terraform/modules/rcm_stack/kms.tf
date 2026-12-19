data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "kms_policy" {
  # checkov:skip=CKV_AWS_109:KMS resource policy must delegate key administration to account root via resource "*"
  # checkov:skip=CKV_AWS_111:KMS resource policy restricts write actions to account root principal inside key policy scope
  # checkov:skip=CKV_AWS_356:AWS KMS resource policies require resources = ["*"] to reference the key itself
  statement {
    sid    = "EnableRootAccountAdministration"
    effect = "Allow"
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
    actions   = ["kms:*"]
    resources = ["*"]
  }

  statement {
    sid    = "AllowCloudWatchLogsEncryption"
    effect = "Allow"
    principals {
      type        = "Service"
      identifiers = ["logs.${var.aws_region}.amazonaws.com"]
    }
    actions = [
      "kms:Encrypt",
      "kms:Decrypt",
      "kms:ReEncrypt*",
      "kms:GenerateDataKey*",
      "kms:DescribeKey",
    ]
    resources = ["*"]
    condition {
      test     = "ArnLike"
      variable = "kms:EncryptionContext:aws:logs:arn"
      values   = ["arn:aws:logs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:log-group:*"]
    }
  }

  statement {
    sid    = "AllowAuditAndSchedulerEncryption"
    effect = "Allow"
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com", "sns.amazonaws.com", "scheduler.amazonaws.com"]
    }
    actions = [
      "kms:GenerateDataKey*",
      "kms:DescribeKey",
      "kms:Decrypt",
      "kms:Encrypt",
    ]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_kms_key" "rcm" {
  description             = "CMK for Regulatory Change Monitor (${var.environment})"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  policy                  = data.aws_iam_policy_document.kms_policy.json

  tags = {
    Project     = "reg-change-monitor"
    Environment = var.environment
  }
}

resource "aws_kms_alias" "rcm" {
  name          = "alias/rcm-${var.environment}"
  target_key_id = aws_kms_key.rcm.key_id
}
