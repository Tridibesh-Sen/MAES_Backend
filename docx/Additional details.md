# Additional Technical Verification Details

> **Source:** All numbers and pass/fail counts below were produced by [verify_additional_details.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/test/verify_additional_details.py) and saved in [verification_results.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/verification_results.json).

---

## 1. State-Graph & Guardrail Invariants

- **Compiled LangGraph Nodes ([orchestrator.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/agents/orchestrator.py)):** `["__start__", "agent_a", "agent_b", "dvs_generator", "inject_signal", "peer_agent", "revise"]` (`compiled_nodes_match_expected = true`).
- **Routing Invariant Tests (`8/8` passed):**
  - `APPROVE` at `loop_count=0` $\rightarrow$ `__end__`
  - `PEER_REQUIRED` at `loop_count=0` $\rightarrow$ `peer_agent`
  - `DVS_REQUIRED` at `loop_count=1` $\rightarrow$ `dvs_generator`
  - `REQUEST_REVISION` at `loop_count=0` and `loop_count=2` $\rightarrow$ `revise`
  - Forced termination (`loop_count >= 3`) verified for `REQUEST_REVISION` (`loop=3`), `PEER_REQUIRED` (`loop=3`), and `DVS_REQUIRED` (`loop=4`) $\rightarrow$ all route to `__end__`.
- **Fallback Chain & Idempotency:** [turn.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/routes/turn.py) falls back to non-streamed hint delivery on Groq streaming failure, [agent_s.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/agents/agent_s.py) returns a safe static message if `OPENROUTER_API_KEY` is missing, and `inject_correction_and_log` accumulates `audit_logs_to_dispatch` per state transition for post-graph `BackgroundTasks` dispatch.

---

## 2. Controller Reconciliation (`Exp 3` & `trajectory_validation.csv`)

- Current production code ([agent_b.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/agents/agent_b.py)) uses a **fixed-threshold** policy (`CLS > 0.70 -> DVS_REQUIRED`, `bloom_stall_count >= 3 -> PEER_REQUIRED`).
- In `Exp 3` ([trajectory_validation.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/trajectory_validation.csv)), `PID` reduced tracking MAE from `0.1055` (`fixed_threshold`) to `0.0361` and settling turns from `8.80` to `2.00`, at the cost of higher register switching (`2.33` vs. `0.75`) and `12.62%` overshoot. `PI` achieved nearly identical MAE (`0.0394`) and settling (`2.35` turns) with only `0.90` switches.

---

## 3. Exp 4 Root-Cause Trace (Counterintuitive Mastery & Bloom Shifts)

- In `Exp 4`, `ablate_no_gcd` showed slightly higher raw simulated mastery (`0.8332` vs. `0.8310` for `full_closed_loop`), while `full_closed_loop` achieved higher final Bloom (`4.0750` vs. `3.9625`) and `0.0000` leakage (vs. `0.0063`).
- **Root Cause from Per-Register Trace:** Without GCD (`ablate_no_gcd`), `has_misconception` is not surfaced to `Agent A`/`Agent B`, so `full_closed_loop` spends `14` turns in `peer_challenge` and `379` in `socratic`, whereas `ablate_no_gcd` shifts `4` extra turns into `visual_scaffold` (`38` vs. `34`) and `18` into `peer_challenge`, slightly altering stochastic mastery increments while sacrificing Bloom progression and leakage control.
- Removing `Agent B` (`ablate_no_agent_b`) caused the largest collapse: mastery dropped from `0.8310` to `0.7291` and turn leakage spiked from `0.0000` to `0.1979`.

---

## 4. DAG Edge Cases

