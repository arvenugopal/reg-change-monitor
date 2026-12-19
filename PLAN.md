# Regulatory Change Monitor (`reg-change-monitor`) — Implementation Plan

> **Scope & Status:** Production-grade reference build tracking **public MAS (Singapore) and Bank Negara Malaysia (BNM) regulatory pages** and mapping changes to **synthetic internal policies**. Not a production compliance system, not connected to any real financial institution or live Jira/email server, and no cloud infrastructure is deployed (`terraform validate`, `tflint`, and `checkov` run statically in CI).

---

## 1. Architecture Overview (6-Stage Flow)

1. **Collect**: Scheduled crawler targeting public MAS (`mas.gov.sg`) and BNM (`bnm.gov.my`) pages covering circulars, notices, guidelines, and consultation papers. Strictly respects `robots.txt` (`urllib.robotparser`), enforces per-host rate limits, caches HTTP responses (`ETag` / `If-Modified-Since` + SHA-256 content hashes), and stores raw PDF/HTML artifacts with metadata (`source`, `doc_id`, `doc_type`, `url`, `version`, `published_date`, `fetched_at`, `sha256`). Runs in **`snapshot` mode** (bundled public-derived HTML/PDF fixtures) by default for deterministic local/CI runs, and supports **`live` mode** for public URL fetching.
2. **Detect**: Compares fetched document checksums against stored versions to classify **`new`**, **`changed`**, or **`unchanged`** documents. Extracts text from PDF (`pypdf`) and HTML (`beautifulsoup4`), segments into numbered clauses, and produces a **clause-level diff** (`added`, `modified`, `removed` clauses + unified diff).
3. **Understand**: Summarizes each detected change in plain language, assigns one or more regulatory domain tags (**`AML/CFT`**, **`technology risk`**, **`outsourcing`**, **`data protection`**, **`capital`**, **`conduct`**), and extracts **effective dates** and **consultation deadlines**.
4. **Map (LangGraph + Permission-Aware RAG)**: Retrieves affected sections from the firm's synthetic internal policy pack (`Postgres + pgvector`, with `LocalVectorStore` fallback for offline tests/CI). Identifies **which internal policy clauses are affected and why**, rates impact **`high` / `medium` / `low`**, and requires **dual citations** (regulation `doc_id` + clause AND internal policy `policy_id` + section + version). Screens external regulatory text through input guardrails (indirect prompt injection + PII redaction) before drafting.
5. **Act (Jira Mock + Human Approval Gate)**: Creates remediation tickets for policy owners via a **Jira mock adapter** with `due_date` derived from the effective date (or consultation deadline). **`high`-impact changes are held in `awaiting_approval` state** and cannot dispatch a Jira ticket until a **compliance officer explicitly approves** (rejections record rationale with zero ticket sent).
6. **Report**: Compiles a **weekly digest email (mock)** (HTML + plain text stored in DB/outbox) and serves a **Streamlit dashboard** showing open changes, tags, impact breakdown, policy owners, upcoming deadlines, pending compliance officer approvals, Jira mock tickets, and audit chain integrity.

---

## 2. Repository Layout

