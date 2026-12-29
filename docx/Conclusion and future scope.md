# Conclusion and Future Scope

## 1. Empirical Summary Against Baselines

Across 80 simulated episodes (480 turns) per variant under `random.seed(42)`, the **Full Closed-Loop MAES** architecture (`Agent A + Agent B + CCLI + Agent P + DVS + GCD`) demonstrated substantial gains over single-agent and open-loop baselines:

- **Answer Leakage Suppression (Exp 1):** Reduced episode-level answer leakage from `1.0000` (`baseline_direct`) and `0.8875` (`single_agent`) down to `0.0250` (95% Wilson CI `[0.0069, 0.0866]`), and turn-level leakage from `0.8583` (`baseline_direct`) and `0.3583` (`single_agent`) to `0.0042` (`[0.0011, 0.0151]`).
- **Scaffolding Alignment (Exp 2):** Improved gold-register exact match from `0.3250` (`single_agent`) and `0.4208` (`open_loop`) to `0.6188`, while reducing mean ordinal scaffolding error from `1.0271` to `0.5854`.
- **Mastery & Bloom Progression (Exp 1 & Exp 4):** Achieved `0.8177` mean final mastery (`0.8310` in the Exp 4 ablation run) versus `0.3927` for `baseline_direct` and `0.6473` for `single_agent`. Ablating `Agent B` caused the steepest drop (`0.7291` mastery, `0.1979` turn leakage).
- **Closed-Loop Load Regulation (Exp 3):** Replacing fixed-threshold switching (`MAE = 0.1055`, `8.80` settling turns) with `PI` (`MAE = 0.0394`, `2.35` turns) or `PID` (`MAE = 0.0361`, `2.00` turns) substantially tightened cognitive load tracking.

---

## 2. AI-Dependency & Engagement Analysis

- **Preventing Learned Helplessness:** Direct-answer LLMs (`baseline_direct`) leak solutions on `85.83%` of turns, yielding only `0.3927` simulated mastery. By enforcing `Agent B` rubric audits and `Agent P` epistemic conflicts on Bloom stalls (`bloom_stall_count >= 3`), MAES sustains productive struggle without collapsing into answer-giving.
- **Modality Shifting Under Overload:** When `CCLI` detects high chronometric load (`CLS > 0.70`), `DVS` shifts delivery from text to inline SVG diagrams (`dvs_generator`), preventing cognitive overload from stalling progression (`ablate_no_dvs` dropped mastery from `0.8310` to `0.7948`).

---

## 3. Verified Open-Source & Managed Stack

All components verified in the current repository ([requirements.txt](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/requirements.txt), [package.json](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/frontend/package.json)):
- **Backend:** FastAPI, LangGraph (`StateGraph`), Pydantic Settings, `json-repair`, PyMuPDF (`fitz`), BeautifulSoup4, `youtube-transcript-api`.
- **LLM Routing:** Groq (`llama-3.1-8b-instant` for Agent A, DVS, GCD, Studio), Mistral (`mistral-large-latest` for Agent B & Agent P), OpenRouter (`mistralai/mistral-7b-instruct:free` for Agent S fallback).
- **Storage & Telemetry:** Supabase PostgreSQL (`pgvector` RAG), Neon Serverless PostgreSQL (`audit_logs`, `gcd_profiles`, `dvs_events`, `pedagogy_metrics`), Upstash Redis (session state & `60 req/min` rate limiting).
- **Frontend:** React, TypeScript, Vite, Tailwind CSS, custom `useCCLI` chronometric hook.

---

## 4. Concrete Future Work

1. **Fix Math Inequality Sanitizer Bug:** Update `sanitize_student_input()` in [sanitizer.py](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/backend/app/middleware/sanitizer.py) to use an HTML allowlist/parser (e.g., `bleach` or tag-name-specific regex) instead of `r'<[^>]+>'`, which currently strips valid math expressions like `x < y and y > z` (`9/10` stress test pass).
2. **Deploy PI/PID Controller in Production:** Upgrade `Agent B` / `Orchestrator` from fixed-threshold (`CLS > 0.70`) to the `PI` controller (`MAE = 0.0394`, `0.90` switches) to eliminate sluggish settling (`8.80` turns) without `PID`'s higher switching churn (`2.33`).
3. **Implement Exponential Epistemic Decay in `gcd_service.py`:** Add spaced-repetition review triggers ($R(t) = R_0 e^{-\lambda t} < 0.60$) and prerequisite-DAG propagation to `gcd_profiles`.
4. **Complete Human Expert Scoring & Pilot Study:** Have two blinded raters score [exp8_blinded_samples.csv](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/results/exp8_blinded_samples.csv) (compute Cohen's $\kappa$) and execute the $N=30$ human pilot study outlined in [MAES_IEEE_TLT_Blueprint.md](file:///c:/Codes/Multi-agent%20pedagogical%20system%20with%20Socratic%20tutoring/MAES_IEEE_TLT_Blueprint.md).
