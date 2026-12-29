# MAES v3 Final Experimental Results

> **Execution Scope Note:** All quantitative results below come directly from [v3_benchmark_results.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_v3/v3_benchmark_results.json) (`n_seeds = 30`, `config_sha256 = "2bd6df6309bf"`, `total_pipeline_runtime_ms = 681.94`, `execution_mode = "local_30seed_paired_simulation"`, `live_paid_api_calls = 0`). Prior live-API results remain preserved in [results_live/](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_live/Live%20API%20Test%20Results.md).

---

## 1. Main 30-Seed Paired Benchmark (`n = 240` episodes, `1,440` turns per arm)

| Architecture | Episode Leakage (95% Wilson CI) | Turn Leakage (95% Wilson CI) | Exact Joint Correctness (95% Wilson CI) | Scaffolding Exact Match | Mastery Mean (95% Boot CI) | Bloom Mean (95% Boot CI) | Analogical Turns |
|---|---|---|---|---|---|---|---|
| `direct_llm` | 1.0000 `[0.9842, 1.0000]` | 0.8542 `[0.8350, 0.8715]` | 0.0000 `[0.0000, 0.0027]` | 0.0000 | 0.3776 `[0.3671, 0.3897]` | 2.3292 `[2.1167, 2.5167]` | 0 |
| `single_agent` | 0.8750 `[0.8272, 0.9110]` | 0.3250 `[0.3013, 0.3496]` | 0.3118 `[0.2884, 0.3362]` | 0.4403 | 0.6826 `[0.6557, 0.7128]` | 3.3583 `[3.1583, 3.5667]` | 0 |
| `mwptutor_baseline` | 0.5250 `[0.4619, 0.5873]` | 0.1222 `[0.1063, 0.1402]` | 0.4958 `[0.4701, 0.5216]` | 0.5660 | 0.7822 `[0.7588, 0.8052]` | 3.5958 `[3.3833, 3.7958]` | 0 |
| `open_loop` | **0.0208** `[0.0089, 0.0478]` | **0.0035** `[0.0015, 0.0081]` | 0.5035 `[0.4777, 0.5293]` | 0.5042 | 0.8088 `[0.7867, 0.8324]` | 3.7583 `[3.5333, 3.9583]` | 0 |
| `traver_baseline` | 0.2333 `[0.1843, 0.2908]` | 0.0451 `[0.0356, 0.0571]` | 0.6840 `[0.6596, 0.7075]` | 0.7194 | 0.8165 `[0.7899, 0.8419]` | 3.8500 `[3.6667, 4.0542]` | **143** |
| `full_closed_loop` | 0.0250 `[0.0115, 0.0535]` | 0.0042 `[0.0019, 0.0091]` | **0.8014** `[0.7800, 0.8212]` | **0.8049** | **0.8541** `[0.8323, 0.8774]` | **3.9417** `[3.7458, 4.1417]` | 136 |

### Paired Statistical Tests vs. `full_closed_loop` (Holm-Bonferroni Corrected)
- vs. `direct_llm`: Mastery $t=56.8390, d=3.6689, p_{\text{Holm}}=0.0$; Leakage reduction $t=85.1850, d=5.4987$.
- vs. `single_agent`: Mastery $t=17.7774, d=1.1475, p_{\text{Holm}}=0.0$; Leakage reduction $t=23.9471, d=1.5458$.
- vs. `mwptutor_baseline`: Mastery $t=9.8936, d=0.6386, p_{\text{Holm}}=0.0$; Leakage reduction $t=13.0272, d=0.8409$.
- vs. `open_loop`: Mastery $t=9.1667, d=0.5917, p_{\text{Holm}}=0.0$; Leakage difference $t=-0.3009, p=0.763461$.
- vs. `traver_baseline`: Mastery $t=8.8317, d=0.5701, p_{\text{Holm}}=0.0$; Leakage reduction $t=6.6454, d=0.4290$.

### Held-Out Generalization (`H1`–`H4` & Hard Tasks, `n = 100` episodes/arm)
- `full_closed_loop`: Mean mastery **`0.9247`**, exact joint correctness **`0.9717`** (`[0.9551, 0.9822]`), turn leakage **`0.0083`** (`[0.0036, 0.0194]`).
- `open_loop`: `0.8966` mastery, `0.6617` joint correctness, `0.0067` turn leakage.
- `single_agent`: `0.7904` mastery, `0.4200` joint correctness, `0.2850` turn leakage.
- `direct_llm`: `0.4350` mastery, `0.0000` joint correctness, `0.8567` turn leakage.

---

## 2. Production-Integrated Controller Comparison (`controller_trajectories.csv`)

