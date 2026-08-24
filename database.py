"""
NetSage AI — Database layer.

Default backend: SQLite (stdlib). Optional backend: MongoDB via PyMongo.
Set NETSAGE_DB_BACKEND=mongo and MONGODB_URI for MongoDB.
"""

from __future__ import annotations

import csv
import json
import os
import sqlite3
import uuid
from abc import ABC, abstractmethod
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).parent
DEFAULT_SQLITE_PATH = ROOT / "data" / "netsage.db"
EXPORT_DIR = ROOT / "data" / "exports"

EXPORT_DIR.mkdir(parents=True, exist_ok=True)
(ROOT / "data").mkdir(parents=True, exist_ok=True)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Abstract interface
# ---------------------------------------------------------------------------


class DatabaseBackend(ABC):
    @abstractmethod
    def init_schema(self) -> None: ...

    @abstractmethod
    def upsert_case(self, case: dict) -> None: ...

    @abstractmethod
    def get_case(self, case_id: str) -> dict | None: ...

    @abstractmethod
    def list_cases(self, concept: str | None = None) -> list[dict]: ...

    @abstractmethod
    def case_count(self) -> int: ...

    @abstractmethod
    def save_session(self, session: dict) -> str: ...

    @abstractmethod
    def get_session(self, session_id: str) -> dict | None: ...

    @abstractmethod
    def list_sessions(self, limit: int = 100) -> list[dict]: ...

    @abstractmethod
    def save_review(self, review: dict) -> int: ...

    @abstractmethod
    def list_reviews(self, limit: int = 500) -> list[dict]: ...

    @abstractmethod
    def log_audit(self, event_type: str, payload: dict) -> None: ...

    @abstractmethod
    def aggregate_metrics(self) -> dict: ...


# ---------------------------------------------------------------------------
# SQLite implementation
# ---------------------------------------------------------------------------


