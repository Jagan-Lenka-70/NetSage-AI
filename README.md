# NetSage-AI — LangGraph Packet Tracer Troubleshooter

An AI-assisted troubleshooter for Cisco Packet Tracer lab problems with
human-in-the-loop review. A student describes a symptom (with topology
notes and show-command output); NetSage retrieves similar solved cases
(RAG), runs deterministic rule-checker tools, produces a structured
diagnosis, routes low-confidence cases to a human for approval, and
writes every decision to a responsible-AI audit log.

> Status: LangGraph upgrade merged locally on branch `langgraph-upgrade`.
> Not pushed to GitHub / not deployed — pending owner approval.

## Architecture

```mermaid
flowchart LR
    A[parse] --> B[retrieve<br/>RAG over cases.csv]
    B --> C[rule_check<br/>deterministic tools]
    C --> D[diagnose<br/>structured output]
    D -->|low confidence or<br/>rule disagreement| E[human_review<br/>interrupt + resume]
    D -->|high confidence| F[log]
    E --> F[responsible-AI log]
```

## How it works

1. **Parse** — extract IPs, VLANs, gateway/ping mentions (`netsage/nodes.py`).
2. **Retrieve (RAG)** — one past case = one chunk over observable fields
   (`symptom | topology_notes | show_outputs`); `expected_fault` is the
   retrieved label and is deliberately excluded from the index to avoid
   label leakage. Default retriever is dependency-free TF-IDF cosine
   (`netsage/retrieval.py`) so it runs offline/in CI; it is also the
   baseline embedding retrieval must beat. Chroma/embeddings plug in
   behind the same `CaseRetriever` interface (Chroma chosen over FAISS
   for persistence + metadata filters; FAISS wins on raw speed).
3. **Rule-check tools** — lightweight checks (IP validity, subnet, VLAN
   range, gateway) **plus the original `rule_checker.py`**: 7 deterministic
   Cisco show-output rules (duplicate IPs, down interfaces, subnet/gateway
   mismatch, missing routes/VLANs, DHCP pool). Guardrail layer.
4. **Diagnose** — with `OPENAI_API_KEY`, LLM grounded in retrieved
   evidence + rule results, JSON validated against the `Diagnosis`
   schema, one retry, then fallback. Without a key, deterministic
   template diagnosis from the top retrieved case, labelled
   `source="template"` — never fakes LLM output.
5. **Confidence routing + human-in-the-loop** — low confidence or rule
   failure pauses the graph (`interrupt_before` + checkpointer) until a
   human approves/edits/rejects.
6. **Responsible-AI log** — problem, root cause, confidence, source,
   retrieved case ids, human decision appended to CSV.

`run_plain_loop` is kept deliberately: built first, proves what
LangGraph formalises, fallback if LangGraph is unavailable.

## Original modules — kept, not deleted

| Module | Role after merge |
|---|---|
| `rule_checker.py` | Integrated as guardrail tools in the graph (above) |
| `engine.py` | Original diagnosis pipeline (prompt, heuristic fallback, review submit) — preserved; graph path is the new entry, engine remains for the legacy app |
| `database.py` | SQLite/Mongo backends for cases/sessions/reviews — preserved for `app.py` |
| `app.py`, `dashboard.py`, `summary.py`, `seed_db.py`, `generate_cases.py` | Original Streamlit app + utilities — preserved |
| `app_streamlit.py` | New UI: retrieved cases, rule results, trace, confidence, approve/reject |
| `cases.csv` | 32 hand-authored lab cases (VLAN/Routing/Gateway/DHCP/ACL/NAT/DNS/Wireless) — RAG knowledge base + eval dataset |

## Run it

```bash
pip install -r requirements.txt
# Offline CLI demo (no API key, template diagnosis):
python -m netsage.cli "PC in VLAN 10 cannot ping default gateway 192.168.10.1"
# Plain-loop version:
python -m netsage.cli --plain "PC gets no IP address from DHCP server"
# New Streamlit UI:
streamlit run app_streamlit.py
# Original Streamlit app:
streamlit run app.py
# Tests:
python -m unittest discover tests -v
# Eval (held-out split on real cases.csv):
python eval/run_eval.py --cases cases.csv
```

For LLM diagnosis, copy `.env.example` to `.env` and set
`OPENAI_API_KEY` locally. **Never commit `.env`.**

## Measured results (real data, 27 Dec 2026)

From `eval/results.md`: `cases.csv` 32 cases, 26 indexed, 6 held out
(every 5th case, never indexed), query = observable fields only,
hit = retrieved case shares held-out concept label.

| Metric | Result |
|---|---|
| Retrieval hit@1 (TF-IDF) | 3/6 = 50.0% |
| Retrieval hit@3 | 5/6 = 83.3% |
| Retrieval hit@5 | 6/6 = 100.0% |
| Diagnosis accuracy, RAG template path (concept match) | 3/6 = 50.0% |
| Diagnosis accuracy, majority-concept baseline | 1/6 = 16.7% |
| Diagnosis accuracy, rules-only (original rule_checker) | 0/6 = 0.0% |
| Retrieval latency median / mean | 0.26 ms / 0.26 ms per query |
| Embedding/Chroma retrieval | **not run** — no key/deps; blank, not estimated |
| Unit tests | 13/13 passing, incl. LangGraph interrupt/resume |

Caveat: 32 hand-authored cases, held-out n=6 — percentages swing on
single cases. Quote only with dataset size and split. Failure cases
(NS-015 DNS→ACL, NS-020 Routing→Gateway, NS-030 Wireless→VLAN) are
listed in `eval/results.md`.

## Security note

A `.env` file was previously committed to this repo. It has been removed
from the working tree on this branch and `.gitignore` covers it, but it
remains in git history: **the owner must rotate that API key** (treat as
leaked) and decide on history rewrite before/after pushing.

## Design decisions & trade-offs

- **Why LangGraph?** Conditional routing, human pause/resume,
  checkpointed auditable state. Plain loop kept in-repo for honesty.
- **Why RAG?** Diagnosis grounded in prior solved lab cases; evidence shown.
- **Why one case = one chunk?** Structured symptom→fault records;
  splitting breaks the link retrieval needs.
- **Guardrails:** retrieved evidence only, deterministic rules,
  structured-output validation, confidence routing, human gate, audit log.
- **Failure behaviour:** LLM invalid/down → retry once → flagged template
  fallback. No retrieved case → low confidence → human review.

## Limitations

- Small dataset (32 cases); template diagnosis bounded by retrieval quality.
- TF-IDF misses paraphrases embeddings may catch — embedding row not yet run.
- Rules-only concept mapping is coarse (0/6 held out); rules are guardrails,
  not a standalone diagnoser.
- LLM path not evaluated (no key in eval environment).

## Interview explanation

"I built NetSage as a graph because the workflow already had branching
and a human approval gate. Parse, retrieve similar solved cases from
cases.csv, run deterministic rule checks — including my original Cisco
rule checker — then diagnose with structured output. Low confidence or
rule failure interrupts for a human; every decision is logged. I built
the plain loop first, then formalised it in LangGraph. Retrieval
defaults to TF-IDF so it runs offline and gives a baseline: on a
held-out split of my 32 cases, hit@3 was 5/6 and concept accuracy 3/6
versus 1/6 majority baseline. Embeddings have to beat that before I
claim they help. Without an API key it falls back to a template
diagnosis and labels it as such."
