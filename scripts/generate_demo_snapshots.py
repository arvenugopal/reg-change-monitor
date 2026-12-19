"""Generate deterministic local regulatory PDF/HTML snapshot fixtures for offline demos and tests."""

from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "reg_snapshots"


def _write_pdf(path: Path, title: str, lines: list[str]) -> None:
    c = canvas.Canvas(str(path), pagesize=LETTER)
    _, height = LETTER
    c.setFont("Helvetica-Bold", 13)
    c.drawString(50, height - 55, title)
    c.setFont("Helvetica", 9.5)
    y = height - 85
    for line in lines:
        c.drawString(50, y, line)
        y -= 20
        if y < 60:
            c.showPage()
            c.setFont("Helvetica", 9.5)
            y = height - 55
    c.save()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. MAS Notice 626 (v1 -> v2 changed PDF)
    _write_pdf(
        OUT_DIR / "mas_626_v1.pdf",
        "MAS Notice 626 — AML/CFT Prevention (Synthetic Clause Excerpt v1)",
        [
            "Document ID: MAS-626 | Regulator: MAS | Effective Date: 2024-04-01",
            "1.1 Customer Due Diligence: Banks must verify customer identity and beneficial ownership prior to onboarding.",
            "1.2 Sanctions Screening: Banks must screen customers against UN and MAS sanctions lists.",
            "1.3 Suspicious Transaction Reporting: Banks must file STRs with STRO promptly upon detecting red flags.",
        ],
    )
    _write_pdf(
        OUT_DIR / "mas_626_v2.pdf",
        "MAS Notice 626 — AML/CFT & Proliferation Financing (Synthetic Clause Excerpt v2)",
        [
            "Document ID: MAS-626 | Regulator: MAS | Effective Date: 2025-07-01",
            "1.1 Customer Due Diligence: Banks must verify customer identity, beneficial ownership, and proliferation financing risks prior to onboarding.",
            "1.2 Sanctions Screening: Banks must screen customers and counterparties in real time against UN, MAS, and proliferation financing lists.",
            "1.3 Suspicious Transaction Reporting: Banks must file STRs with STRO promptly upon detecting red flags.",
            "1.4 Information Sharing Integration: Participating banks must integrate COSMIC red-flag alerts into risk ratings and ongoing monitoring.",
        ],
    )

    # 2. BNM RMiT (v1 -> v2 changed PDF)
    _write_pdf(
        OUT_DIR / "bnm_rmit_v1.pdf",
        "BNM RMiT Policy Document (Synthetic Clause Excerpt v1)",
        [
            "Document ID: BNM-RMIT | Regulator: BNM | Effective Date: 2020-06-19",
            "2.1 Technology Risk Governance: The Board must approve the institution technology risk appetite statement.",
            "2.2 Cloud Services: Institutions must consult BNM prior to adopting public cloud for critical systems.",
            "2.3 Cyber Incident Response: Institutions must notify BNM promptly following a confirmed cyber incident.",
        ],
    )
    _write_pdf(
        OUT_DIR / "bnm_rmit_v2.pdf",
        "BNM RMiT Policy Document — Updated Cyber & Cloud Controls (Synthetic Clause Excerpt v2)",
        [
            "Document ID: BNM-RMIT | Regulator: BNM | Effective Date: 2023-06-01",
            "2.1 Technology Risk Governance: The Board must approve the institution technology risk appetite statement and zero-trust roadmap.",
            "2.2 Cloud Services: Institutions must complete cloud risk assessments and notify BNM for subsequent critical cloud workloads.",
            "2.3 Cyber Incident Response: Institutions must notify BNM within 2 hours via CISS following a critical cyber incident.",
            "2.4 Multi-Factor Authentication: Phishing-resistant multi-factor authentication is mandatory for privileged access and remote administration.",
        ],
    )

    # 3. MAS Consultation Paper on AI Risk Management (new HTML)
    (OUT_DIR / "mas_p017_2025.html").write_text(
        """<!doctype html>
<html><head><title>MAS Consultation Paper P017-2025 — Guidelines on AI Risk Management</title></head>
<body>
<h1>MAS Consultation Paper P017-2025: Guidelines on AI Risk Management</h1>
<p>Document ID: MAS-P017-2025 | Regulator: MAS | Consultation Deadline: 2026-01-31</p>
<p>3.1 Governance and Oversight: Financial institutions should establish board-approved AI governance, FEAT accountability, and risk taxonomies.</p>
<p>3.2 Lifecycle Controls: High-materiality AI and Generative AI models require independent validation, drift monitoring, and human oversight.</p>
<p>3.3 Third-Party AI Oversight: Outsourcing risk assessments must explicitly cover foundation model providers and external data dependencies.</p>
</body></html>
""",
        encoding="utf-8",
    )

    # 4. BNM Fair Treatment of Financial Consumers (new HTML)
    (OUT_DIR / "bnm_ftfc_2024.html").write_text(
        """<!doctype html>
<html><head><title>BNM Policy Document — Fair Treatment of Financial Consumers (2024)</title></head>
<body>
<h1>BNM Policy Document: Fair Treatment of Financial Consumers</h1>
<p>Document ID: BNM-FTFC-2024 | Regulator: BNM | Effective Date: 2025-03-01</p>
<p>4.1 Vulnerable Consumers: Financial service providers must implement tailored support and equitable access for elderly and disabled consumers.</p>
<p>4.2 Transparent Disclosures: Fee structures, terms, and product risks must be disclosed in clear plain language prior to onboarding.</p>
</body></html>
""",
        encoding="utf-8",
    )

    # 5. MAS Notice 658 Outsourcing (unchanged fixture)
    _write_pdf(
        OUT_DIR / "mas_658_outsourcing.pdf",
        "MAS Notice 658 — Management of Outsourced Relevant Services (Synthetic Excerpt)",
        [
            "Document ID: MAS-658 | Regulator: MAS | Effective Date: 2024-12-11",
            "5.1 Outsourcing Register: Banks must maintain a register of all material outsourced relevant services.",
            "5.2 Audit Rights: Material outsourcing contracts must include regulator audit and inspection access clauses.",
        ],
    )

    manifest = [
        {
            "doc_id": "MAS-626",
            "regulator": "MAS",
            "doc_type": "notice",
            "title": "MAS Notice 626 — AML/CFT Prevention (Banks)",
            "url": "https://www.mas.gov.sg/regulation/notices/notice-626",
            "published_date": "2025-06-30",
            "v1_file": "mas_626_v1.pdf",
            "v2_file": "mas_626_v2.pdf",
            "version": "2025-07",
        },
        {
            "doc_id": "BNM-RMIT",
            "regulator": "BNM",
            "doc_type": "policy_document",
            "title": "BNM Risk Management in Technology (RMiT)",
            "url": "https://www.bnm.gov.my/-/rmit",
            "published_date": "2023-06-01",
            "v1_file": "bnm_rmit_v1.pdf",
            "v2_file": "bnm_rmit_v2.pdf",
            "version": "2023-06",
        },
        {
            "doc_id": "MAS-P017-2025",
            "regulator": "MAS",
            "doc_type": "consultation",
            "title": "MAS Consultation Paper P017-2025 — AI Risk Management Guidelines",
            "url": "https://www.mas.gov.sg/publications/consultations",
            "published_date": "2025-11-13",
            "v1_file": None,
            "v2_file": "mas_p017_2025.html",
            "version": "2025-11",
        },
        {
            "doc_id": "BNM-FTFC-2024",
            "regulator": "BNM",
            "doc_type": "policy_document",
            "title": "BNM Fair Treatment of Financial Consumers Policy Document",
            "url": "https://www.bnm.gov.my/policy-documents",
            "published_date": "2024-03-27",
            "v1_file": None,
            "v2_file": "bnm_ftfc_2024.html",
            "version": "2024-03",
        },
        {
            "doc_id": "MAS-658",
            "regulator": "MAS",
            "doc_type": "notice",
            "title": "MAS Notice 658 — Management of Outsourced Relevant Services",
            "url": "https://www.mas.gov.sg/regulation/notices/notice-658",
            "published_date": "2023-12-11",
            "v1_file": "mas_658_outsourcing.pdf",
            "v2_file": "mas_658_outsourcing.pdf",
            "version": "2024-12",
        },
    ]
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Generated demo snapshots in {OUT_DIR}")


if __name__ == "__main__":
    main()