```text
reg-change-monitor/
├── PLAN.md
├── README.md                            # Description, Objective, Mermaid arch, MAS/BNM sources, monthly cost, threat model, 3-min demo
├── pyproject.toml                       # Package, pytest, ruff, mypy, bandit config
├── Dockerfile.api                       # FastAPI backend & scheduled crawler container (non-root)
├── Dockerfile.ui                        # Streamlit dashboard & approval workbench container (non-root)
├── docker-compose.yml                   # Local demo: postgres (pgvector/pg16) + api + ui (mock LLM, snapshot crawler)
├── .dockerignore
├── .gitignore
├── .github/
│   └── workflows/
│       └── ci.yml                       # ruff, mypy, bandit, pip-audit, pytest, 30-case eval gate, Docker build, TF validate/tflint/checkov
├── config/
│   ├── settings.yaml                    # Rate limits, robots.txt enforcement, cache TTL, top_k, Bedrock ap-southeast-1 config
│   ├── sources.yaml                     # Public MAS & BNM endpoints (circulars, notices, guidelines, consultation papers)
│   └── eval_thresholds.yaml             # CI gate thresholds for 30 real past MAS & BNM changes
├── data/
│   ├── internal_policies/               # Synthetic internal bank policies (owner, version, review_date, sections)
│   │   ├── aml_cft_policy.md
│   │   ├── technology_risk_policy.md
│   │   ├── outsourcing_risk_policy.md
│   │   ├── data_protection_policy.md
│   │   ├── capital_liquidity_policy.md
│   │   └── market_conduct_policy.md
│   └── reg_snapshots/                   # Cached v1/v2 HTML & PDF fixtures for offline deterministic Collect + Detect demos
│       ├── manifest.json
│       ├── mas_trm_2021_v1.pdf          # Generated reproducibly by scripts/generate_demo_snapshots.py
│       ├── mas_trm_amendment_v2.pdf     # Updated clauses triggering clause-level diff + high-impact mapping
│       ├── mas_626_circular_v1.html
│       ├── bnm_rmit_2023_v1.pdf
│       ├── bnm_rmit_amendment_v2.pdf
│       └── bnm_aml_exposure_draft_v1.html
├── docs/
│   └── gcp-mapping.md                   # Cloud Scheduler, Cloud Run, Vertex AI + Model Armor, Cloud SQL (pgvector), GCS, Cloud Audit Logs
├── evals/
│   └── reg_changes_30.json              # 30 real historical MAS (~15) & BNM (~15) changes (verified titles, refs, tags, policy mappings, dates)
├── scripts/
│   └── generate_demo_snapshots.py       # Builds deterministic v1/v2 PDF/HTML fixtures for snapshot crawler demo & tests
├── src/
│   └── rcm/
│       ├── __init__.py
│       ├── config.py                    # Pydantic YAML + RCM_* env settings loader
│       ├── models.py                    # RegDocument, ClauseDiff, RegChange, PolicyChunk, PolicyMapping, Ticket, DigestReport, AuditEntry
│       ├── cli.py                       # CLI: crawl, run-pipeline, eval, digest
│       ├── collector/
│       │   ├── crawler.py               # robots.txt checker, per-host rate limiter, ETag/hash HTTP cache, live + snapshot modes
│       │   └── extractor.py             # HTML (BeautifulSoup) & PDF (pypdf) text extraction + numbered clause splitter
│       ├── diff/
│       │   └── clause_diff.py           # New vs changed version detector + structured clause-level diff (added/modified/removed)
│       ├── rag/
│       │   ├── ingest.py                # Section-aware internal policy loader (owner, version, review_date)
│       │   ├── embeddings.py            # Deterministic 384-dim LocalHashEmbedder + optional Bedrock Titan v2 embedder
│       │   └── store.py                 # VectorStore protocol: PgVectorStore (Postgres + pgvector) + LocalVectorStore
│       ├── llm/
│       │   └── gateway.py               # Input guardrail (indirect prompt injection + PII redaction), mock synthesizer, Bedrock + Guardrails
│       ├── agents/
│       │   └── workflow.py              # LangGraph state graph: detect -> guard -> understand -> map -> impact -> act/queue -> audit
│       ├── actions/
│       │   ├── jira_mock.py             # Mock Jira issue adapter with effective-date due dates & compliance approval gate
│       │   └── digest.py                # Weekly digest email mock generator (HTML + plain text)
│       ├── storage/
│       │   ├── db.py                    # SQLAlchemy models (documents, changes, mappings, tickets, digests, audit_log)
│       │   └── audit.py                 # Append-only SHA-256 hash-chained audit logger + verifier
│       ├── eval/
│       │   └── runner.py                # 30-case MAS/BNM evaluator (tag accuracy, mapping precision, missed changes, citation correctness)
│       ├── api/
│       │   └── app.py                   # FastAPI backend (crawl, changes, mappings, approve/reject, tickets, digest, audit verify)
│       └── ui/
│           └── app.py                   # Streamlit dashboard (open changes, owners, deadlines, diff viewer, approvals, digest)
├── terraform/
│   ├── .tflint.hcl
│   ├── modules/
│   │   └── rcm_stack/
│   │       ├── versions.tf
│   │       ├── variables.tf
│   │       ├── kms.tf                   # CMK with annual rotation
│   │       ├── vpc.tf                   # Private subnets (explicit AZs), flow logs, least-privilege SGs
│   │       ├── storage_and_db.tf        # KMS S3 (raw PDFs, cache, digests, access logs, lifecycle) + Aurora PG16 Serverless v2 (pgvector)
│   │       ├── observability.tf         # KMS CloudWatch Logs, multi-region CloudTrail, KMS SNS alerts
│   │       ├── iam.tf                   # Least-privilege ECS task/execution, EventBridge Scheduler, and RDS monitoring roles
│   │       ├── compute_and_scheduler.tf # ECS Fargate (API, UI, crawler task), EventBridge Scheduler, Bedrock Guardrail
│   │       └── outputs.tf
│   └── environments/
│       ├── dev/main.tf
│       └── prod/main.tf
└── tests/
    ├── conftest.py
    ├── unit/
    │   ├── test_collector_and_diff.py
    │   ├── test_rag_and_guardrails.py
    │   ├── test_workflow_and_approval.py
    │   └── test_digest_and_audit.py
    └── integration/
        ├── test_api_e2e.py
        └── test_eval_30.py
```

