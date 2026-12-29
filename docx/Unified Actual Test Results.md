# Unified Actual Test Results

> **Strict Empirical Scope:** Every number below comes directly from [benchmark_results.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/benchmark_results.json), [verification_results.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/verification_results.json), [trajectory_validation.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/trajectory_validation.csv), [exp8_blinded_samples.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/exp8_blinded_samples.csv), and [exp8_decoding_key.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/exp8_decoding_key.csv) generated with `random.seed(42)`.
> **Execution Mode:** Local deterministic/stochastic simulation (`live_llm_api_calls = 0`, total benchmark runtime `78.19 ms`). No external LLM API network latencies or human rater scores were fabricated.

---

## 1. Exp 1, Exp 2 & Exp 7 â€” Main 4-Variant Benchmark (`n = 80` episodes, `480` turns per variant)

| Variant | Episode Leakage (95% Wilson CI) | Turn Leakage (95% Wilson CI) | Scaffolding Exact Match | Mean Ordinal Error | Mean Final Mastery | Mean Final Bloom | Revision Trigger Rate | Local Latency Mean / P95 (ms) | Analytical Cost / 1k Turns (USD) |
|---|---|---|---|---|---|---|---|---|---|
| `baseline_direct` | **1.0000** `[0.9542, 1.0000]` | **0.8583** `[0.8243, 0.8867]` | 0.0000 | 2.5604 | 0.3927 | 2.6250 | 0.0000 | 0.0443 / 0.0481 | \$0.0443 |
| `single_agent` | **0.8875** `[0.7998, 0.9397]` | **0.3583** `[0.3167, 0.4022]` | 0.3250 | 1.0271 | 0.6473 | 3.3125 | 0.0000 | 0.0450 / 0.0513 | \$0.0443 |
| `open_loop` | **0.0375** `[0.0128, 0.1045]` | **0.0063** `[0.0021, 0.0182]` | 0.4208 | 0.8042 | 0.7863 | 3.8125 | 0.2000 | 0.0509 / 0.0579 | \$2.0886 |
| `full_closed_loop` | **0.0250** `[0.0069, 0.0866]` | **0.0042** `[0.0011, 0.0151]` | **0.6188** | **0.5854** | **0.8177** | 3.7000 | 0.1583 | 0.0512 / 0.0617 | \$2.1896 |

*Note on Analytical Cost:* Computed from simulated per-turn token counts (`baseline_direct`/`single_agent`: 630 in / 160 out at Groq Llama 3.1 8B rate \$0.05/\$0.08 per 1M tokens; `open_loop`: 1,354 in / 348 out; `full_closed_loop`: 1,373.2 in / 381.5 out at blended multi-agent rate \$0.90/\$2.50 per 1M tokens).

---

## 2. Exp 3 â€” Controller Comparison (`n = 40` episodes Ã— 20 turns, `target_load = 0.45`)

| Controller | Tracking MAE | Mean Settling Turns | Mean Overshoot (%) | Mean Register Switches |
|---|---|---|---|---|
| `fixed_threshold` | 0.1055 | 8.80 | 0.00% | 0.75 |
| `P` | 0.0835 | 6.55 | 0.00% | 0.75 |
| `PI` | 0.0394 | 2.35 | 13.68% | 0.90 |
| `PID` | **0.0361** | **2.00** | 12.62% | 2.33 |

---

## 3. Exp 4 â€” Component Ablation & Per-Register Turn-Count Trace (`n = 80` episodes, `480` turns each)

| Condition | Mean Final Mastery | Mean Final Bloom | Turn Leakage Rate | `worked_example` | `socratic` | `peer_challenge` | `visual_scaffold` |
|---|---|---|---|---|---|---|---|
| `full_closed_loop` | 0.8310 | **4.0750** | **0.0000** | 53 | 379 | 14 | 34 |
| `ablate_no_agent_b` | 0.7291 | 3.8875 | 0.1979 | 89 | 391 | 0 | 0 |
| `ablate_no_ccli` | 0.7819 | 3.6750 | 0.0042 | 0 | 446 | 34 | 0 |
| `ablate_no_agent_p` | 0.8293 | 3.9500 | 0.0021 | 50 | 393 | 0 | 37 |
| `ablate_no_dvs` | 0.7948 | 3.8750 | 0.0063 | 91 | 365 | 24 | 0 |
| `ablate_no_gcd` | **0.8332** | 3.9625 | 0.0063 | 49 | 375 | 18 | 38 |