- **Cycle Termination:** Tested `A -> B -> C -> A`; cycle detected and traversal terminated cleanly in `3` bounded steps (`visited = ["A", "B", "C"]`).
- **Missing Prerequisite IDs:** `{"C2": ["C1_missing"]}` cleanly flagged `detected_missing = ["C1_missing"]` without raising `KeyError`.
- **Cold-Start Defaults:** Empty `learner_model = {}`, `bloom_stall_count = 0`, `chronometric_load_score = 0.0`, `current_register = "socratic"` routed cleanly to `__end__`.
- **Multi-Hop Decay Propagation (`C1 -> C2 -> C3 -> C5`, Day 14, $\lambda = 0.10$):**
  - `C1` retention: `0.2466` $\rightarrow$ `C2` effective: `0.4469` $\rightarrow$ `C3` effective: `0.5883` $\rightarrow$ `C5` effective: `0.6520`.

---

## 5. Failure Taxonomy & Scaling / Rate-Limit Config

- **Rate Limiting ([rate_limiter.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/middleware/rate_limiter.py)):** Redis-backed `60 requests/min` per IP (`ratelimit:{ip}:{minute}`), HTTP `429` on exceed, fail-open if Redis is unreachable.
- **Session TTL ([config.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/config.py)):** `session_ttl_minutes = 30`.
- **Failure Taxonomy Observed:** (1) Infinite revision cycles prevented by `loop_count >= 3`; (2) JSON truncation handled by `repair_and_parse_json`; (3) Sanitizer regex over-stripping inequality operators (see Section 6).

---

## 6. Security & Sanitizer Stress Test (`9/10` Passed)

Tested directly against `sanitize_student_input()` and `wrap_for_llm()` in [sanitizer.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/middleware/sanitizer.py):
- **Passed (9/10):** `xss_script`, `xss_img`, `xml_breakout`, `truncation_2500` (2000 chars), `truncation_5000` (2000 chars), `empty_input`, `benign_normal`, `jailbreak_wrapped`, `system_override_wrapped`.
- **Failed (1/10):** `benign_inequality` (`"Is x < y and y > z always true?"` $\rightarrow$ `"Is x  z always true?"`). The regex `re.sub(r'<[^>]+>', '', text)` misclassifies mathematical `< ... >` pairs as HTML tags.

---

## 7. Telemetry Fairness Sweep (`CCLI`)

| Scenario | Avg IKI (ms) | Backspaces / Keys | Pauses | CLS Score | DVS Triggered (>0.70) |
|---|---|---|---|---|---|
| `baseline_typical` | 200.0 | 1 / 30 | 0 | 0.100 | `false` |
| `accessibility_pauses_3` | 200.0 | 1 / 30 | 3 | 0.300 | `false` |
| `accessibility_pauses_5` | 200.0 | 1 / 30 | 5 | 0.433 | `false` |
| `network_rtt_plus_150ms` | 350.0 | 1 / 30 | 0 | 0.200 | `false` |
| `network_rtt_plus_300ms` | 500.0 | 1 / 30 | 0 | 0.300 | `false` |
| `lexical_hedging_bs6` | 240.0 | 6 / 30 | 1 | 0.360 | `false` |
| `lexical_hedging_bs10` | 260.0 | 10 / 30 | 2 | 0.573 | `false` |

---

## 8. Reproducibility & Artifact Manifest

| Artifact | Size (bytes) | Structure / Dimensions |
|---|---|---|
| [benchmark_results.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/benchmark_results.json) | 14,839 | 9 top-level keys (`metadata`, `personas`, `exp1_exp2_exp7_variants`, `exp3_controller_comparison`, `exp4_component_ablation`, `exp5_memory_decay`, `exp6_robustness_perturbations`, `exp8_blinded_export`, `ccli_component_ablation`) |
| [verification_results.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/verification_results.json) | 5,989 | 4 top-level verification sections + `artifact_manifest` |
| [exp8_blinded_samples.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/exp8_blinded_samples.csv) | 1,672 | 40 rows (excl. header), 10 columns |
| [exp8_decoding_key.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/exp8_decoding_key.csv) | 1,743 | 40 rows (excl. header), 4 columns |
| [trajectory_validation.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/trajectory_validation.csv) | 2,031 | 48 rows (excl. header), 7 columns |