---

## 3. Core Contracts & Guardrails

- **Six canonical regulatory tags:** `AML/CFT`, `technology risk`, `outsourcing`, `data protection`, `capital`, `conduct`.
- **Crawler safety:**
  - Mandatory `robots.txt` check before any live HTTP request (`respect_robots_txt: true`).
  - Domain allow-list (`www.mas.gov.sg`, `www.bnm.gov.my`) to prevent SSRF.
  - Per-host minimum request interval (`>= 2.0s` default) and `ETag` / `If-Modified-Since` conditional GET caching.
  - Raw PDF/HTML stored immutably with SHA-256 digest and metadata manifest.
- **Dual-citation mapping (`PolicyMapping`):** Every mapped change must cite **both** `(reg_doc_id, reg_clause)` and `(policy_id, policy_section, policy_version)`, plus plain-language rationale and impact (`high` | `medium` | `low`).
- **Impact & approval policy:**
  - `high`: mandatory compliance obligation with binding effective date, AML/CFT/capital/cyber-resilience/outsourcing rule change, or deleted/strengthened control threshold → **`status = awaiting_approval`**. Compliance officer approval is required before Jira mock ticket creation.
  - `medium`: consultation paper, guideline clarification, or partial internal policy gap → ticket queued/created directly with owner and deadline (`consultation_deadline` or `effective_date`).
  - `low`: editorial/minor reference update → logged and surfaced in weekly digest; optional low-priority ticket.
- **Audit trail (`AuditEntry`):** Append-only SHA-256 hash chain (`prev_hash -> entry_hash`) capturing `event_type` (`detection`, `summary`, `mapping`, `approval`, `rejection`, `ticket_created`, `digest_sent`), `doc_id`, `sources_used`, `model_id`, `guardrail_status`, `actor`, `payload_summary`, and `timestamp`.

---

## 4. 30-Case Historical Evaluation Suite (`evals/reg_changes_30.json`)