class SQLiteBackend(DatabaseBackend):
    def __init__(self, db_path: Path = DEFAULT_SQLITE_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS cases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_id TEXT UNIQUE NOT NULL,
                    symptom TEXT,
                    topology_notes TEXT,
                    show_outputs TEXT,
                    expected_fault TEXT,
                    osi_layer TEXT,
                    concept TEXT,
                    severity TEXT,
                    created_at TEXT
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT UNIQUE NOT NULL,
                    case_id TEXT,
                    symptom TEXT,
                    topology_notes TEXT,
                    concept TEXT,
                    severity TEXT,
                    expected_fault TEXT,
                    show_outputs TEXT,
                    rule_check_json TEXT,
                    ai_diagnosis_json TEXT,
                    review_action TEXT,
                    human_root_cause TEXT,
                    reviewer_notes TEXT,
                    correction_reason TEXT,
                    created_at TEXT,
                    reviewed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS reviews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    case_id TEXT,
                    symptom TEXT,
                    ai_root_cause TEXT,
                    ai_osi_layer TEXT,
                    ai_confidence REAL,
                    review_action TEXT NOT NULL,
                    human_root_cause TEXT,
                    correction_reason TEXT,
                    concept TEXT,
                    severity TEXT,
                    reviewer_notes TEXT,
                    timestamp TEXT
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    payload_json TEXT,
                    timestamp TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_cases_concept ON cases(concept);
                CREATE INDEX IF NOT EXISTS idx_reviews_action ON reviews(review_action);
                CREATE INDEX IF NOT EXISTS idx_sessions_case ON sessions(case_id);
            """)

    def upsert_case(self, case: dict) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO cases (
                    case_id, symptom, topology_notes, show_outputs,
                    expected_fault, osi_layer, concept, severity, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(case_id) DO UPDATE SET
                    symptom=excluded.symptom,
                    topology_notes=excluded.topology_notes,
                    show_outputs=excluded.show_outputs,
                    expected_fault=excluded.expected_fault,
                    osi_layer=excluded.osi_layer,
                    concept=excluded.concept,
                    severity=excluded.severity
                """,
                (
                    case.get("case_id"),
                    case.get("symptom", ""),
                    case.get("topology_notes", ""),
                    case.get("show_outputs", ""),
                    case.get("expected_fault", ""),
                    case.get("osi_layer", ""),
                    case.get("concept", ""),
                    case.get("severity", "medium"),
                    case.get("created_at", _utcnow()),
                ),
            )

    def get_case(self, case_id: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
            return dict(row) if row else None

    def list_cases(self, concept: str | None = None) -> list[dict]:
        with self._conn() as conn:
            if concept:
                rows = conn.execute(
                    "SELECT * FROM cases WHERE concept = ? ORDER BY case_id", (concept,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM cases ORDER BY case_id").fetchall()
            return [dict(r) for r in rows]

    def case_count(self) -> int:
        with self._conn() as conn:
            return conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]

    def save_session(self, session: dict) -> str:
        session_id = session.get("session_id") or str(uuid.uuid4())[:12]
        session["session_id"] = session_id
        now = _utcnow()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO sessions (
                    session_id, case_id, symptom, topology_notes, concept, severity,
                    expected_fault, show_outputs, rule_check_json, ai_diagnosis_json,
                    review_action, human_root_cause, reviewer_notes, correction_reason,
                    created_at, reviewed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    review_action=excluded.review_action,
                    human_root_cause=excluded.human_root_cause,
                    reviewer_notes=excluded.reviewer_notes,
                    correction_reason=excluded.correction_reason,
                    reviewed_at=excluded.reviewed_at
                """,
                (
                    session_id,
                    session.get("case_id", ""),
                    session.get("symptom", ""),
                    session.get("topology_notes", ""),
                    session.get("concept", ""),
                    session.get("severity", ""),
                    session.get("expected_fault", ""),
                    session.get("show_outputs", ""),
                    json.dumps(session.get("rule_check", {})),
                    json.dumps(session.get("ai_diagnosis", {})),
                    session.get("review_action"),
                    session.get("human_root_cause"),
                    session.get("reviewer_notes"),
                    session.get("correction_reason"),
                    session.get("created_at", now),
                    session.get("reviewed_at"),
                ),
            )
        self.log_audit("session_saved", {"session_id": session_id, "case_id": session.get("case_id")})
        return session_id

    def get_session(self, session_id: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["rule_check"] = json.loads(d.pop("rule_check_json") or "{}")
            d["ai_diagnosis"] = json.loads(d.pop("ai_diagnosis_json") or "{}")
            return d

    def list_sessions(self, limit: int = 100) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for row in rows:
                d = dict(row)
                d["rule_check"] = json.loads(d.pop("rule_check_json") or "{}")
                d["ai_diagnosis"] = json.loads(d.pop("ai_diagnosis_json") or "{}")
                out.append(d)
            return out

    def save_review(self, review: dict) -> int:
        review.setdefault("timestamp", _utcnow())
        with self._conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO reviews (
                    session_id, case_id, symptom, ai_root_cause, ai_osi_layer,
                    ai_confidence, review_action, human_root_cause, correction_reason,
                    concept, severity, reviewer_notes, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    review.get("session_id", ""),
                    review.get("case_id", ""),
                    review.get("symptom", ""),
                    review.get("ai_root_cause", ""),
                    review.get("ai_osi_layer", ""),
                    float(review.get("ai_confidence") or 0),
                    review.get("review_action", ""),
                    review.get("human_root_cause", ""),
                    review.get("correction_reason", ""),
                    review.get("concept", ""),
                    review.get("severity", ""),
                    review.get("reviewer_notes", ""),
                    review.get("timestamp"),
                ),
            )
            review_id = cur.lastrowid
        self.log_audit("review_saved", {"review_id": review_id, **review})
        return review_id or 0

    def list_reviews(self, limit: int = 500) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM reviews ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def log_audit(self, event_type: str, payload: dict) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO audit_log (event_type, payload_json, timestamp) VALUES (?, ?, ?)",
                (event_type, json.dumps(payload), _utcnow()),
            )

    def list_audit_log(self, limit: int = 200) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_log ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
            return [
                {**dict(r), "payload": json.loads(r["payload_json"] or "{}")} for r in rows
            ]

    def aggregate_metrics(self) -> dict:
        reviews = self.list_reviews(limit=10000)
        sessions = self.list_sessions(limit=10000)
        actions = Counter(r.get("review_action", "").lower() for r in reviews)
        concepts = Counter(r.get("concept", "unknown") for r in reviews)
        correction_types = Counter(
            r.get("correction_reason", "none")
            for r in reviews
            if r.get("review_action", "").lower() == "edited"
        )
        severities = Counter(r.get("severity", "unknown") for r in reviews)
        fault_dist = Counter(c.get("concept", "unknown") for c in self.list_cases())

        total = len(reviews)
        accepted = actions.get("accepted", 0)
        edited = actions.get("edited", 0)
        rejected = actions.get("rejected", 0)

        return {
            "total_logged_reviews": total,
            "accepted": accepted,
            "edited": edited,
            "rejected": rejected,
            "ai_human_agreement_rate": round(accepted / total, 3) if total else 0.0,
            "human_override_rate": round((edited + rejected) / total, 3) if total else 0.0,
            "issue_breakdown_by_concept": dict(concepts),
            "correction_reasons": dict(correction_types),
            "severity_distribution": dict(severities),
            "fault_distribution_cases": dict(fault_dist),
            "session_log_count": len(sessions),
            "case_count": self.case_count(),
            "session_review_actions": dict(
                Counter(s.get("review_action", "").lower() for s in sessions if s.get("review_action"))
            ),
        }


# ---------------------------------------------------------------------------
# MongoDB implementation
# ---------------------------------------------------------------------------


class MongoBackend(DatabaseBackend):
    def __init__(self, uri: str, db_name: str = "netsage") -> None:
        try:
            from pymongo import MongoClient
        except ImportError as exc:
            raise ImportError("Install pymongo: pip install pymongo") from exc
        self.client = MongoClient(uri)
        self.db = self.client[db_name]

    def init_schema(self) -> None:
        self.db.cases.create_index("case_id", unique=True)
        self.db.sessions.create_index("session_id", unique=True)
        self.db.reviews.create_index("timestamp")
        self.db.audit_log.create_index("timestamp")

    def upsert_case(self, case: dict) -> None:
        case.setdefault("created_at", _utcnow())
        self.db.cases.update_one({"case_id": case["case_id"]}, {"$set": case}, upsert=True)

    def get_case(self, case_id: str) -> dict | None:
        doc = self.db.cases.find_one({"case_id": case_id}, {"_id": 0})
        return doc

    def list_cases(self, concept: str | None = None) -> list[dict]:
        query = {"concept": concept} if concept else {}
        return list(self.db.cases.find(query, {"_id": 0}).sort("case_id", 1))

    def case_count(self) -> int:
        return self.db.cases.count_documents({})

    def save_session(self, session: dict) -> str:
        session_id = session.get("session_id") or str(uuid.uuid4())[:12]
        session["session_id"] = session_id
        session.setdefault("created_at", _utcnow())
        self.db.sessions.update_one({"session_id": session_id}, {"$set": session}, upsert=True)
        self.log_audit("session_saved", {"session_id": session_id})
        return session_id

    def get_session(self, session_id: str) -> dict | None:
        return self.db.sessions.find_one({"session_id": session_id}, {"_id": 0})

    def list_sessions(self, limit: int = 100) -> list[dict]:
        return list(
            self.db.sessions.find({}, {"_id": 0}).sort("created_at", -1).limit(limit)
        )

    def save_review(self, review: dict) -> int:
        review.setdefault("timestamp", _utcnow())
        result = self.db.reviews.insert_one(review)
        self.log_audit("review_saved", review)
        return result.inserted_id  # type: ignore[return-value]

    def list_reviews(self, limit: int = 500) -> list[dict]:
        return list(self.db.reviews.find({}, {"_id": 0}).sort("timestamp", -1).limit(limit))

    def log_audit(self, event_type: str, payload: dict) -> None:
        self.db.audit_log.insert_one(
            {"event_type": event_type, "payload": payload, "timestamp": _utcnow()}
        )

    def list_audit_log(self, limit: int = 200) -> list[dict]:
        return list(self.db.audit_log.find({}, {"_id": 0}).sort("timestamp", -1).limit(limit))

    def aggregate_metrics(self) -> dict:
        backend = SQLiteBackend.__new__(SQLiteBackend)
        reviews = self.list_reviews(limit=10000)
        sessions = self.list_sessions(limit=10000)
        actions = Counter(r.get("review_action", "").lower() for r in reviews)
        concepts = Counter(r.get("concept", "unknown") for r in reviews)
        correction_types = Counter(
            r.get("correction_reason", "none")
            for r in reviews
            if r.get("review_action", "").lower() == "edited"
        )
        severities = Counter(r.get("severity", "unknown") for r in reviews)
        fault_dist = Counter(c.get("concept", "unknown") for c in self.list_cases())
        total = len(reviews)
        accepted = actions.get("accepted", 0)
        edited = actions.get("edited", 0)
        rejected = actions.get("rejected", 0)
        return {
            "total_logged_reviews": total,
            "accepted": accepted,
            "edited": edited,
            "rejected": rejected,
            "ai_human_agreement_rate": round(accepted / total, 3) if total else 0.0,
            "human_override_rate": round((edited + rejected) / total, 3) if total else 0.0,
            "issue_breakdown_by_concept": dict(concepts),
            "correction_reasons": dict(correction_types),
            "severity_distribution": dict(severities),
            "fault_distribution_cases": dict(fault_dist),
            "session_log_count": len(sessions),
            "case_count": self.case_count(),
            "session_review_actions": dict(
                Counter(s.get("review_action", "").lower() for s in sessions if s.get("review_action"))
            ),
        }


# ---------------------------------------------------------------------------
# Factory + export helpers
# ---------------------------------------------------------------------------

_db_instance: DatabaseBackend | None = None


def get_db() -> DatabaseBackend:
    global _db_instance
    if _db_instance is None:
        backend = os.getenv("NETSAGE_DB_BACKEND", "sqlite").lower()
        if backend == "mongo":
            uri = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
            name = os.getenv("MONGODB_DB", "netsage")
            _db_instance = MongoBackend(uri, name)
        else:
            path = Path(os.getenv("NETSAGE_SQLITE_PATH", str(DEFAULT_SQLITE_PATH)))
            _db_instance = SQLiteBackend(path)
        _db_instance.init_schema()
    return _db_instance


def reset_db() -> None:
    global _db_instance
    _db_instance = None


def export_reviews_csv(path: Path | None = None) -> Path:
    db = get_db()
    reviews = db.list_reviews(limit=10000)
    out = path or EXPORT_DIR / f"reviews_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    if not reviews:
        out.write_text("case_id,review_action,timestamp\n", encoding="utf-8")
        return out
    fields = list(reviews[0].keys())
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(reviews)
    return out


def export_reviews_json(path: Path | None = None) -> Path:
    db = get_db()
    reviews = db.list_reviews(limit=10000)
    out = path or EXPORT_DIR / f"reviews_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(reviews, indent=2), encoding="utf-8")
    return out


def export_metrics_json(path: Path | None = None) -> Path:
    db = get_db()
    metrics = db.aggregate_metrics()
    out = path or EXPORT_DIR / f"metrics_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return out


def export_metrics_csv(path: Path | None = None) -> Path:
    db = get_db()
    metrics = db.aggregate_metrics()
    out = path or EXPORT_DIR / f"metrics_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    rows = [
        {"metric": "total_logged_reviews", "value": metrics["total_logged_reviews"]},
        {"metric": "accepted", "value": metrics["accepted"]},
        {"metric": "edited", "value": metrics["edited"]},
        {"metric": "rejected", "value": metrics["rejected"]},
        {"metric": "ai_human_agreement_rate", "value": metrics["ai_human_agreement_rate"]},
        {"metric": "human_override_rate", "value": metrics["human_override_rate"]},
        {"metric": "case_count", "value": metrics["case_count"]},
        {"metric": "session_log_count", "value": metrics["session_log_count"]},
    ]
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["metric", "value"])
        writer.writeheader()
        writer.writerows(rows)
    return out


def export_audit_log_json(path: Path | None = None) -> Path:
    db = get_db()
    if hasattr(db, "list_audit_log"):
        entries = db.list_audit_log(limit=5000)  # type: ignore[attr-defined]
    else:
        entries = []
    out = path or EXPORT_DIR / f"audit_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return out
