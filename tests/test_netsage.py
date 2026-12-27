"""Unit tests: retrieval, rule tools, routing, fallback diagnosis, graph HITL.
Run: python -m pytest tests/ -q   (or python -m unittest discover tests)
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from netsage.graph import build_graph, run_plain_loop
from netsage.nodes import diagnose_node, route_after_diagnose
from netsage.retrieval import TfidfRetriever, load_cases
from netsage.state import Diagnosis
from netsage.tools import check_ip_addresses, check_vlan_mentions, run_original_rule_checker, run_rule_checks

DATA = Path(__file__).resolve().parent.parent / "cases.csv"


class TestRetrieval(unittest.TestCase):
    def setUp(self):
        self.retriever = TfidfRetriever(load_cases(DATA))

    def test_vlan_gateway_query_retrieves_vlan_case(self):
        hits = self.retriever.search(
            "PC in VLAN 10 cannot ping default gateway 192.168.10.1", k=3
        )
        self.assertTrue(hits)
        self.assertEqual(hits[0]["concept"], "VLAN")

    def test_scores_sorted_descending(self):
        hits = self.retriever.search("DHCP no IP address gateway", k=5)
        scores = [h["score"] for h in hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_empty_query_returns_no_hits(self):
        self.assertEqual(self.retriever.search("zzzqqq unknownterm", k=3), [])


class TestRuleTools(unittest.TestCase):
    def test_invalid_ip_flagged(self):
        self.assertFalse(check_ip_addresses("gateway 999.168.1.1")["passed"])

    def test_valid_ip_passes(self):
        self.assertTrue(check_ip_addresses("gateway 192.168.1.1")["passed"])

    def test_invalid_vlan_flagged(self):
        self.assertFalse(check_vlan_mentions("VLAN 5000 configured")["passed"])

    def test_original_rule_checker_integrated(self):
        results = run_original_rule_checker("PC in VLAN 10 cannot ping gateway")
        self.assertTrue(results)
        for result in results:
            self.assertIn("tool", result)
            self.assertIn("passed", result)
            self.assertIn("detail", result)

    def test_all_checks_return_audit_shape(self):
        for result in run_rule_checks("PC VLAN 10 gateway 192.168.10.1"):
            self.assertIn("tool", result)
            self.assertIn("passed", result)
            self.assertIn("detail", result)


class TestDiagnosisFallback(unittest.TestCase):
    def test_template_diagnosis_without_key(self):
        import os

        os.environ.pop("OPENAI_API_KEY", None)
        retriever = TfidfRetriever(load_cases(DATA))
        state = {
            "raw_input": "PC in VLAN 10 cannot ping default gateway 192.168.10.1",
            "retrieved_cases": retriever.search("VLAN 10 gateway ping", k=3),
            "rule_results": run_rule_checks("VLAN 10 gateway 192.168.10.1"),
            "trace": [],
        }
        update = diagnose_node(state)
        self.assertEqual(update["diagnosis"]["source"], "template")
        self.assertTrue(0.0 <= update["confidence"] <= 1.0)

    def test_no_retrieval_means_low_confidence_and_review(self):
        state = {
            "raw_input": "something completely unknown",
            "retrieved_cases": [],
            "rule_results": [],
            "trace": [],
        }
        update = diagnose_node(state)
        self.assertTrue(update["needs_human_review"])
        self.assertEqual(route_after_diagnose(update), "human_review")

    def test_diagnosis_schema_validation(self):
        with self.assertRaises(ValueError):
            Diagnosis(root_cause="", confidence=0.5).validate()
        with self.assertRaises(ValueError):
            Diagnosis(root_cause="x", confidence=1.5).validate()


class TestGraphAndLoop(unittest.TestCase):
    def setUp(self):
        self.retriever = TfidfRetriever(load_cases(DATA))
        self.tmp = tempfile.TemporaryDirectory()
        self.log = str(Path(self.tmp.name) / "log.csv")

    def tearDown(self):
        self.tmp.cleanup()

    def test_plain_loop_end_to_end_writes_log(self):
        state = run_plain_loop(
            "PC in VLAN 10 cannot ping default gateway 192.168.10.1",
            self.retriever,
            log_path=self.log,
        )
        self.assertIn("diagnosis", state)
        self.assertTrue(Path(self.log).exists())
        self.assertTrue(any("diagnose" in t for t in state["trace"]))

    def test_langgraph_interrupt_and_resume(self):
        app = build_graph(self.retriever, log_path=self.log)
        config = {"configurable": {"thread_id": "test-1"}}
        # Unknown problem -> low confidence -> must pause at human_review
        app.invoke({"raw_input": "zzzqqq mysterious failure", "trace": []}, config)
        snapshot = app.get_state(config)
        self.assertIn("human_review", snapshot.next)
        app.update_state(config, {"human_decision": "reject"})
        final = app.invoke(None, config)
        self.assertEqual(final["human_decision"], "reject")
        self.assertIn("log_entry", final)


if __name__ == "__main__":
    unittest.main()