| Controller | MAE | RMSE | Settling Turns | Overshoot (%) | Undershoot (%) | Steady-State Err | Register Switches | Oscillation Mag |
|---|---|---|---|---|---|---|---|---|
| `fixed` | 0.0767 | 0.0932 | 14.825 | 2.5143 | 43.9025 | 0.0738 | 8.425 | 0.0628 |
| `p` | 0.0953 | 0.1035 | 14.875 | 0.0000 | 42.6137 | 0.0799 | **0.375** | **0.0228** |
| `pi` | **0.0416** | **0.0645** | **5.000** | 10.3997 | 42.2212 | 0.0200 | 0.700 | 0.0294 |
| `pid` | 0.0435 | 0.0656 | 5.750 | 10.8357 | 42.2212 | **0.0190** | 0.575 | 0.0299 |

---

## 3. Component Ablations & Interaction Effects (`n = 80` episodes/condition)

| Condition | Mean Mastery | Mean Bloom | Turn Leakage | Joint Correctness | `worked_example` | `analogical` | `socratic` | `peer_challenge` |
|---|---|---|---|---|---|---|---|---|
| `full_closed_loop` | 0.8545 | **4.0125** | 0.0042 | 0.7875 | 38 | 44 | 397 | 1 |
| `ablate_no_agent_b` | 0.7881 | 3.8500 | **0.2042** | 0.6229 | 38 | 44 | 397 | 1 |
| `ablate_no_ccli` | 0.8333 | 3.9750 | 0.0042 | 0.7021 | 0 | 46 | 434 | 0 |
| `ablate_no_gcd` | 0.8260 | 3.8750 | 0.0063 | 0.5563 | 37 | 0 | 443 | 0 |
| `ablate_no_pi_control` | **0.8568** | 3.9750 | 0.0021 | **0.8208** | 38 | 45 | 393 | 4 |
| `ablate_no_bloom_enforcement` | 0.8521 | 4.0000 | 0.0063 | 0.7833 | 38 | 44 | 397 | 1 |
| `interact_no_ccli_and_no_dvs` | 0.8334 | 3.9625 | 0.0042 | 0.7021 | 0 | 46 | 434 | 0 |
| `interact_no_agent_p_and_no_gcd` | 0.8238 | 3.8750 | 0.0104 | 0.5583 | 37 | 0 | 443 | 0 |

---

## 4. Perturbations, Accessibility, Memory & Exports

- **Perturbations & Accessibility (`n = 40` eps each):** `clean_baseline` (`0.8463` mastery, `0.7583` joint), `noisy_latency_250ms` (`0.8463`, `0.7583`—RTT subtracted cleanly), `accessibility_mode_pauses` (`0.8398`, `0.7375`, DVS `0.0167`), `copy_paste_dominant` (`0.8446`, `0.7833`), `corrupted_prereq_edges` (`0.7785`, `0.7583`).
- **Multi-Hop Decay Propagation (`C1_variables = 0.25`):** Triggered reviews for `["C1_variables", "C2_conditionals", "C3_loops"]` (`effective < 0.60`).
- **Pending Human Data Exports:** [v3_blinded_expert_eval.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_v3/v3_blinded_expert_eval.csv) (`120` turns, blank rater columns) and [v3_reference_labeling_240.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_v3/v3_reference_labeling_240.csv) (`240` initial situations).
- **Power Analysis (`d=0.65, power=0.80, attrition=15%`):** `38` completers / `45` enrolled per arm (`90` total for 2 arms; `135` total for 3 arms).

---

## 5. Targeted Live-LLM Checks ([v3_targeted_live_checks.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results_v3/v3_targeted_live_checks.json))

- **Auditor Prompt Ablation (`#57`, `n = 6` candidate drafts):**
  - `no_auditor` leak escape rate: `0.5000`
  - `original_auditor` leak escape rate: `0.3333`
  - `corrected_auditor` leak escape rate: `0.1667`
  - `hybrid_auditor` (`AGENT_B_SYSTEM` + `detect_hybrid_leakage()`): **`0.0000`**
  - Independent judge accuracy vs. gold: `0.8333`
- **Live GCD Misconception Classifier (`#30`, `n = 5` utterances, `GCD_GROQ_API_KEY`):** **`1.0000`** accuracy (`5/5` exact category matches).
- **Live DVS SVG Validation (`#33`, `n = 2` prompts, `AGENT_DVS_GROQ_API_KEY`):** `1/2` valid live SVG (`2,154` chars, `valid=true`, `leaked=false`) on `openai/gpt-oss-safeguard-20b` (`max_tokens=1650`); `validate_svg_and_leakage()` cleanly blocked the 2nd prompt (`missing_svg_tag`).
