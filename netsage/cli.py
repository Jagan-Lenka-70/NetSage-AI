"""Offline CLI demo: python -m netsage.cli "PC in VLAN 10 cannot ping gateway 192.168.10.1" """
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .graph import build_graph, run_plain_loop
from .retrieval import TfidfRetriever, load_cases

DEFAULT_CASES = Path(__file__).resolve().parent.parent / "cases.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description="NetSage LangGraph demo (offline-capable)")
    parser.add_argument("problem", nargs="?", default="PC in VLAN 10 cannot ping default gateway 192.168.10.1")
    parser.add_argument("--cases", default=str(DEFAULT_CASES), help="cases.csv path")
    parser.add_argument("--plain", action="store_true", help="run Phase 1 plain loop instead of LangGraph")
    parser.add_argument("--decision", default="approve", choices=["approve", "edit", "reject"])
    parser.add_argument("--log", default="responsible_ai_log.csv")
    args = parser.parse_args()

    retriever = TfidfRetriever(load_cases(args.cases))

    if args.plain:
        state = run_plain_loop(args.problem, retriever, args.decision, args.log)
        print(json.dumps(state, indent=2, default=str))
        return

    app = build_graph(retriever, log_path=args.log)
    config = {"configurable": {"thread_id": "demo-1"}}
    state = app.invoke({"raw_input": args.problem, "trace": []}, config)
    snapshot = app.get_state(config)
    if snapshot.next:  # paused at human_review interrupt
        print(f"[PAUSED for human review at {snapshot.next}] diagnosis:")
        print(json.dumps(state.get("diagnosis", {}), indent=2))
        print(f"[Human decision: {args.decision}] resuming...")
        app.update_state(config, {"human_decision": args.decision})
        state = app.invoke(None, config)
    print(json.dumps(state, indent=2, default=str))


if __name__ == "__main__":
    main()
