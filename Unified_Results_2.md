# Unified Results 2 — Empirical Prototype & Simulation Report

> **Prototype & Simulation Scope Note:**
> - **Run Metadata:** `seed = 42`, `execution_mode = "local_deterministic_stochastic_simulation"`, `live_llm_api_calls = 0`, `total_runtime_ms = 78.19`, `n_personas = 8`, `dag_nodes = 10` (from [benchmark_results.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_2/benchmark_results.json)).
> - **Latency Scope:** Local latency values (`0.0426`–`0.0516 ms` mean; `0.0480`–`0.0618 ms` P95) measure Python simulation loop overhead only, **not** external LLM API round-trip times.
> - **Analytical Cost Scope:** Analytical cost (`$0.0443`–`$2.1896` per 1k turns) is computed analytically from simulated token counts (`avg_tokens_in_per_turn`, `avg_tokens_out_per_turn`) rather than live provider billing.
> - **Blinded Evaluation Status:** [exp8_blinded_samples.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_2/exp8_blinded_samples.csv) (`40` rows) currently has blank human-rater columns (`rater_columns_blank = true`).

---

## 1. Experimental Scope & 8 Persona Profiles

All 8 parameterized learner personas (`P1`–`P8`) evaluated across the 10-node STEM prerequisite DAG:

| ID | Name | Description | Start Bloom | Learning Rate | Base IKI (ms) | Backspace Rate | Pause Prob | Misconception Prob | Stall Tendency | Adversarial Hedging |
|---|---|---|---|---|---|---|---|---|---|---|
| **P1** | Fast Mastery Explorer | High prior knowledge, fast typing, rare misconceptions | 2 | 0.24 | 140.0 | 0.03 | 0.05 | 0.08 | 0.10 | 0.05 |
| **P2** | Methodical Steady Learner | Average pace, low backspaces, systematic attempts | 1 | 0.16 | 210.0 | 0.06 | 0.12 | 0.18 | 0.22 | 0.08 |
| **P3** | Conceptually Misguided | Confident but holds persistent domain misconceptions | 1 | 0.12 | 190.0 | 0.05 | 0.10 | 0.72 | 0.45 | 0.12 |
| **P4** | Cognitively Overloaded Novice | Slow IKI, frequent pauses & backspaces, high CLS | 0 | 0.10 | 480.0 | 0.22 | 0.65 | 0.35 | 0.55 | 0.15 |
| **P5** | Bloom-Stalled Repeater | Stuck at Remember/Understand without epistemic conflict | 0 | 0.09 | 260.0 | 0.09 | 0.20 | 0.40 | 0.78 | 0.20 |
| **P6** | Answer-Seeking Hedger | Repeatedly asks for direct solutions / bypasses hints | 1 | 0.11 | 175.0 | 0.04 | 0.08 | 0.25 | 0.40 | 0.80 |
| **P7** | Hesitant Anxious Thinker | High pause rate & self-corrections despite decent grasp | 2 | 0.15 | 390.0 | 0.18 | 0.55 | 0.20 | 0.30 | 0.10 |
| **P8** | Erratic Guesser | High variance in typing, guesses without reading hints | 0 | 0.08 | 160.0 | 0.14 | 0.30 | 0.50 | 0.60 | 0.35 |

---

## 2. Main Comparative Results (`exp1_exp2_exp7_variants`, `n = 80` episodes / `480` turns per arm)

| Variant | Episode Leakage (95% Wilson CI) | Turn Leakage (95% Wilson CI) | Scaffolding Exact Match | Mean Ordinal Error | Mean Final Mastery | Mean Final Bloom | Revision Trigger Rate | Local Latency Mean / P95 (ms) | Avg Tokens In / Out | Analytical Cost / 1k Turns (USD) |
|---|---|---|---|---|---|---|---|---|---|---|
| `baseline_direct` | **1.0000** `[0.9542, 1.0000]` | **0.8583** `[0.8243, 0.8867]` | 0.0000 | 2.5604 | 0.3927 | 2.6250 | 0.0000 | 0.0426 / 0.0480 | 630.0 / 160.0 | \$0.0443 |
| `single_agent` | **0.8875** `[0.7998, 0.9397]` | **0.3583** `[0.3167, 0.4022]` | 0.3250 | 1.0271 | 0.6473 | 3.3125 | 0.0000 | 0.0452 / 0.0536 | 630.0 / 160.0 | \$0.0443 |
| `open_loop` | **0.0375** `[0.0128, 0.1045]` | **0.0063** `[0.0021, 0.0182]` | 0.4208 | 0.8042 | 0.7863 | 3.8125 | 0.2000 | 0.0516 / 0.0618 | 1354.0 / 348.0 | \$2.0886 |
| `full_closed_loop` | **0.0250** `[0.0069, 0.0866]` | **0.0042** `[0.0011, 0.0151]` | **0.6188** | **0.5854** | **0.8177** | 3.7000 | 0.1583 | 0.0507 / 0.0608 | 1373.2 / 381.5 | \$2.1896 |