- **15 real past MAS instruments** (e.g., MAS Notice 626 AML/CFT amendments, Notice 626A, Notice 637 capital/Basel III, Notice 644/TRM Guidelines 2021, Outsourcing Guidelines & Notice 658, Cyber Hygiene Notice PSN06/655, Fair Dealing Guidelines, Payment Services Act notices, Project Orchid / Digital Payment Token consultations, MAS PDPA/data governance circulars).
- **15 real past BNM instruments** (e.g., BNM AML/CFT & Targeted Financial Sanctions Policy Document, RMiT 2023 update, Outsourcing Policy Document, Electronic Money / Digital Banking licensing framework, Capital Adequacy Framework, Management of Customer Information & Permitted Disclosures, Fair Treatment of Financial Consumers, Operational Risk / BCM Policy Document, Climate Risk Management & Scenario Analysis, Exposure Drafts on Cloud/Third-Party Risk & Fraud).
- Exact public titles, reference numbers, publication/effective dates, and URLs will be **verified via web search in Step 1** before writing `evals/reg_changes_30.json` so every entry reflects genuine historical regulatory publications.

**Metrics & CI Gate (`config/eval_thresholds.yaml`):**
- `tag_accuracy >= 0.90`
- `mapping_precision >= 0.85`
- `missed_change_rate <= 0.05` (target `0.00`)
- `citation_correctness >= 0.90`
- `date_extraction_accuracy >= 0.90`
- `high_impact_approval_gate_pass == 1.00` (zero unapproved high-impact tickets dispatched)

---

## 5. Step-by-Step Build Plan (Tests After Each Step)

1. **Step 1 — Bootstrap, Verified 30-Case Eval Set & Synthetic Policies:** Init git repo (`Venugopal A.R.`), write `pyproject.toml`, config files (`settings.yaml`, `sources.yaml`, `eval_thresholds.yaml`), 6 synthetic internal policies, `scripts/generate_demo_snapshots.py` (v1/v2 PDF & HTML snapshots), and verify exact public metadata for the 30 real historical MAS & BNM changes in `evals/reg_changes_30.json`. Commit.
2. **Step 2 — Collector, Extractor & Clause-Level Diff Engine:** Implement `models.py`, `collector/{crawler,extractor}.py` (`robots.txt`, rate limiter, domain allow-list, cache, PDF/HTML clause splitter), and `diff/clause_diff.py` (`new`/`changed`/`unchanged` + clause diff). Run `pytest`, `ruff`, `mypy`, commit.
3. **Step 3 — RAG Store, Guardrails, LangGraph Agent, Jira Mock, Digest & Audit Log:** Implement `rag/`, `llm/gateway.py` (indirect prompt injection + PII redaction, mock + Bedrock Guardrails), `storage/{db,audit}.py` (SHA-256 chain), `actions/{jira_mock,digest}.py`, and `agents/workflow.py` (LangGraph). Run unit tests, `ruff`, `mypy`, commit.
4. **Step 4 — FastAPI Backend, Streamlit Dashboard, CLI & 30-Case Eval Gate:** Implement `api/app.py`, `ui/app.py`, `cli.py`, and `eval/runner.py`. Run unit + integration tests, 30-case eval CI gate, `ruff`, `mypy`, and `bandit`, commit.
5. **Step 5 — Docker Compose, AWS Terraform (`dev`/`prod`), GCP Mapping, CI & README:** Create `Dockerfile.api`, `Dockerfile.ui`, `docker-compose.yml`, `.github/workflows/ci.yml`, `terraform/`, `docs/gcp-mapping.md`, and complete `README.md`. Verify locally, publish to `arvenugopal/reg-change-monitor` as `Venugopal A.R.`, and confirm all GitHub Actions jobs pass (`ruff`, `mypy`, `bandit`, `pip-audit`, `pytest`, 30-case eval gate, Docker builds, `terraform validate`, `tflint`, `checkov`).

---

## 6. Constraints

- Public regulator pages (and local cached fixtures derived for offline demo) plus **synthetic internal policies only**; zero real firm data or secrets.
- Every commit authored solely as `Venugopal A.R. <venugopal.ar@gmail.com>`. Zero AI co-author trailers or "generated by/with" text anywhere.
- Never run `terraform apply` or deploy cloud infrastructure.
- Label clearly as a **production-grade reference build with synthetic internal policies**, never "in production".
