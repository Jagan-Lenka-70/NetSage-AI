"""
NetSage AI — Metrics summary CLI.

Reads from database (SQLite/MongoDB) and exports agreement metrics.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from database import export_metrics_csv, export_metrics_json, get_db


def print_report(metrics: dict) -> None:
    print("=" * 60)
    print("NetSage AI — Responsible AI Metrics Summary")
    print("=" * 60)
    print(f"Cases in database          : {metrics['case_count']}")
    print(f"Logged reviews             : {metrics['total_logged_reviews']}")
    print(f"  Accepted                 : {metrics['accepted']}")
    print(f"  Edited                   : {metrics['edited']}")
    print(f"  Rejected                 : {metrics['rejected']}")
    print(f"AI-Human agreement rate    : {metrics['ai_human_agreement_rate']:.1%}")
    print(f"Human override rate        : {metrics['human_override_rate']:.1%}")
    print(f"Session logs               : {metrics['session_log_count']}")
    print()
    print("Fault distribution (cases):")
    for concept, count in sorted(metrics.get("fault_distribution_cases", {}).items()):
        print(f"  {concept:12s} {count}")
    print()
    print("Override breakdown by concept:")
    for concept, count in sorted(metrics.get("issue_breakdown_by_concept", {}).items()):
        print(f"  {concept:12s} {count}")
    print()
    if metrics.get("correction_reasons"):
        print("Correction reasons:")
        for reason, count in sorted(metrics["correction_reasons"].items()):
            print(f"  {reason:30s} {count}")
    print("=" * 60)


def main() -> None:
    parser = argparse.ArgumentParser(description="NetSage AI metrics summary")
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--csv-out", type=Path, default=None)
    args = parser.parse_args()

    db = get_db()
    metrics = db.aggregate_metrics()
    print_report(metrics)

    if args.json_out:
        args.json_out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
        print(f"Metrics JSON: {args.json_out}")
    else:
        path = export_metrics_json()
        print(f"Auto-export: {path}")

    if args.csv_out:
        args.csv_out.write_text(export_metrics_csv().read_text(encoding="utf-8"), encoding="utf-8")


if __name__ == "__main__":
    main()