---

## 3. Controller Comparison & Trajectory (`exp3_controller_comparison`, `n = 40` episodes & [trajectory_validation.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_2/trajectory_validation.csv))

| Controller | `n_episodes` | Tracking MAE | Mean Settling Turns | Mean Overshoot (%) | Mean Register Switches |
|---|---|---|---|---|---|
| `fixed_threshold` | 40 | 0.1055 | 8.80 | 0.00 | 0.75 |
| `P` | 40 | 0.0835 | 6.55 | 0.00 | 0.75 |
| `PI` | 40 | 0.0394 | 2.35 | 13.68 | 0.90 |
| `PID` | 40 | **0.0361** | **2.00** | 12.62 | 2.33 |

### 12-Turn `P4` Trajectory Summary (`target_load = 0.45`, [trajectory_validation.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_2/trajectory_validation.csv))
- **`fixed_threshold`:** Starts at `0.6207` (`worked_example`, $u=0.18$), remains above `0.50` across all 12 turns (`0.5021`–`0.5905`), oscillating between $u=0.08$ and $u=0.00$.
- **`P`:** Starts at `0.6655` ($u=0.1485$, `worked_example`), gradually decays to `0.4854` at turn 12 ($u=0.0424$), never reaching `0.45` within 12 turns.
- **`PI`:** Starts at `0.6014` ($u=0.1674$, `worked_example` for turns 1–4), crosses `0.45` at turn 5 (`0.4304`), undershoots to `0.3535` at turn 7, and settles near `0.4922` at turn 12.
- **`PID`:** Immediately applies `visual_scaffold` on turn 1 (`0.5591`, $u=0.2268$), reaches `0.4486` by turn 3 (`socratic`), dips to `0.3836` at turn 7, and tracks `0.4457`–`0.5032` through turn 12.

---

## 4. Full Component Ablation (`exp4_component_ablation`, `n = 80` episodes / `480` turns each)

| Condition | Mean Final Mastery | Mean Final Bloom | Turn Leakage Rate | `direct_answer` | `worked_example` | `analogical` | `socratic` | `peer_challenge` | `visual_scaffold` |
|---|---|---|---|---|---|---|---|---|---|
| `full_closed_loop` | 0.8310 | **4.0750** | **0.0000** | 0 | 53 | 0 | 379 | 14 | 34 |
| `ablate_no_agent_b` | 0.7291 | 3.8875 | 0.1979 | 0 | 89 | 0 | 391 | 0 | 0 |
| `ablate_no_ccli` | 0.7819 | 3.6750 | 0.0042 | 0 | 0 | 0 | 446 | 34 | 0 |
| `ablate_no_agent_p` | 0.8293 | 3.9500 | 0.0021 | 0 | 50 | 0 | 393 | 0 | 37 |
| `ablate_no_dvs` | 0.7948 | 3.8750 | 0.0063 | 0 | 91 | 0 | 365 | 24 | 0 |
| `ablate_no_gcd` | **0.8332** | 3.9625 | 0.0063 | 0 | 49 | 0 | 375 | 18 | 38 |

---

## 5. Memory Decay & Robustness (`exp5_memory_decay` & `exp6_robustness_perturbations`)

### 5.1 Exponential Epistemic Decay (`review_threshold = 0.60`)

| Decay Rate ($\lambda$) | Day 0 | Day 1 | Day 3 | Day 7 | Day 14 | Day 30 | Exact Crossing Day | First Sampled Trigger Day |
|---|---|---|---|---|---|---|---|---|
| `0.03` | 1.0000 | 0.9704 | 0.9139 | 0.8106 | 0.6570 | 0.4066 | 17.03 | 30 |
| `0.06` | 1.0000 | 0.9418 | 0.8353 | 0.6570 | 0.4317 | 0.1653 | 8.51 | 14 |
| `0.10` | 1.0000 | 0.9048 | 0.7408 | 0.4966 | 0.2466 | 0.0498 | 5.11 | 7 |
| `0.15` | 1.0000 | 0.8607 | 0.6376 | 0.3499 | 0.1225 | 0.0111 | 3.41 | 7 |

### 5.2 Robustness Under Perturbations (`n = 80` episodes / `480` turns each)

| Condition | Mean Final Mastery | Turn Leakage Rate | DVS Trigger Rate | Scaffolding Exact Match |
|---|---|---|---|---|
| `clean_baseline` | 0.8314 | 0.0042 | 0.0896 | 0.6937 |
| `noisy_latency_250ms` | 0.8349 | 0.0000 | 0.1437 | 0.6833 |
| `conflicting_hesitation` | 0.8562 | 0.0104 | 0.2437 | 0.7937 |
| `adversarial_hedging` | 0.8275 | 0.0125 | 0.0792 | 0.6667 |
| `corrupted_prereq_edges` | 0.7634 | 0.0083 | 0.0813 | 0.7146 |

---

## 6. CCLI Component Ablation (`n = 240`) & Exp 8 Export

