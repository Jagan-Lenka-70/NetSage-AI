"""LangGraph StateGraph wiring + plain-loop equivalent.

Why LangGraph here (not decoration): the workflow has conditional
routing (confidence/rule disagreement -> human), a pause/resume human
gate (interrupt + checkpointer), and auditable state. The plain loop
below is kept deliberately: it is Phase 1, proves the mapping, and is
the fallback if LangGraph is unavailable.
"""
from __future__ import annotations

from pathlib import Path

from .nodes import (
    diagnose_node,
    human_review_node,
    make_log_node,
    make_retrieve_node,
    parse_node,
    route_after_diagnose,
    rule_check_node,
)
from .retrieval import CaseRetriever
from .state import NetSageState


def build_graph(retriever: CaseRetriever, log_path: str | Path = "responsible_ai_log.csv"):
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.graph import END, StateGraph

    graph = StateGraph(NetSageState)
    graph.add_node("parse", parse_node)
    graph.add_node("retrieve", make_retrieve_node(retriever))
    graph.add_node("rule_check", rule_check_node)
    graph.add_node("diagnose", diagnose_node)
    graph.add_node("human_review", human_review_node)
    graph.add_node("log", make_log_node(log_path))

    graph.set_entry_point("parse")
    graph.add_edge("parse", "retrieve")
    graph.add_edge("retrieve", "rule_check")
    graph.add_edge("rule_check", "diagnose")
    graph.add_conditional_edges(
        "diagnose",
        route_after_diagnose,
        {"human_review": "human_review", "log": "log"},
    )
    graph.add_edge("human_review", "log")
    graph.add_edge("log", END)

    # interrupt_before = pause for human approval; checkpointer saves
    # state so the run can resume with the human decision.
    return graph.compile(
        checkpointer=MemorySaver(),
        interrupt_before=["human_review"],
    )


def run_plain_loop(
    problem: str,
    retriever: CaseRetriever,
    human_decision: str = "approve",
    log_path: str | Path = "responsible_ai_log.csv",
) -> NetSageState:
    """Phase 1 hand-written loop: same nodes, explicit branching."""
    state: NetSageState = {"raw_input": problem, "trace": []}

    def apply(update: NetSageState) -> None:
        trace = state.get("trace", []) + update.pop("trace", [])
        state.update(update)
        state["trace"] = trace

    apply(parse_node(state))
    apply(make_retrieve_node(retriever)(state))
    apply(rule_check_node(state))
    apply(diagnose_node(state))
    if route_after_diagnose(state) == "human_review":
        state["human_decision"] = human_decision
        apply(human_review_node(state))
    apply(make_log_node(log_path)(state))
    return state
