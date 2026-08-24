"""
NetSage AI — Production Streamlit dashboard.

Run locally:  streamlit run app.py
Live demo:    deploy to Streamlit Community Cloud (see README.md)

Tabs:
  1. Live Interactive Troubleshooter
  2. Responsible AI Reviewer Log
  3. Metrics & Visualizations
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from database import (
    export_audit_log_json,
    export_metrics_csv,
    export_metrics_json,
    export_reviews_csv,
    export_reviews_json,
    get_db,
)
from engine import get_case, load_cases, run_diagnosis_pipeline, submit_review
from rule_checker import format_report, run_all_checks

load_dotenv()

ROOT = Path(__file__).parent
EXPORT_DIR = ROOT / "data" / "exports"

st.set_page_config(
    page_title="NetSage AI",
    page_icon="N",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.title("NetSage AI")
    st.caption("Cisco lab troubleshooting with human review")
    db = get_db()
    metrics = db.aggregate_metrics()
    st.metric("Cases indexed", metrics["case_count"])
    st.metric("Reviews logged", metrics["total_logged_reviews"])
    backend = os.getenv("NETSAGE_DB_BACKEND", "sqlite")
    st.text(f"DB: {backend}")
    api_status = "configured" if os.getenv("OPENAI_API_KEY") else "offline (heuristic)"
    st.text(f"AI: {api_status}")
    st.divider()
    st.markdown(
        "**Live Demo**\n\n"
        "Replace with your deployed URL after Streamlit Cloud setup:\n\n"
        "`https://netsage-ai.streamlit.app`"
    )


# ---------------------------------------------------------------------------
# Tab 1 — Live Interactive Troubleshooter
# ---------------------------------------------------------------------------


def tab_troubleshooter() -> None:
    st.header("Live Interactive Troubleshooter")
    st.caption("Upload or paste show-command logs, run rule checker + AI, then accept/edit/reject.")

    cases = load_cases()
    case_ids = ["Manual input / Upload"] + [c["case_id"] for c in cases]

    col_load, col_meta = st.columns([1, 2])
    with col_load:
        selected = st.selectbox("Load case", case_ids, key="case_select")
        uploaded = st.file_uploader("Upload log file (.txt)", type=["txt", "log"])

    defaults = {
        "case_id": "MANUAL",
        "symptom": "",
        "topology": "",
        "show_outputs": "",
        "concept": "",
        "severity": "medium",
        "expected_fault": "",
    }

    if selected != "Manual input / Upload":
        case = get_case(selected)
        if case:
            defaults.update(
                {
                    "case_id": case.get("case_id", ""),
                    "symptom": case.get("symptom", ""),
                    "topology": case.get("topology_notes", ""),
                    "show_outputs": case.get("show_outputs", ""),
                    "concept": case.get("concept", ""),
                    "severity": case.get("severity", "medium"),
                    "expected_fault": case.get("expected_fault", ""),
                }
            )
            st.info(f"Concept: **{defaults['concept']}** | Severity: **{defaults['severity']}**")

    if uploaded is not None:
        defaults["show_outputs"] = uploaded.read().decode("utf-8", errors="replace")
        st.success(f"Loaded {uploaded.name} ({len(defaults['show_outputs'])} bytes)")

    with col_meta:
        case_id = st.text_input("Case ID", value=defaults["case_id"])
        symptom = st.text_area("Symptom", value=defaults["symptom"], height=70)
        topology = st.text_area("Topology notes", value=defaults["topology"], height=70)

    show_outputs = st.text_area(
        "Show-command output",
        value=defaults["show_outputs"],
        height=260,
        placeholder="show ip interface brief\nshow ip route\nshow running-config",
    )

    mc1, mc2 = st.columns(2)
    with mc1:
        concept = st.text_input("Concept tag", value=defaults["concept"])
    with mc2:
        sev_opts = ["low", "medium", "high", "critical"]
        severity = st.selectbox(
            "Severity",
            sev_opts,
            index=sev_opts.index(defaults["severity"]) if defaults["severity"] in sev_opts else 1,
        )

    bc1, bc2 = st.columns(2)
    with bc1:
        run_rules = st.button("Run rule checker only", type="secondary")
    with bc2:
        run_full = st.button("Run full diagnosis", type="primary")

    if run_rules and show_outputs.strip():
        result = run_all_checks(show_outputs, case_id=case_id)
        st.code(format_report(result), language="text")

    if run_full:
        if not show_outputs.strip():
            st.error("Show-command output is required.")
        else:
            with st.spinner("Running rule checker and AI diagnosis..."):
                session = run_diagnosis_pipeline(
                    case_id=case_id,
                    symptom=symptom,
                    topology=topology,
                    show_outputs=show_outputs,
                    concept=concept,
                    severity=severity,
                    expected_fault=defaults["expected_fault"],
                )
                st.session_state["current_session"] = session
            st.success("Diagnosis complete. Submit human review below.")

    session = st.session_state.get("current_session")
    if not session:
        return

    st.divider()
    rc1, rc2 = st.columns(2)

    with rc1:
        st.subheader("Rule checker")
        rc = session.get("rule_check", {})
        status = "PASS" if rc.get("passed") else "FAIL"
        st.markdown(f"**Status:** `{status}` — {len(rc.get('findings', []))} finding(s)")
        for f in rc.get("findings", []):
            st.warning(f"**{f['rule_id']}** — {f['message']}")

    with rc2:
        st.subheader("AI diagnosis")
        ai = session.get("ai_diagnosis", {})
        st.json(ai)

    if session.get("expected_fault") and selected != "Manual input / Upload":
        with st.expander("Expected fault (reviewer reference)"):
            st.write(session["expected_fault"])

    st.divider()
    st.subheader("Human review gate")
    st.caption("Required before any fix is applied in the lab.")

    r1, r2 = st.columns(2)
    with r1:
        human_root = st.text_area(
            "Root cause",
            value=ai.get("root_cause", ""),
            height=90,
            key="human_root",
        )
    with r2:
        reviewer_notes = st.text_area("Reviewer notes", height=50, key="review_notes")
        correction_reason = st.selectbox(
            "Correction reason",
            ["none", "hallucination", "incorrect OSI layer", "missed ACL logic", "missed NAT logic", "other"],
            key="corr_reason",
        )

    b1, b2, b3 = st.columns(3)
    with b1:
        if st.button("Accept", type="primary", key="btn_accept"):
            submit_review(session, "accepted", human_root, reviewer_notes)
            st.success("Accepted and persisted to database.")
    with b2:
        if st.button("Edit & save", key="btn_edit"):
            reason = correction_reason if correction_reason != "none" else "human correction"
            submit_review(session, "edited", human_root, reviewer_notes, reason)
            st.success("Edit logged to responsible AI review table.")
    with b3:
        if st.button("Reject", key="btn_reject"):
            reason = correction_reason if correction_reason != "none" else "rejected"
            submit_review(session, "rejected", human_root, reviewer_notes, reason)
            st.error("Rejected. Human root cause recorded.")


# ---------------------------------------------------------------------------
# Tab 2 — Responsible AI Reviewer Log
# ---------------------------------------------------------------------------


def tab_reviewer_log() -> None:
    st.header("Responsible AI Reviewer Log")
    st.caption("Human override history — hallucinations, wrong OSI layer, missed ACL/NAT logic.")

    db = get_db()
    reviews = db.list_reviews(limit=500)

    if not reviews:
        st.info("No reviews in database. Run seed_db.py or submit reviews from Tab 1.")
        return

    df = pd.DataFrame(reviews)

    f1, f2, f3 = st.columns(3)
    with f1:
        actions = ["All"] + sorted(df["review_action"].dropna().unique().tolist())
        filter_action = st.selectbox("Filter by action", actions)
    with f2:
        concepts = ["All"] + sorted(df["concept"].dropna().unique().tolist())
        filter_concept = st.selectbox("Filter by concept", concepts)
    with f3:
        filter_case = st.text_input("Filter by case ID")

    filtered = df.copy()
    if filter_action != "All":
        filtered = filtered[filtered["review_action"] == filter_action]
    if filter_concept != "All":
        filtered = filtered[filtered["concept"] == filter_concept]
    if filter_case.strip():
        filtered = filtered[filtered["case_id"].str.contains(filter_case.strip(), case=False, na=False)]

    st.dataframe(filtered, use_container_width=True, hide_index=True)

    st.subheader("Review detail")
    if not filtered.empty:
        selected_idx = st.selectbox(
            "Select entry",
            range(len(filtered)),
            format_func=lambda i: f"{filtered.iloc[i]['case_id']} — {filtered.iloc[i]['review_action']}",
        )
        row = filtered.iloc[selected_idx]
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**AI root cause**")
            st.write(row.get("ai_root_cause", ""))
            st.markdown("**Human root cause**")
            st.write(row.get("human_root_cause", ""))
        with c2:
            st.markdown("**Correction reason**")
            st.write(row.get("correction_reason", ""))
            st.markdown("**Reviewer notes**")
            st.write(row.get("reviewer_notes", ""))

    st.divider()
    st.subheader("Export reviewer log")
    ec1, ec2 = st.columns(2)
    with ec1:
        if st.button("Export reviews CSV"):
            path = export_reviews_csv()
            st.success(f"Saved: `{path}`")
            with path.open("rb") as fh:
                st.download_button("Download CSV", fh, file_name=path.name, mime="text/csv")
    with ec2:
        if st.button("Export reviews JSON"):
            path = export_reviews_json()
            st.success(f"Saved: `{path}`")
            with path.open("rb") as fh:
                st.download_button("Download JSON", fh, file_name=path.name, mime="application/json")

    if hasattr(db, "list_audit_log"):
        with st.expander("Audit log (last 50 events)"):
            audit = db.list_audit_log(limit=50)  # type: ignore[attr-defined]
            if audit:
                st.dataframe(pd.DataFrame(audit), use_container_width=True, hide_index=True)
            if st.button("Export audit log JSON"):
                path = export_audit_log_json()
                st.success(f"Saved: `{path}`")


# ---------------------------------------------------------------------------
# Tab 3 — Metrics & Visualizations
# ---------------------------------------------------------------------------


def tab_metrics() -> None:
    st.header("Metrics & Visualizations")

    db = get_db()
    metrics = db.aggregate_metrics()

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Cases", metrics["case_count"])
    m2.metric("Reviews", metrics["total_logged_reviews"])
    m3.metric("Agreement rate", f"{metrics['ai_human_agreement_rate']:.0%}")
    m4.metric("Override rate", f"{metrics['human_override_rate']:.0%}")
    m5.metric("Sessions", metrics["session_log_count"])

    chart1, chart2 = st.columns(2)

    with chart1:
        st.subheader("Review actions")
        action_data = pd.Series(
            {
                "Accepted": metrics["accepted"],
                "Edited": metrics["edited"],
                "Rejected": metrics["rejected"],
            }
        )
        st.bar_chart(action_data)

    with chart2:
        st.subheader("Fault distribution (case dataset)")
        if metrics.get("fault_distribution_cases"):
            fault_df = pd.DataFrame(
                list(metrics["fault_distribution_cases"].items()),
                columns=["Concept", "Cases"],
            )
            st.bar_chart(fault_df.set_index("Concept"))
        else:
            st.info("Seed cases to populate fault distribution.")

    chart3, chart4 = st.columns(2)

    with chart3:
        st.subheader("Override breakdown by concept")
        if metrics["issue_breakdown_by_concept"]:
            concept_df = pd.DataFrame(
                list(metrics["issue_breakdown_by_concept"].items()),
                columns=["Concept", "Overrides"],
            )
            st.bar_chart(concept_df.set_index("Concept"))
        else:
            st.info("No override data yet.")

    with chart4:
        st.subheader("Severity distribution")
        if metrics["severity_distribution"]:
            sev_df = pd.DataFrame(
                list(metrics["severity_distribution"].items()),
                columns=["Severity", "Count"],
            )
            st.bar_chart(sev_df.set_index("Severity"))

    if metrics["correction_reasons"]:
        st.subheader("Correction reasons")
        st.dataframe(
            pd.DataFrame(
                list(metrics["correction_reasons"].items()),
                columns=["Reason", "Count"],
            ),
            hide_index=True,
        )

    st.divider()
    st.subheader("Export metrics")
    ex1, ex2 = st.columns(2)
    with ex1:
        if st.button("Export metrics JSON"):
            path = export_metrics_json()
            st.success(f"Saved: `{path}`")
            with path.open("rb") as fh:
                st.download_button("Download metrics JSON", fh, file_name=path.name)
    with ex2:
        if st.button("Export metrics CSV"):
            path = export_metrics_csv()
            st.success(f"Saved: `{path}`")
            with path.open("rb") as fh:
                st.download_button("Download metrics CSV", fh, file_name=path.name)


# ---------------------------------------------------------------------------
# Main layout
# ---------------------------------------------------------------------------

tab1, tab2, tab3 = st.tabs(
    ["Live Troubleshooter", "Reviewer Log", "Metrics"]
)

with tab1:
    tab_troubleshooter()
with tab2:
    tab_reviewer_log()
with tab3:
    tab_metrics()
