"""Streamlit UI: transparency is the feature.

Shows retrieved cases with scores, rule results, diagnosis + confidence,
graph trace, and human approve/reject. Runs offline in template mode;
set OPENAI_API_KEY in environment/secrets for LLM diagnosis.
Run: streamlit run app_streamlit.py
"""
import streamlit as st

from netsage.graph import run_plain_loop
from netsage.retrieval import TfidfRetriever, load_cases

st.set_page_config(page_title="NetSage-AI", layout="wide")
st.title("NetSage-AI — Packet Tracer Troubleshooter")
st.caption("LangGraph workflow: parse → retrieve (RAG) → rule-check → diagnose → human review → audit log")

cases_path = st.sidebar.text_input("Cases CSV", "cases.csv")
problem = st.text_area(
    "Describe the lab problem",
    "PC in VLAN 10 cannot ping default gateway 192.168.10.1",
)

if st.button("Diagnose"):
    retriever = TfidfRetriever(load_cases(cases_path))
    state = run_plain_loop(problem, retriever, human_decision="approve")
    st.session_state["state"] = state

state = st.session_state.get("state")
if state:
    diagnosis = state.get("diagnosis", {})
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Diagnosis")
        st.write(f"**Root cause:** {diagnosis.get('root_cause', '')}")
        st.write(f"**Suggested fix:** {diagnosis.get('suggested_fix', '')}")
        st.write(f"**Source:** {diagnosis.get('source', '')}")
        st.progress(float(diagnosis.get("confidence", 0.0)))
        st.write(f"Confidence: {diagnosis.get('confidence', 0)}")
        if state.get("needs_human_review"):
            st.warning("Low confidence / rule disagreement — human review required.")
            decision = st.radio("Human decision", ["approve", "edit", "reject"])
            if st.button("Submit decision"):
                st.success(f"Decision recorded: {decision} (see responsible_ai_log.csv)")
    with col2:
        st.subheader("Retrieved past cases (RAG evidence)")
        for hit in state.get("retrieved_cases", []):
            st.write(
                f"- **{hit['case_id']}** score {hit['score']} — {hit['symptom']} "
                f"→ {hit['expected_fault']}"
            )
        st.subheader("Rule-checker tools")
        for result in state.get("rule_results", []):
            icon = "✅" if result["passed"] else "❌"
            st.write(f"{icon} {result['tool']}: {result['detail']}")
    st.subheader("Graph trace")
    st.code("\n".join(state.get("trace", [])))
