resource "aws_bedrock_guardrail" "rcm" {
  name                      = "rcm-${var.environment}-guardrail"
  description               = "Indirect prompt attack, PII redaction, and contextual grounding guardrail for external MAS/BNM text"
  blocked_input_messaging   = "Regulatory input blocked by security guardrail."
  blocked_outputs_messaging = "Summary output blocked pending manual compliance review."
  kms_key_arn               = aws_kms_key.rcm.arn

  content_policy_config {
    filters_config {
      input_strength  = "HIGH"
      output_strength = "NONE"
      type            = "PROMPT_ATTACK"
    }
  }

  sensitive_information_policy_config {
    pii_entities_config {
      action = "ANONYMIZE"
      type   = "EMAIL"
    }
    regexes_config {
      action      = "ANONYMIZE"
      description = "Singapore NRIC and FIN identifier pattern"
      name        = "sg_nric_fin"
      pattern     = "\\b[STFGM][0-9]{7}[A-Z]\\b"
    }
  }

  contextual_grounding_policy_config {
    filters_config {
      threshold = 0.75
      type      = "GROUNDING"
    }
    filters_config {
      threshold = 0.70
      type      = "RELEVANCE"
    }
  }
}

resource "aws_ecs_cluster" "main" {
  name = "rcm-${var.environment}-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_ecs_task_definition" "api" {
  family                   = "rcm-${var.environment}-api"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  container_definitions = jsonencode([
    {
      name                   = "api"
      image                  = var.api_image_uri
      essential              = true
      readonlyRootFilesystem = true
      portMappings = [
        {
          containerPort = 8000
          protocol      = "tcp"
        }
      ]
      environment = [
        { name = "RCM_LLM_MODE", value = "bedrock" },
        { name = "RCM_VECTOR_BACKEND", value = "pgvector" },
        { name = "RCM_BEDROCK_REGION", value = var.aws_region },
        { name = "RCM_BEDROCK_MODEL_ID", value = var.bedrock_model_id },
        { name = "RCM_BEDROCK_GUARDRAIL_ID", value = aws_bedrock_guardrail.rcm.guardrail_id },
        { name = "RCM_BEDROCK_GUARDRAIL_VERSION", value = aws_bedrock_guardrail.rcm.version }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.api.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "api"
        }
      }
    }
  ])
}

resource "aws_ecs_task_definition" "ui" {
  family                   = "rcm-${var.environment}-ui"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  container_definitions = jsonencode([
    {
      name                   = "ui"
      image                  = var.ui_image_uri
      essential              = true
      readonlyRootFilesystem = true
      portMappings = [
        {
          containerPort = 8501
          protocol      = "tcp"
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.ui.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ui"
        }
      }
    }
  ])
}

resource "aws_ecs_task_definition" "crawler" {
  family                   = "rcm-${var.environment}-crawler"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  container_definitions = jsonencode([
    {
      name                   = "crawler"
      image                  = var.api_image_uri
      essential              = true
      readonlyRootFilesystem = true
      command                = ["rcm", "demo", "--llm-mode", "bedrock"]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.crawler.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "crawler"
        }
      }
    }
  ])
}

resource "aws_ecs_service" "api" {
  name            = "rcm-${var.environment}-api"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = var.environment == "prod" ? 2 : 1
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = false
  }
}

resource "aws_ecs_service" "ui" {
  name            = "rcm-${var.environment}-ui"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.ui.arn
  desired_count   = 1
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = false
  }
}

resource "aws_scheduler_schedule" "daily_crawl" {
  name                = "rcm-${var.environment}-daily-crawl"
  schedule_expression = var.crawl_schedule_expression
  kms_key_arn         = aws_kms_key.rcm.arn

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_ecs_cluster.main.arn
    role_arn = aws_iam_role.scheduler.arn

    ecs_parameters {
      task_definition_arn = aws_ecs_task_definition.crawler.arn
      launch_type         = "FARGATE"

      network_configuration {
        subnets          = aws_subnet.private[*].id
        security_groups  = [aws_security_group.ecs.id]
        assign_public_ip = false
      }
    }
  }
}