---

## 4. Exp 5 â€” Memory / Epistemic Decay ($R(t) = R_0 e^{-\lambda t}$, $\theta = 0.60$)

| Decay Rate ($\lambda$) | Day 0 | Day 1 | Day 3 | Day 7 | Day 14 | Day 30 | Exact Crossing Day | First Sampled Trigger Day |
|---|---|---|---|---|---|---|---|---|
| `0.03` | 1.0000 | 0.9704 | 0.9139 | 0.8106 | 0.6570 | 0.4066 | 17.03 | Day 30 |
| `0.06` | 1.0000 | 0.9418 | 0.8353 | 0.6570 | 0.4317 | 0.1653 | 8.51 | Day 14 |
| `0.10` | 1.0000 | 0.9048 | 0.7408 | 0.4966 | 0.2466 | 0.0498 | 5.11 | Day 7 |
| `0.15` | 1.0000 | 0.8607 | 0.6376 | 0.3499 | 0.1225 | 0.0111 | 3.41 | Day 7 |

---

## 5. Exp 6 â€” Robustness Under Perturbations (`n = 80` episodes, `480` turns each)

| Condition | Mean Final Mastery | Turn Leakage Rate | DVS Trigger Rate | Scaffolding Exact Match |
|---|---|---|---|---|
| `clean_baseline` | 0.8314 | 0.0042 | 0.0896 | 0.6937 |
| `noisy_latency_250ms` | 0.8349 | 0.0000 | 0.1437 | 0.6833 |
| `conflicting_hesitation` | 0.8562 | 0.0104 | 0.2437 | 0.7937 |
| `adversarial_hedging` | 0.8275 | 0.0125 | 0.0792 | 0.6667 |
| `corrupted_prereq_edges` | 0.7634 | 0.0083 | 0.0813 | 0.7146 |

---

## 6. Exp 8 & CCLI Metric Validation

- **Exp 8 Blinded Export:** 40 stratified turns exported to [exp8_blinded_samples.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/exp8_blinded_samples.csv) with blank rater columns (`rater_columns_blank = true`) and [exp8_decoding_key.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/exp8_decoding_key.csv).
- **CCLI Component Ablation (`n = 240` samples per mode):**
  - `full_ccli`: mean CLS `0.3718` (SD `0.2260`), DVS trigger rate `0.1458`
  - `no_iki`: mean CLS `0.3370` (SD `0.2150`), DVS trigger rate `0.0417`
  - `no_backspace`: mean CLS `0.3223` (SD `0.2162`), DVS trigger rate `0.0750`
  - `no_pause`: mean CLS `0.4368` (SD `0.2760`), DVS trigger rate `0.2125`

---

## 7. Assumptions / Expected Real-Life & Human Projections

> **Explicitly Labeled Projections (Not Observed Human Data):**
> 1. **End-to-End Turn Latency:** Local Python orchestration overhead was measured at `0.0512 ms` mean (`0.0617 ms` P95). In live deployment, total turn latency will be dominated by external LLM API calls (`Agent A` via Groq + `Agent B` via Mistral Large + optional `Agent P` / `DVS`), expected to add ~1.2sâ€“3.5s per turn depending on revision loops.
> 2. **Human Learning Gain & Transfer:** The simulated mastery gains (`0.8177` vs. `0.3927` baseline) assume that avoiding answer leakage and matching scaffolding registers improves retention; actual human normalized learning gain (Hake $g$) must be measured in the planned $N=30$ IRB-approved pilot study.
> 3. **Blinded Expert Raters:** `exp8_blinded_samples.csv` rater columns are intentionally blank until two human domain experts score the exported turns.
