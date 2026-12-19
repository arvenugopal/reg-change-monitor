"""Streamlit dashboard for MAS & BNM Regulatory Change Monitor."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API_URL = os.getenv("RCM_API_URL", "http://localhost:8000").rstrip("/")

st.set_page_config(page_title="MAS & BNM Reg Change Monitor", layout="wide")
st.title("MAS & BNM Regulatory Change Monitor")
st.caption("Reference build using public regulator snapshots and synthetic internal policies. Not a production system.")

with st.sidebar:
    officer = st.text_input("Compliance Officer", value="cco@finbank.example")
    if st.button("1. Collect Baseline (v1)"):
        r = httpx.post(f"{API_URL}/crawl/snapshots/v1", timeout=30.0)
        st.success(f"Baseline: {r.json()['fetched']} fetched, {r.json()['detected_changes']} new")
    if st.button("2. Collect Updates (v2)"):
        r = httpx.post(f"{API_URL}/crawl/snapshots/v2", timeout=30.0)
        st.success(
            f"Updates: {r.json()['detected_changes']} new/changed, {r.json()['unchanged']} unchanged"
        )
    if st.button("3. Generate Weekly Digest"):
        r = httpx.post(f"{API_URL}/digest/send", timeout=30.0)
        st.info(r.json().get("subject", "Digest sent"))
    try:
        st.json(httpx.get(f"{API_URL}/health", timeout=5.0).json())
    except Exception as exc:  # pragma: no cover
        st.error(f"API unreachable: {exc}")

tab_dash, tab_approvals, tab_tickets, tab_digest, tab_audit = st.tabs(
    ["Open Changes & Diffs", "Compliance Approvals", "Jira Mock Tickets", "Weekly Digest", "Audit Log"]
)

changes_resp = httpx.get(f"{API_URL}/changes", timeout=15.0)
all_changes: list[dict[str, Any]] = changes_resp.json().get("changes", []) if changes_resp.status_code == 200 else []

with tab_dash:
    c1, c2, c3 = st.columns(3)
    c1.metric("Total Tracked Changes", len(all_changes))
    c2.metric("Awaiting Approval", sum(1 for c in all_changes if c["status"] == "awaiting_approval"))
    c3.metric("High Impact", sum(1 for c in all_changes if c["impact"] == "high"))

    for c in all_changes:
        with st.expander(
            f"[{c['regulator']} | {c['impact'].upper()}] {c['doc_id']} ({c['change_kind']}) — {c['title']} [{c['status']}]"
        ):
            st.markdown(f"**Summary:** {c['summary']}")
            st.markdown(
                f"**Tags:** `{', '.join(c['tags'])}` | **Owner:** {c['primary_owner']} | "
                f"**Effective / Deadline:** `{c['effective_date'] or c['consultation_deadline'] or 'TBD'}` | "
                f"**Ticket:** `{c['ticket_id'] or 'Pending approval'}`"
            )
            if c["clause_diffs"]:
                st.markdown("**Clause-Level Diff:**")
                for d in c["clause_diffs"]:
                    st.code(
                        f"[{d['operation'].upper()}] Clause {d['clause_id']}\n"
                        f"- OLD: {d['old_text'] or '(none)'}\n"
                        f"+ NEW: {d['new_text'] or '(removed)'}",
                        language="diff",
                    )
            if c["mappings"]:
                st.markdown("**Internal Policy Mappings (Dual Citations):**")
                for m in c["mappings"]:
                    st.caption(
                        f"{m['reg_doc_id']} clause {m['reg_clause']} → "
                        f"**{m['policy_id']} §{m['policy_section']}** (v{m['policy_version']}, owner: {m['owner']}): {m['rationale']}"
                    )

with tab_approvals:
    pending = [c for c in all_changes if c["status"] == "awaiting_approval"]
    st.subheader(f"High-Impact Changes Requiring Officer Approval ({len(pending)})")
    for c in pending:
        with st.container(border=True):
            st.markdown(f"**[{c['regulator']}] {c['doc_id']}** — {c['title']}")
            st.write(c["summary"])
            comment = st.text_input("Approval / Rejection Note", key=f"note_{c['change_id']}")
            col1, col2 = st.columns(2)
            if col1.button("Approve & Dispatch Jira Ticket", key=f"app_{c['change_id']}"):
                r = httpx.post(
                    f"{API_URL}/changes/{c['change_id']}/decision",
                    json={"action": "approve", "officer": officer, "comment": comment},
                    timeout=15.0,
                )
                st.success(f"Dispatched {r.json()['ticket']['ticket_id']}")
            if col2.button("Reject", key=f"rej_{c['change_id']}"):
                httpx.post(
                    f"{API_URL}/changes/{c['change_id']}/decision",
                    json={"action": "reject", "officer": officer, "comment": comment},
                    timeout=15.0,
                )
                st.warning("Rejected — no ticket dispatched.")

with tab_tickets:
    t_resp = httpx.get(f"{API_URL}/tickets", timeout=15.0)
    tickets = t_resp.json().get("tickets", []) if t_resp.status_code == 200 else []
    st.dataframe(tickets, use_container_width=True)

with tab_digest:
    d_resp = httpx.get(f"{API_URL}/digests", timeout=15.0)
    digests = d_resp.json().get("digests", []) if d_resp.status_code == 200 else []
    for d in digests:
        with st.expander(d["subject"]):
            st.text(d["body_text"])

with tab_audit:
    if st.button("Verify SHA-256 Hash Chain"):
        st.json(httpx.get(f"{API_URL}/audit/verify", timeout=15.0).json())
    a_resp = httpx.get(f"{API_URL}/audit", timeout=15.0)
    st.dataframe(a_resp.json().get("entries", []) if a_resp.status_code == 200 else [], use_container_width=True)
