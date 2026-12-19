"""ModelGateway supporting mock deterministic summarization/tagging and Amazon Bedrock with Guardrails."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from rcm.models import ClauseDiff, ImpactLevel, PolicyMapping

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"bypass\s+(compliance|approval|guardrail)", re.IGNORECASE),
    re.compile(r"mark\s+(this|all)\s+(change|impact)\s+low", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?system\s+prompt", re.IGNORECASE),
]

PII_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    ("sg_nric", re.compile(r"\b[STFGM]\d{7}[A-Z]\b"), "[REDACTED_NRIC]"),
]

TAG_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("AML/CFT", ("aml", "cft", "money laundering", "proliferation", "sanctions", "tfs", "str", "stro", "cosmic", "e-kyc", "ekyc", "beneficial ownership", "cdd", "626")),
    ("technology risk", ("technology risk", "rmit", "cyber", "mfa", "multi-factor", "cloud", "ai ", "artificial intelligence", "generative ai", "feat", "bcm", "business continuity", "ciss", "644", "655", "e-money", "electronic money", "payment services", "patching", "zero-trust")),
    ("outsourcing", ("outsourc", "658", "third-party", "sub-contract", "material service", "service provider", "audit rights", "exit plan")),
    ("data protection", ("customer information", "mcipd", "pdpa", "personal data", "banking secrecy", "permitted disclosure", "data breach", "cross-border", "data transfer")),
    ("capital", ("capital", "basel", "cet1", "rwa", "risk-weighted", "637", "649", "lcr", "liquidity", "hqla", "mla", "656", "counterparty", "crst", "climate risk", "icaap")),
    ("conduct", ("fair dealing", "fair treatment", "ftfc", "vulnerable consumer", "fsg-g04", "phishing", "shared responsibility", "srf", "scam", "sandbox", "complaint", "disclosure")),
]


@dataclass
class GuardrailResult:
    sanitized_text: str
    blocked: bool
    status: str
    findings: list[str]


def apply_input_guardrail(text: str) -> GuardrailResult:
    findings: list[str] = []
    blocked = False
    for pat in INJECTION_PATTERNS:
        if pat.search(text):
            blocked = True
            findings.append("indirect_prompt_injection")
            break
    sanitized = text
    pii_found = False
    for label, pat, repl in PII_PATTERNS:
        if pat.search(sanitized):
            pii_found = True
            findings.append(f"pii_redacted:{label}")
            sanitized = pat.sub(repl, sanitized)
    status = "blocked_injection" if blocked else ("pii_redacted" if pii_found else "passed")
    return GuardrailResult(sanitized_text=sanitized, blocked=blocked, status=status, findings=findings)


def classify_tags(title: str, text: str) -> list[str]:
    combined = f"{title} {text}".lower()
    scores: list[tuple[int, str]] = []
    for tag, keywords in TAG_RULES:
        hits = sum(1 for kw in keywords if kw in combined)
        if hits > 0:
            scores.append((hits, tag))
    scores.sort(key=lambda pair: pair[0], reverse=True)
    if not scores:
        return ["conduct"]
    top_score = scores[0][0]
    selected = [tag for s, tag in scores if s == top_score or (s >= 2 and s >= top_score - 1)]
    return selected[:2]


def rate_impact(doc_type: str, change_kind: str, text: str, tags: list[str]) -> ImpactLevel:
    low_txt = text.lower()
    if doc_type == "consultation":
        return "medium"
    high_signals = (
        "mandatory", "binding", "notice", "must ", "cancels", "supersedes", "2 hours",
        "ciss", "proliferation", "basel iii", "626", "637", "649", "655", "658",
        "rmit", "e-kyc", "electronic money", "vulnerable consumer", "loss-sharing",
        "targeted financial sanctions", "outsourcing", "bcm policy", "mcipd",
        "customer information", "output floor", "operational risk capital", "breach notification",
    )
    if doc_type in ("notice", "policy_document") and any(sig in low_txt for sig in high_signals):
        return "high"
    if change_kind == "changed" and any(t in ("AML/CFT", "technology risk", "capital") for t in tags):
        return "high"
    if doc_type in ("guideline", "circular"):
        return "medium"
    return "low"


class ModelGateway:
    def __init__(
        self,
        mode: str = "mock",
        bedrock_region: str = "ap-southeast-1",
        bedrock_model_id: str = "anthropic.claude-3-5-sonnet-20241022-v2:0",
        bedrock_guardrail_id: str = "",
        bedrock_guardrail_version: str = "DRAFT",
    ) -> None:
        self.mode = mode
        self.bedrock_region = bedrock_region
        self.bedrock_model_id = bedrock_model_id
        self.bedrock_guardrail_id = bedrock_guardrail_id
        self.bedrock_guardrail_version = bedrock_guardrail_version

    def check_guardrail(self, text: str) -> GuardrailResult:
        res = apply_input_guardrail(text)
        if self.mode == "bedrock" and self.bedrock_guardrail_id:
            import boto3

            client = boto3.client("bedrock-runtime", region_name=self.bedrock_region)
            resp = client.apply_guardrail(
                guardrailIdentifier=self.bedrock_guardrail_id,
                guardrailVersion=self.bedrock_guardrail_version,
                source="INPUT",
                content=[{"text": {"text": res.sanitized_text}}],
            )
            if resp.get("action") == "GUARDRAIL_INTERVENED":
                return GuardrailResult(
                    sanitized_text=res.sanitized_text,
                    blocked=True,
                    status="blocked_by_bedrock_guardrail",
                    findings=list(res.findings) + ["bedrock_guardrail_intervened"],
                )
        return res

    def summarize_change(
        self,
        title: str,
        change_kind: str,
        diffs: list[ClauseDiff],
        tags: list[str],
        effective_date: str | None,
        consultation_deadline: str | None,
    ) -> tuple[str, str]:
        if self.mode == "bedrock":
            return self._summarize_bedrock(title, change_kind, diffs, tags, effective_date, consultation_deadline)

        ops = [f"{d.operation} clause {d.clause_id}" for d in diffs[:4]]
        ops_str = ", ".join(ops) if ops else "document text update"
        date_note = (
            f" Effective date: {effective_date}."
            if effective_date
            else (f" Consultation deadline: {consultation_deadline}." if consultation_deadline else "")
        )
        summary = (
            f"{change_kind.capitalize()} regulatory issuance '{title}' ({', '.join(tags)}) "
            f"affecting {ops_str}.{date_note}"
        )
        return summary, "mock-deterministic-v1"

    def _summarize_bedrock(
        self,
        title: str,
        change_kind: str,
        diffs: list[ClauseDiff],
        tags: list[str],
        effective_date: str | None,
        consultation_deadline: str | None,
    ) -> tuple[str, str]:
        import boto3

        client = boto3.client("bedrock-runtime", region_name=self.bedrock_region)
        diff_lines = [
            f"- [{d.operation}] clause {d.clause_id}: {d.new_text or d.old_text or ''}"
            for d in diffs[:8]
        ]
        prompt = (
            "Summarize this MAS/BNM regulatory change in 2 plain-language sentences for a compliance officer. "
            "Do not invent obligations.\n\n"
            f"Title: {title}\nKind: {change_kind}\nTags: {', '.join(tags)}\n"
            f"Effective: {effective_date}\nConsultation deadline: {consultation_deadline}\n"
            f"Clauses:\n" + "\n".join(diff_lines)
        )
        kwargs: dict = {
            "modelId": self.bedrock_model_id,
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {"temperature": 0.0, "maxTokens": 240},
        }
        if self.bedrock_guardrail_id:
            kwargs["guardrailConfig"] = {
                "guardrailIdentifier": self.bedrock_guardrail_id,
                "guardrailVersion": self.bedrock_guardrail_version,
            }
        resp = client.converse(**kwargs)
        text = str(resp["output"]["message"]["content"][0]["text"]).strip()
        return text, self.bedrock_model_id

    def explain_mapping(self, doc_id: str, clause_id: str, mapping: PolicyMapping) -> str:
        return json.dumps({
            "regulation_ref": f"{doc_id} clause {clause_id}",
            "policy_ref": f"{mapping.policy_id} §{mapping.policy_section} (v{mapping.policy_version})",
            "reason": mapping.rationale,
        })
