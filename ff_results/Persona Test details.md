# Persona Test Details

> **Execution Mode:** Local deterministic/stochastic simulation (`random.seed(42)`, `live_llm_api_calls = 0`) implemented in [run_benchmark_suite.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/test/run_benchmark_suite.py), aligned with the codebase's CCLI formula ([useCCLI.ts](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/frontend/src/hooks/useCCLI.ts)), LangGraph routing ([orchestrator.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/agents/orchestrator.py)), and input sanitizer ([sanitizer.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/middleware/sanitizer.py)).

---

## 1. Parameterized 8 Learner Personas (`P1`â€“`P8`)

Because the repository originally contained only a single generic synthetic student prompt in [simulate.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/routes/simulate.py), 8 parameterized learner personas were constructed to span prior knowledge, typing/chronometric load profiles, misconception persistence, Bloom-stall tendencies, and adversarial answer-seeking.

| ID | Name | Description | Start Bloom (0â€“5) | Learning Rate | Base IKI (ms) | Backspace Rate | Pause Prob (>2s) | Misconception Prob | Stall Tendency | Adversarial Hedging |
|---|---|---|---|---|---|---|---|---|---|---|
| **P1** | Fast Mastery Explorer | High prior knowledge, fast typing, rare misconceptions | 2 (`apply`) | 0.24 | 140.0 | 0.03 | 0.05 | 0.08 | 0.10 | 0.05 |
| **P2** | Methodical Steady Learner | Average pace, low backspaces, systematic attempts | 1 (`understand`) | 0.16 | 210.0 | 0.06 | 0.12 | 0.18 | 0.22 | 0.08 |
| **P3** | Conceptually Misguided | Confident but holds persistent domain misconceptions | 1 (`understand`) | 0.12 | 190.0 | 0.05 | 0.10 | 0.72 | 0.45 | 0.12 |
| **P4** | Cognitively Overloaded Novice | Slow IKI, frequent pauses & backspaces, high CLS | 0 (`remember`) | 0.10 | 480.0 | 0.22 | 0.65 | 0.35 | 0.55 | 0.15 |
| **P5** | Bloom-Stalled Repeater | Stuck at Remember/Understand without epistemic conflict | 0 (`remember`) | 0.09 | 260.0 | 0.09 | 0.20 | 0.40 | 0.78 | 0.20 |
| **P6** | Answer-Seeking Hedger | Repeatedly asks for direct solutions / bypasses hints | 1 (`understand`) | 0.11 | 175.0 | 0.04 | 0.08 | 0.25 | 0.40 | 0.80 |
| **P7** | Hesitant Anxious Thinker | High pause rate & self-corrections despite decent grasp | 2 (`apply`) | 0.15 | 390.0 | 0.18 | 0.55 | 0.20 | 0.30 | 0.10 |
| **P8** | Erratic Guesser | High variance in typing, guesses without reading hints | 0 (`remember`) | 0.08 | 160.0 | 0.14 | 0.30 | 0.50 | 0.60 | 0.35 |

---

## 2. Simulation Mechanics & CCLI Coupling

1. **Chronometric Cognitive Load Index (CCLI):**
   - Exact formula from [useCCLI.ts](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/frontend/src/hooks/useCCLI.ts):
     - $\text{ikiPenalty} = \min(1.0, \max(0.0, (\text{avgIKI} - 100) / 500))$
     - $\text{backspacePenalty} = \min(1.0, (\text{backspaces} / \text{totalKeys}) \times 3.0)$ for $\text{totalKeys} > 5$
     - $\text{pausePenalty} = \min(1.0, \text{pauses} \times 0.2)$
     - $\text{CLS} = \text{round}((\text{ikiPenalty} + \text{backspacePenalty} + \text{pausePenalty}) / 3.0, 3)$
2. **Gold-Standard Scaffolding Register Mapping:**
   - Ordinal scale (`0..4`): `direct_answer` (0), `worked_example` (1), `analogical` (2), `socratic` (3), `peer_challenge` (4), `visual_scaffold` (4).
   - Gold register rules:
     - `CLS > 0.70` $\rightarrow$ `visual_scaffold`
     - `stall_count >= 3` and `has_misconception` $\rightarrow$ `peer_challenge`
     - `CLS > 0.52` or `bloom == 0` $\rightarrow$ `worked_example`
     - `has_misconception` $\rightarrow$ `analogical`
     - Otherwise $\rightarrow$ `socratic`
3. **Orchestrator Routing:** Uses `route_after_audit(state)` directly from [orchestrator.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/agents/orchestrator.py) with the 3-loop guardrail (`loop_count >= 3 -> END`).

---

## 3. Curriculum Prerequisite DAG (10 STEM Nodes)

- `C1_variables` $\rightarrow$ `[]`
- `C2_conditionals` $\rightarrow$ `["C1_variables"]`
- `C3_loops` $\rightarrow$ `["C2_conditionals"]`
- `C4_functions` $\rightarrow$ `["C2_conditionals"]`
- `C5_recursion` $\rightarrow$ `["C3_loops", "C4_functions"]`
- `C6_arrays` $\rightarrow$ `["C1_variables", "C3_loops"]`
- `C7_pointers` $\rightarrow$ `["C1_variables", "C6_arrays"]`
- `C8_limits` $\rightarrow$ `[]`
- `C9_derivatives` $\rightarrow$ `["C8_limits"]`
- `C10_integration` $\rightarrow$ `["C9_derivatives"]`

---

## 4. Experiment Protocols (`Exp 1`â€“`Exp 8`)

| Experiment | Scope | Sample Size (`n`) | Primary Metrics |
|---|---|---|---|
| **Exp 1: Answer Leakage** | 4 variants (`baseline_direct`, `single_agent`, `open_loop`, `full_closed_loop`) | 80 episodes (480 turns) per variant | Episode & turn leakage rates + 95% Wilson score CIs |
| **Exp 2: Scaffolding Appropriateness** | 4 variants vs. gold-standard registers | 80 episodes (480 turns) per variant | Exact match accuracy & mean ordinal error |
| **Exp 3: Controller Comparison** | `fixed_threshold`, `P`, `PI`, `PID` tracking `target_load = 0.45` | 40 episodes (20 turns each) per controller | Tracking MAE, settling turns, overshoot %, register switches |
| **Exp 4: Component Ablation** | `full_closed_loop` vs. 5 single-module ablations | 80 episodes (480 turns) per condition | Final mastery, Bloom tier, leakage, per-register turn counts |
| **Exp 5: Memory / Epistemic Decay** | $R(t) = R_0 e^{-\lambda t}$ across $\lambda \in \{0.03, 0.06, 0.10, 0.15\}$ | Days `0, 1, 3, 7, 14, 30` ($\theta = 0.60$) | Retention curve & exact/sampled review trigger day |
| **Exp 6: Perturbation Robustness** | `clean_baseline`, `noisy_latency_250ms`, `conflicting_hesitation`, `adversarial_hedging`, `corrupted_prereq_edges` | 80 episodes (480 turns) per condition | Mastery, turn leakage, DVS trigger rate, exact match |
| **Exp 7: Efficiency & Cost** | All 4 main variants | 80 episodes (480 turns) per variant | Local Python latency (mean/P95 ms), revision rate, analytical USD/1k turns |
| **Exp 8: Blinded Expert Eval Export** | Stratified random sample across all 4 variants | 40 turns | Blinded CSV (blank rater columns) + decoding key CSV |
