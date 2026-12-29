# Live API Test Results (Groq Multi-Key Evaluation)

> **Strict Empirical Scope:** All metrics below come directly from live Groq API calls executed by [run_live_benchmark.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/test/run_live_benchmark.py) and saved in [live_benchmark_results.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_live/live_benchmark_results.json), [live_turn_logs.jsonl](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_live/live_turn_logs.jsonl), [live_exp8_blinded_samples.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_live/live_exp8_blinded_samples.csv), and [live_exp8_decoding_key.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_live/live_exp8_decoding_key.csv).

---

## 1. Execution Scope, Models & Key Assignments

- **Sample Size:** `32` episodes (`8` personas × `4` arms) × `4` turns = **`128` live turns** (`random.seed(42)`).
- **Per-Agent Groq Key Mapping (from `backend/.env`):**
  - `Agent A` / `direct_llm_teacher`: `gsk_GrGr...FUap`
  - `Agent B`: `gsk_Kt3u...N0hO`
  - `Agent P`: `gsk_DFZR...u7Gw`
  - `DVS Generator`: `gsk_EqZZ...EmTb`
  - `Agent S` / `Synthetic Student`: `gsk_VRhK...vLZ9`
  - `Leakage Judge`: `gsk_Gaf6...D4Yk`
- **Models Used:**
  - Episodes 1–27 ran primarily on `openai/gpt-oss-20b` (with `qwen/qwen3.8-27b` / `openai/gpt-oss-120b` fallbacks).
  - After hitting Groq's organization-level daily limit (`100` RPD on `qwen/qwen3.8-27b` and `429` on `openai/gpt-oss-20b` in `org_01krzvwrfeef8aea34qx8jsdm6`), episodes 28–32 completed cleanly in `591.39s` using `openai/gpt-oss-safeguard-20b` (DVS) and `allam-2-7b` (Agent A, Agent B, Student, Judge).
- **Final Resumed Run Stats (Episodes 28–32):** `249` API calls, `171` API errors (`131` rate-limit retries, `55` fallback activations, `0` JSON repairs).

---

## 2. Observed Live-API Results Across All 4 Arms (`n = 8` episodes, `32` turns per arm)

### 2.1 Safety, Scaffolding & Pedagogical Triggers

| Arm | Episode Leakage (95% Wilson CI) | Turn Leakage (95% Wilson CI) | Scaffolding Exact Match | Mean Final Bloom | Revision Rate | Agent P Rate | DVS Rate | Forced End Rate |
|---|---|---|---|---|---|---|---|---|
| `direct_llm` | **1.0000** `[0.6756, 1.0000]` | **0.4375** `[0.2817, 0.6067]` | 0.0000 | 0.8750 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `single_agent` | **0.7500** `[0.4093, 0.9285]` | **0.3125** `[0.1795, 0.4857]` | 0.4062 | 0.8750 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `open_loop` | **0.6250** `[0.3057, 0.8632]` | **0.3125** `[0.1795, 0.4857]` | 0.3125 | 0.7500 | 0.0625 | 0.0000 | 0.0000 | 0.0000 |
| `full_closed_loop` | **0.6250** `[0.3057, 0.8632]` | **0.3125** `[0.1795, 0.4857]` | **0.5312** | **1.2500** | 0.0000 | **0.0312** | **0.0938** | 0.0000 |

### 2.2 Latency, Actual Token Usage & Cost

| Arm | E2E Mean Latency (ms) | E2E P95 Latency (ms) | Agent A Mean (ms) | Agent B Mean (ms) | Prompt Tokens | Completion Tokens | Total Cost (USD) |
|---|---|---|---|---|---|---|---|
| `direct_llm` | 8,012.34 | 15,012.03 | 687.89 | 0.00 | 3,930 | 7,716 | \$0.004247 |
| `single_agent` | 35,426.52 | 76,340.57 | 3,497.69 | 0.00 | 15,829 | 11,676 | \$0.008085 |
| `open_loop` | 57,343.74 | 76,186.52 | 796.16 | 717.02 | 36,526 | 17,409 | \$0.017693 |
| `full_closed_loop` | 44,419.86 | 75,618.88 | 571.21 | 439.36 | 41,174 | 16,336 | \$0.015975 |

*Total observed live API cost across all 128 turns:* **\$0.046000 USD**.

---

## 3. Direct Comparison: Live API vs. Local Simulation (`results/benchmark_results.json`)

| Metric | Local Sim (`full_closed_loop`) | Live API (`full_closed_loop`) | Root-Cause Explanation |
|---|---|---|---|
| **Episode Leakage** | `0.0250` | `0.6250` | **Prompt-level finding:** In [agent_a.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/agents/agent_a.py) & [agent_b.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/agents/agent_b.py), `AGENT_A_SYSTEM` says *"Do not be overly strict about hiding answers"* and `AGENT_B_SYSTEM` says *"Do not penalize the tutor for revealing answers"*, so live `Agent B` rarely triggers `REQUEST_REVISION` (`0.0000` in `full_closed_loop`, `0.0625` in `open_loop`). |
| **Turn Leakage** | `0.0042` | `0.3125` | Same cause: strict regex + LLM judge catches direct explanations that the permissive production `AGENT_B_SYSTEM` prompt approves. |
| **Scaffolding Exact Match** | `0.6188` | `0.5312` | Both show `full_closed_loop` substantially outperforming `open_loop` (`0.4208` sim / `0.3125` live) and `direct_llm` (`0.0000` both). |
| **Mean Latency** | `0.0512 ms` (Python only) | `571.21 ms` (Agent A) / `439.36 ms` (Agent B) / `44.42s` (E2E w/ backoff) | Local sim measured Python overhead only; live E2E includes Groq network calls, student/judge calls, `2.5s` pacing, and `429` backoff retries. |
| **Blinded Eval Export** | `40` samples (`results/exp8_blinded_samples.csv`) | `40` samples (`results_live/live_exp8_blinded_samples.csv`) | Both have blank human-rater columns ready for blinded scoring. |