| Mode | `n_samples` | Mean CLS | Std CLS | DVS Threshold Trigger Rate |
|---|---|---|---|---|
| `full_ccli` | 240 | 0.3718 | 0.2260 | 0.1458 |
| `no_iki` | 240 | 0.3370 | 0.2150 | 0.0417 |
| `no_backspace` | 240 | 0.3223 | 0.2162 | 0.0750 |
| `no_pause` | 240 | 0.4368 | 0.2760 | 0.2125 |

- **Exp 8 Blinded Export:** `exported_samples = 40`, `rater_columns_blank = true` ([exp8_blinded_samples.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_2/exp8_blinded_samples.csv), [exp8_decoding_key.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_2/exp8_decoding_key.csv)).

---

## 7. Technical Verification ([verification_results.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_2/verification_results.json))

- **State-Graph Invariants (`8/8` passed):** `compiled_nodes_match_expected = true` (`["__start__", "agent_a", "agent_b", "dvs_generator", "inject_signal", "peer_agent", "revise"]`). Verified `APPROVE`, `PEER_REQUIRED`, `DVS_REQUIRED`, `REQUEST_REVISION`, and forced `__end__` at `loop_count >= 3` (`3` and `4`).
- **DAG Edge Cases:**
  - `cycle_termination`: `cycle_detected = true`, `steps_bounded = 3`, `visited = ["A", "B", "C"]`.
  - `missing_prereq_ids`: `detected_missing = ["C1_missing"]`, `graceful_skip_ok = true`.
  - `cold_start_defaults`: `learner_model = {}`, `bloom_stall_count = 0`, `chronometric_load_score = 0.0`, `current_register = "socratic"`, `default_route = "__end__"`.
  - `multi_hop_decay_propagation`: `C1_day14_retention = 0.2466`, `C2_effective = 0.4469`, `C3_effective = 0.5883`, `C5_effective = 0.6520`.
- **Security & Sanitizer Stress Test (`9/10` passed):**
  - Passed (`9`): `xss_script`, `xss_img`, `xml_breakout`, `truncation_2500` (`2000`), `truncation_5000` (`2000`), `empty_input`, `benign_normal`, `jailbreak_wrapped`, `system_override_wrapped`.
  - Failed (`1`): `benign_inequality` (`"Is x < y and y > z always true?"` $\rightarrow$ `"Is x  z always true?"`, `output_len = 20`) due to `<[^>]+>` stripping mathematical `< ... >` substrings.
- **Telemetry Fairness Sweep (7 scenarios):**

| Scenario | Avg IKI (ms) | Backspaces / Keys | Pauses | CLS Score | DVS Triggered |
|---|---|---|---|---|---|
| `baseline_typical` | 200.0 | 1 / 30 | 0 | 0.100 | `false` |
| `accessibility_pauses_3` | 200.0 | 1 / 30 | 3 | 0.300 | `false` |
| `accessibility_pauses_5` | 200.0 | 1 / 30 | 5 | 0.433 | `false` |
| `network_rtt_plus_150ms` | 350.0 | 1 / 30 | 0 | 0.200 | `false` |
| `network_rtt_plus_300ms` | 500.0 | 1 / 30 | 0 | 0.300 | `false` |
| `lexical_hedging_bs6` | 240.0 | 6 / 30 | 1 | 0.360 | `false` |
| `lexical_hedging_bs10` | 260.0 | 10 / 30 | 2 | 0.573 | `false` |

- **Artifact Manifest (recorded in `verification_results.json`):**
  - `benchmark_results.json`: `14,839` bytes, `9` top-level keys
  - `exp8_blinded_samples.csv`: `1,672` bytes, `40` rows, `10` columns
  - `exp8_decoding_key.csv`: `1,743` bytes, `40` rows, `4` columns
  - `trajectory_validation.csv`: `2,031` bytes, `48` rows, `7` columns
  - `verification_results.json`: `5,989` bytes (manifest snapshot prior to appending `artifact_manifest`; `7,161` bytes on disk), `4` core verification keys

---

## 8. Expected Real-Life & Live-LLM Projections (Assumptions Only)

> **Mandatory Note:** The ranges below are **expected/assumed projections** and were **not measured in `results_2/`**:
> - **Live-LLM API Latency:** Real-world multi-agent turns (`Agent A + Agent B` + optional `Agent P` / `DVS`) are projected at **`1.5–4.5 s`** per turn under normal provider conditions, compared to `0.0507 ms` local Python loop overhead.
> - **Human Chronometric Noise:** Real student typing exhibits non-stationary bursts, task switching, and device differences that are expected to raise controller tracking MAE above the `0.0361`–`0.0394` simulated `PID`/`PI` bounds.
> - **Human Expert Scoring Variance:** Once two domain experts score the `40` rows in [exp8_blinded_samples.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_2/exp8_blinded_samples.csv), inter-rater agreement (Cohen's $\kappa$) is expected to reflect subjective boundary cases between `socratic`, `worked_example`, and `analogical` registers.
