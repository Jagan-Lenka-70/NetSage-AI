"""
NetSage AI — Database seeder.

Loads cases.csv and responsible_ai_log.csv into SQLite or MongoDB.

Usage:
    python seed_db.py
    python seed_db.py --reset          # delete SQLite file and reseed
    python seed_db.py --cases-only
    python seed_db.py --reviews-only
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from database import DEFAULT_SQLITE_PATH, get_db, reset_db

ROOT = Path(__file__).parent
CASES_CSV = ROOT / "cases.csv"
REVIEWS_CSV = ROOT / "responsible_ai_log.csv"


def seed_cases(db) -> int:
    if not CASES_CSV.exists():
        print(f"ERROR: {CASES_CSV} not found. Run: python generate_cases.py")
        return 0
    count = 0
    with CASES_CSV.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            db.upsert_case(row)
            count += 1
    print(f"  Cases seeded: {count}")
    return count


def seed_reviews(db) -> int:
    if not REVIEWS_CSV.exists():
        print(f"  Skipping reviews — {REVIEWS_CSV} not found")
        return 0
    count = 0
    with REVIEWS_CSV.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            db.save_review(row)
            count += 1
    print(f"  Review overrides seeded: {count}")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed NetSage AI database")
    parser.add_argument("--reset", action="store_true", help="Delete SQLite DB and reseed")
    parser.add_argument("--cases-only", action="store_true")
    parser.add_argument("--reviews-only", action="store_true")
    args = parser.parse_args()

    if args.reset and DEFAULT_SQLITE_PATH.exists():
        DEFAULT_SQLITE_PATH.unlink()
        reset_db()
        print(f"Deleted {DEFAULT_SQLITE_PATH}")

    db = get_db()
    db.init_schema()
    print(f"Database ready — backend: {type(db).__name__}")

    cases = reviews = 0
    if not args.reviews_only:
        cases = seed_cases(db)
    if not args.cases_only:
        reviews = seed_reviews(db)

    metrics = db.aggregate_metrics()
    print(f"  Total cases in DB : {metrics['case_count']}")
    print(f"  Total reviews in DB: {metrics['total_logged_reviews']}")
    print("Seed complete.")
    return 0 if cases or reviews else 1


if __name__ == "__main__":
    sys.exit(main())
