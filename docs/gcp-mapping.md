# GCP Architecture Mapping

The Terraform blueprint under `terraform/` targets **AWS `ap-southeast-1` (Singapore)**. Below is the equivalent Google Cloud Platform architecture in **`asia-southeast1` (Singapore)** for financial institutions standardized on GCP.

| Capability | AWS Reference (`ap-southeast-1`) | GCP Equivalent (`asia-southeast1`) | Notes |
| :--- | :--- | :--- | :--- |
| Scheduled Trigger | Amazon EventBridge Scheduler | **Cloud Scheduler** | Triggers daily/weekly crawler jobs with OIDC auth |
| Crawler Runtime | ECS Fargate Scheduled Task | **Cloud Run Jobs** | Handles PDF/HTML parsing without Lambda size/time limits |
| API & Dashboard UI | Amazon ECS Fargate (private subnets) | **Cloud Run** (internal ingress + VPC connector) | Zero-scale option in dev; min instances in prod |
| Foundation Model | Amazon Bedrock (Claude 3.5 Sonnet) | **Vertex AI** (Gemini 2.5 Pro / Claude on Vertex) | Isolated behind `ModelGateway` interface |
| Guardrails (Injection / PII / Grounding) | Amazon Bedrock Guardrails | **Model Armor** + Sensitive Data Protection | Screens external MAS/BNM PDFs/HTML for indirect prompt injection |
| Embeddings | Amazon Titan Text Embeddings v2 | Vertex AI `text-embedding-005` | Stored with `pgvector` cosine distance |
| Vector & State DB | Aurora PostgreSQL 16 Serverless v2 (`pgvector`) | **Cloud SQL for PostgreSQL** (`pgvector`) | Same `PgVectorStore` SQLAlchemy repository |
| Raw PDFs, Cache & Digests | Amazon S3 (versioned, KMS-encrypted) | **Cloud Storage** (uniform access, CMEK) | Immutable raw PDF archive + weekly digest snapshots |
| Key Management | AWS KMS (CMK, annual rotation) | **Cloud KMS** (CMEK) | Encrypts Cloud SQL, GCS, Secret Manager, and Logs |
| Audit & Observability | AWS CloudTrail + CloudWatch + SNS | **Cloud Audit Logs** + Cloud Logging Sink | Supplements SHA-256 hash-chained application audit trail |
