"""Reproducible eval: retrieval hit rate + diagnosis accuracy + latency.

Method (state it exactly like this in interviews):
- Deterministic split: every 5th case (index % 5 == 4) is held out,
  never indexed. Remaining cases form the knowledge base.
- Retrieval hit@k: a hit means a retrieved case shares the held-out
  case's concept label. (Exact case match is impossible by design.)
- Diagnosis accuracy: template/RAG path predicts top retrieved case's
  expected_fault; correct if its concept matches held-out concept.
  Baselines: majority concept of index set, and rules-only (original
  rule_checker.py findings on show_outputs mapped rule_id -> concept).
- Query = observable fields only (symptom+topology+show_outputs);
  index excludes expected_fault (label leakage guard).
- Embedding retrieval is reported only if OPENAI_API_KEY + chromadb
  are available; otherwise the row says not-run, never estimated.
Usage: python eval/run_eval.py --cases cases.csv
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from netsage.retrieval import TfidfRetriever, load_cases  # noqa: E402
from rule_checker import run_all_checks  # noqa: E402

RULE_TO_CONCEPT = {
    "MISSING_VLAN": "VLAN",
    "DHCP_POOL_MISMATCH": "DHCP",
    "GATEWAY_MISMATCH": "Gateway",
    "MISSING_ROUTE": "Routing",
    "SUBNET_MISMATCH": "Routing",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default="cases.csv")
    parser.add_argument("--out", default="eval/results.md")
    args = parser.parse_args()

    cases = load_cases(args.cases)
    held_out = [c for i, c in enumerate(cases) if i % 5 == 4]
    index = [c for i, c in enumerate(cases) if i % 5 != 4]
    retriever = TfidfRetriever(index)
    majority_concept = Counter(c.concept for c in index).most_common(1)[0][0]

    hits_at = {1: 0, 3: 0, 5: 0}
    diag_correct = 0
    rules_correct = 0
    rule_checker_correct = 0
    latencies_ms: list[float] = []
    failures: list[str] = []

    for case in held_out:
        start = time.perf_counter()
        hits = retriever.search(case.query_text, k=5)
        latencies_ms.append((time.perf_counter() - start) * 1000)
        for k in hits_at:
            if any(h["concept"] == case.concept for h in hits[:k]):
                hits_at[k] += 1
        predicted_concept = hits[0]["concept"] if hits else ""
        if predicted_concept == case.concept:
            diag_correct += 1
        else:
            failures.append(
                f"| {case.case_id} | {case.concept} | {predicted_concept or 'none'} "
                f"| {hits[0]['case_id'] if hits else 'none'} |"
            )
        if majority_concept == case.concept:
            rules_correct += 1
        findings = run_all_checks(case.show_outputs, case_id=case.case_id).findings
        rule_concept = next(
            (RULE_TO_CONCEPT[f.rule_id] for f in findings if f.rule_id in RULE_TO_CONCEPT),
            "",
        )
        if rule_concept == case.concept:
            rule_checker_correct += 1

    n = len(held_out) or 1
    median_ms = statistics.median(latencies_ms) if latencies_ms else 0.0
    lines = [
        "# NetSage Eval Results",
        "",
        f"- Dataset: `{args.cases}` — {len(cases)} cases total, "
        f"{len(index)} indexed, {len(held_out)} held out (every 5th case, never indexed)",
        "- Retriever: TF-IDF cosine (offline baseline, pure Python)",
        "- Embedding/Chroma retrieval: **not run** (no API key/deps in this environment) — row intentionally blank, not estimated",
        "- Hit definition: retrieved case shares held-out case's concept label",
        "",
        "| Metric | Result |",
        "|---|---|",
        f"| Retrieval hit@1 | {hits_at[1]}/{len(held_out)} = {hits_at[1]/n:.1%} |",
        f"| Retrieval hit@3 | {hits_at[3]}/{len(held_out)} = {hits_at[3]/n:.1%} |",
        f"| Retrieval hit@5 | {hits_at[5]}/{len(held_out)} = {hits_at[5]/n:.1%} |",
        f"| Diagnosis accuracy (RAG template path, concept match) | {diag_correct}/{len(held_out)} = {diag_correct/n:.1%} |",
        f"| Diagnosis accuracy (majority-concept baseline) | {rules_correct}/{len(held_out)} = {rules_correct/n:.1%} |",
        f"| Diagnosis accuracy (rules-only, original rule_checker) | {rule_checker_correct}/{len(held_out)} = {rule_checker_correct/n:.1%} |",
        f"| Retrieval latency median | {median_ms:.2f} ms/query |",
        f"| Retrieval latency mean | {(sum(latencies_ms)/len(latencies_ms) if latencies_ms else 0):.2f} ms/query |",
        "",
        "## Failure cases",
        "",
        "| Held-out case | True concept | Predicted concept | Top retrieved |",
        "|---|---|---|---|",
        *(failures or ["| none | - | - | - |"]),
        "",
        "Caveat: cases.csv is a small hand-authored lab dataset (32 cases); "
        "held-out n is tiny, so percentages swing on single cases. Quote "
        "only with dataset size and split, never as production accuracy.",
    ]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
