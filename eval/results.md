# NetSage Eval Results

- Dataset: `cases.csv` — 32 cases total, 26 indexed, 6 held out (every 5th case, never indexed)
- Retriever: TF-IDF cosine (offline baseline, pure Python)
- Embedding/Chroma retrieval: **not run** (no API key/deps in this environment) — row intentionally blank, not estimated
- Hit definition: retrieved case shares held-out case's concept label

| Metric | Result |
|---|---|
| Retrieval hit@1 | 3/6 = 50.0% |
| Retrieval hit@3 | 5/6 = 83.3% |
| Retrieval hit@5 | 6/6 = 100.0% |
| Diagnosis accuracy (RAG template path, concept match) | 3/6 = 50.0% |
| Diagnosis accuracy (majority-concept baseline) | 1/6 = 16.7% |
| Diagnosis accuracy (rules-only, original rule_checker) | 0/6 = 0.0% |
| Retrieval latency median | 0.26 ms/query |
| Retrieval latency mean | 0.26 ms/query |

## Failure cases

| Held-out case | True concept | Predicted concept | Top retrieved |
|---|---|---|---|
| NS-015 | DNS | ACL | NS-022 |
| NS-020 | Routing | Gateway | NS-008 |
| NS-030 | Wireless | VLAN | NS-001 |

Caveat: cases.csv is a small hand-authored lab dataset (32 cases); held-out n is tiny, so percentages swing on single cases. Quote only with dataset size and split, never as production accuracy.
