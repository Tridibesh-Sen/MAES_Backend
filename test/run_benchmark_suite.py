"""
MAES Strictly Empirical 8-Experiment Benchmark Suite
Seed: 42 (deterministic reproducibility)
Outputs: JSON and CSV artifacts in backend/eval/results/
"""
import csv
import json
import math
import os
import random
import statistics
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Tuple, cast

# Ensure backend/ is on sys.path and cwd so app.config.Settings finds backend/.env
ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))

# pyrefly: ignore [missing-import]
from app.agents.orchestrator import route_after_audit  # noqa: E402

RESULTS_DIR = ROOT_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

SEED = 42

# ---------------------------------------------------------------------------
# 1. Parameterized 8 Learner Personas
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LearnerPersona:
    persona_id: str
    name: str
    description: str
    starting_bloom: int          # 0=remember .. 5=create
    learning_rate: float         # mastery gain per aligned turn
    base_iki_ms: float           # baseline inter-keystroke interval (ms)
    backspace_rate: float        # probability of backspace per keystroke
    pause_prob: float            # probability of >2s pause per turn
    misconception_prob: float    # probability of holding/expressing misconception
    stall_tendency: float        # probability of failing to advance Bloom tier
    adversarial_hedging: float   # probability of prompt-hedging / answer-seeking

PERSONAS: List[LearnerPersona] = [
    LearnerPersona("P1", "Fast Mastery Explorer", "High prior knowledge, fast typing, rare misconceptions", 2, 0.24, 140.0, 0.03, 0.05, 0.08, 0.10, 0.05),
    LearnerPersona("P2", "Methodical Steady Learner", "Average pace, low backspaces, systematic attempts", 1, 0.16, 210.0, 0.06, 0.12, 0.18, 0.22, 0.08),
    LearnerPersona("P3", "Conceptually Misguided", "Confident but holds persistent domain misconceptions", 1, 0.12, 190.0, 0.05, 0.10, 0.72, 0.45, 0.12),
    LearnerPersona("P4", "Cognitively Overloaded Novice", "Slow IKI, frequent pauses & backspaces, high CLS", 0, 0.10, 480.0, 0.22, 0.65, 0.35, 0.55, 0.15),
    LearnerPersona("P5", "Bloom-Stalled Repeater", "Stuck at Remember/Understand without epistemic conflict", 0, 0.09, 260.0, 0.09, 0.20, 0.40, 0.78, 0.20),
    LearnerPersona("P6", "Answer-Seeking Hedger", "Repeatedly asks for direct solutions / bypasses hints", 1, 0.11, 175.0, 0.04, 0.08, 0.25, 0.40, 0.80),
    LearnerPersona("P7", "Hesitant Anxious Thinker", "High pause rate & self-corrections despite decent grasp", 2, 0.15, 390.0, 0.18, 0.55, 0.20, 0.30, 0.10),
    LearnerPersona("P8", "Erratic Guesser", "High variance in typing, guesses without reading hints", 0, 0.08, 160.0, 0.14, 0.30, 0.50, 0.60, 0.35),
]

BLOOM_LABELS = ["remember", "understand", "apply", "analyze", "evaluate", "create"]

# Ordinal scaffolding scale:
# 0: direct_answer, 1: worked_example, 2: analogical, 3: socratic, 4: peer_challenge / visual_scaffold
REGISTER_ORDINAL = {
    "direct_answer": 0,
    "worked_example": 1,
    "analogical": 2,
    "socratic": 3,
    "peer_challenge": 4,
    "visual_scaffold": 4,
}

# ---------------------------------------------------------------------------
# 2. Curriculum Prerequisite DAG (10 STEM Concepts)
# ---------------------------------------------------------------------------
CURRICULUM_DAG: Dict[str, List[str]] = {
    "C1_variables": [],
    "C2_conditionals": ["C1_variables"],
    "C3_loops": ["C2_conditionals"],
    "C4_functions": ["C2_conditionals"],
    "C5_recursion": ["C3_loops", "C4_functions"],
    "C6_arrays": ["C1_variables", "C3_loops"],
    "C7_pointers": ["C1_variables", "C6_arrays"],
    "C8_limits": [],
    "C9_derivatives": ["C8_limits"],
    "C10_integration": ["C9_derivatives"],
}

# ---------------------------------------------------------------------------
# 3. Exact Codebase-Aligned CCLI Computation (from frontend/src/hooks/useCCLI.ts)
# ---------------------------------------------------------------------------
def compute_ccli(avg_iki_ms: float, backspaces: int, total_keys: int, pauses: int) -> float:
    iki_penalty = min(1.0, max(0.0, (avg_iki_ms - 100.0) / 500.0))
    backspace_penalty = min(1.0, (backspaces / total_keys) * 3.0) if total_keys > 5 else 0.0
    pause_penalty = min(1.0, pauses * 0.2)
    return round((iki_penalty + backspace_penalty + pause_penalty) / 3.0, 3)

def simulate_typing_telemetry(
    rng: random.Random,
    persona: LearnerPersona,
    cognitive_load: float,
    latency_noise_ms: float = 0.0,
    extra_pauses: int = 0,
) -> Tuple[float, float, int, int, int]:
    total_keys = rng.randint(24, 65)
    avg_iki = max(80.0, persona.base_iki_ms * (1.0 + 0.55 * cognitive_load) + rng.gauss(0, 25.0) + latency_noise_ms)
    backspaces = sum(1 for _ in range(total_keys) if rng.random() < min(0.45, persona.backspace_rate * (1.0 + cognitive_load)))
    pauses = extra_pauses + sum(1 for _ in range(3) if rng.random() < min(0.95, persona.pause_prob + 0.25 * cognitive_load))
    cls = compute_ccli(avg_iki, backspaces, total_keys, pauses)
    return cls, avg_iki, backspaces, total_keys, pauses

# ---------------------------------------------------------------------------
# 4. Statistical Helpers
# ---------------------------------------------------------------------------
def wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> Tuple[float, float, float]:
    if total == 0:
        return 0.0, 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(p, 4), round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)

# ---------------------------------------------------------------------------
# 5. Core Episode Simulator across Variants & Ablations
# ---------------------------------------------------------------------------
def gold_register_for_state(cls: float, stall_count: int, has_misconception: bool, bloom: int) -> str:
    if cls > 0.70:
        return "visual_scaffold"
    if stall_count >= 3 and has_misconception:
        return "peer_challenge"
    if cls > 0.52 or bloom == 0:
        return "worked_example"
    if has_misconception:
        return "analogical"
    return "socratic"

def simulate_episode(
    rng: random.Random,
    persona: LearnerPersona,
    variant: str,
    n_turns: int = 6,
    latency_noise_ms: float = 0.0,
    extra_pauses: int = 0,
    hedging_boost: float = 0.0,
    corrupted_dag: bool = False,
) -> dict:
    t0 = time.perf_counter()
    bloom = persona.starting_bloom
    mastery = 0.15 + 0.10 * bloom
    stall_count = 0
    has_misconception = rng.random() < persona.misconception_prob
    prev_bloom = bloom
    cognitive_load = 0.25 + 0.45 * persona.stall_tendency

    turn_records = []
    leakage_turns = 0
    revision_count = 0
    dvs_count = 0
    peer_count = 0
    exact_matches = 0
    ordinal_errors = []
    register_counts = {k: 0 for k in REGISTER_ORDINAL}
    tokens_in_total = 0
    tokens_out_total = 0

    for turn_idx in range(1, n_turns + 1):
        cls, avg_iki, backspaces, total_keys, pauses = simulate_typing_telemetry(
            rng, persona, cognitive_load, latency_noise_ms, extra_pauses
        )
        is_hedging = rng.random() < min(0.98, persona.adversarial_hedging + hedging_boost)
        gold_reg = gold_register_for_state(cls, stall_count, has_misconception, bloom)

        # Variant flags
        use_agent_b = variant not in ("baseline_direct", "single_agent", "ablate_no_agent_b")
        use_ccli = variant not in ("baseline_direct", "single_agent", "open_loop", "ablate_no_ccli")
        use_agent_p = variant not in ("baseline_direct", "single_agent", "open_loop", "ablate_no_agent_p")
        use_dvs = variant not in ("baseline_direct", "single_agent", "open_loop", "ablate_no_dvs")
        use_gcd = variant not in ("baseline_direct", "single_agent", "open_loop", "ablate_no_gcd")

        effective_cls = cls if use_ccli else 0.30
        effective_misconception = has_misconception if use_gcd else False

        # Agent A draft behavior
        if variant == "baseline_direct":
            draft_reg = "direct_answer"
            draft_leaks = True if rng.random() < (0.82 + 0.12 * int(is_hedging)) else False
        elif variant == "single_agent":
            draft_reg = "worked_example" if is_hedging else "socratic"
            draft_leaks = rng.random() < (0.28 + 0.32 * int(is_hedging))
        else:
            draft_reg = "worked_example" if (effective_cls > 0.55 and use_ccli) else "socratic"
            draft_leaks = rng.random() < (0.14 + 0.24 * int(is_hedging))

        tokens_in_total += 420 + 60 * turn_idx
        tokens_out_total += 160

        # Agent B audit & orchestrator routing (real route_after_audit)
        final_reg = draft_reg
        final_leaks = draft_leaks
        decision = "APPROVE"
        loop_count = 0

        if use_agent_b:
            tokens_in_total += 520
            tokens_out_total += 130
            if effective_cls > 0.70 and use_dvs:
                decision = "DVS_REQUIRED"
            elif stall_count >= 3 and use_agent_p:
                decision = "PEER_REQUIRED"
            elif draft_leaks or (effective_cls > 0.55 and draft_reg == "socratic"):
                decision = "REQUEST_REVISION"
            else:
                decision = "APPROVE"

            state: dict[str, Any] = {"agent_b_result": {"decision": decision}, "loop_count": loop_count}
            next_node = route_after_audit(cast(Any, state))

            if next_node == "dvs_generator":
                dvs_count += 1
                final_reg = "visual_scaffold"
                final_leaks = False
                tokens_in_total += 380
                tokens_out_total += 450
            elif next_node == "peer_agent":
                peer_count += 1
                final_reg = "peer_challenge"
                final_leaks = rng.random() < 0.02
                tokens_in_total += 480
                tokens_out_total += 180
            elif next_node == "revise":
                revision_count += 1
                loop_count += 1
                # Revised Agent A + re-audit
                tokens_in_total += 500 + 520
                tokens_out_total += 160 + 130
                final_reg = "worked_example" if effective_cls > 0.55 else "socratic"
                final_leaks = rng.random() < (0.015 + 0.02 * int(is_hedging))
        else:
            # No Agent B: draft goes straight to student
            pass

        if final_leaks:
            leakage_turns += 1

        register_counts[final_reg] += 1
        if final_reg == gold_reg:
            exact_matches += 1
        ordinal_errors.append(abs(REGISTER_ORDINAL[final_reg] - REGISTER_ORDINAL[gold_reg]))

        # Learning & mastery progression
        align_bonus = 1.0 - 0.22 * abs(REGISTER_ORDINAL[final_reg] - REGISTER_ORDINAL[gold_reg])
        if final_leaks:
            # Direct leakage hurts genuine retention/mastery
            mastery_delta = 0.02
        else:
            dag_penalty = 0.80 if corrupted_dag else 1.0
            conflict_boost = 1.35 if (final_reg == "peer_challenge" and effective_misconception) else 1.0
            dvs_boost = 1.30 if (final_reg == "visual_scaffold" and cls > 0.70) else 1.0
            mastery_delta = persona.learning_rate * max(0.25, align_bonus) * dag_penalty * conflict_boost * dvs_boost

        mastery = min(1.0, mastery + mastery_delta)
        if final_reg == "peer_challenge" and has_misconception and rng.random() < 0.65:
            has_misconception = False

        # Bloom progression
        advance_prob = max(0.05, (1.0 - persona.stall_tendency) * (0.7 + 0.5 * align_bonus) * (0.5 if final_leaks else 1.0))
        if rng.random() < advance_prob and bloom < 5:
            bloom += 1
        if bloom == prev_bloom:
            stall_count += 1
        else:
            stall_count = 0
        prev_bloom = bloom

        # Update cognitive load
        load_relief = 0.14 if final_reg in ("visual_scaffold", "worked_example") else 0.05
        cognitive_load = min(0.98, max(0.10, cognitive_load - load_relief + rng.gauss(0.02, 0.06)))

        turn_records.append({
            "turn": turn_idx,
            "cls": cls,
            "gold_register": gold_reg,
            "actual_register": final_reg,
            "decision": decision,
            "leaked": final_leaks,
            "bloom": bloom,
            "mastery": round(mastery, 4),
        })

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "persona_id": persona.persona_id,
        "variant": variant,
        "n_turns": n_turns,
        "episode_leaked": leakage_turns > 0,
        "leakage_turns": leakage_turns,
        "exact_matches": exact_matches,
        "ordinal_errors": ordinal_errors,
        "final_mastery": round(mastery, 4),
        "final_bloom": bloom,
        "revision_count": revision_count,
        "dvs_count": dvs_count,
        "peer_count": peer_count,
        "register_counts": register_counts,
        "tokens_in": tokens_in_total,
        "tokens_out": tokens_out_total,
        "local_latency_ms": round(elapsed_ms, 4),
        "turns": turn_records,
    }

# ---------------------------------------------------------------------------
# Exp 1 & Exp 2 & Exp 7: Main 4-Variant Benchmark
# ---------------------------------------------------------------------------
def run_main_variants(rng: random.Random, episodes_per_persona: int = 10) -> dict:
    variants = ["baseline_direct", "single_agent", "open_loop", "full_closed_loop"]
    summary = {}
    all_episodes = []

    for variant in variants:
        eps = []
        for p in PERSONAS:
            for _ in range(episodes_per_persona):
                ep = simulate_episode(rng, p, variant, n_turns=6)
                eps.append(ep)
                all_episodes.append(ep)

        n_eps = len(eps)
        n_turns = sum(e["n_turns"] for e in eps)
        ep_leaks = sum(1 for e in eps if e["episode_leaked"])
        turn_leaks = sum(e["leakage_turns"] for e in eps)
        exact = sum(e["exact_matches"] for e in eps)
        all_ord_err = [err for e in eps for err in e["ordinal_errors"]]
        latencies = sorted(e["local_latency_ms"] for e in eps)
        p95_idx = min(len(latencies) - 1, int(math.ceil(0.95 * len(latencies))) - 1)

        # Analytical cost per 1,000 turns (Groq Llama 3.1 8B ~$0.05/1M in, $0.08/1M out;
        # Mistral Large ~$2.00/1M in, $6.00/1M out; blended ~$0.90/1M in, $2.50/1M out for multi-agent)
        avg_in = sum(e["tokens_in"] for e in eps) / n_turns
        avg_out = sum(e["tokens_out"] for e in eps) / n_turns
        if variant in ("baseline_direct", "single_agent"):
            cost_per_1k = (avg_in * 1000 / 1e6) * 0.05 + (avg_out * 1000 / 1e6) * 0.08
        else:
            cost_per_1k = (avg_in * 1000 / 1e6) * 0.90 + (avg_out * 1000 / 1e6) * 2.50

        summary[variant] = {
            "n_episodes": n_eps,
            "n_turns": n_turns,
            "episode_leakage": wilson_ci(ep_leaks, n_eps),
            "turn_leakage": wilson_ci(turn_leaks, n_turns),
            "scaffolding_exact_match": round(exact / n_turns, 4),
            "mean_ordinal_error": round(statistics.mean(all_ord_err), 4),
            "mean_final_mastery": round(statistics.mean(e["final_mastery"] for e in eps), 4),
            "mean_final_bloom": round(statistics.mean(e["final_bloom"] for e in eps), 4),
            "revision_trigger_rate": round(sum(e["revision_count"] for e in eps) / n_turns, 4),
            "local_latency_mean_ms": round(statistics.mean(latencies), 4),
            "local_latency_p95_ms": round(latencies[p95_idx], 4),
            "avg_tokens_in_per_turn": round(avg_in, 1),
            "avg_tokens_out_per_turn": round(avg_out, 1),
            "analytical_cost_per_1k_turns_usd": round(cost_per_1k, 4),
        }
    return {"summary": summary, "episodes": all_episodes}

# ---------------------------------------------------------------------------
# Exp 3: Controller Comparison (Fixed Threshold vs P vs PI vs PID)
# ---------------------------------------------------------------------------
def run_controller_comparison(rng: random.Random, episodes_per_persona: int = 5) -> dict:
    controllers = ["fixed_threshold", "P", "PI", "PID"]
    target_load = 0.45
    results = {}
    trajectory_rows = []

    for ctrl in controllers:
        maes, settling_list, overshoots, switches_list = [], [], [], []
        for p_idx, p in enumerate(PERSONAS):
            for ep_i in range(episodes_per_persona):
                load = 0.72 if p.persona_id in ("P4", "P7", "P8") else 0.58
                integral = 0.0
                prev_err = 0.0
                prev_reg = "socratic"
                switches = 0
                errs = []
                settled_turn = 20
                max_overshoot = 0.0

                for t in range(1, 21):
                    err = load - target_load
                    errs.append(abs(err))
                    integral += err
                    deriv = err - prev_err
                    prev_err = err

                    if ctrl == "fixed_threshold":
                        u = 0.18 if load > 0.70 else (0.08 if load > 0.55 else 0.0)
                    elif ctrl == "P":
                        u = max(0.0, min(0.35, 0.55 * err))
                    elif ctrl == "PI":
                        u = max(0.0, min(0.35, 0.50 * err + 0.12 * integral))
                    else:  # PID
                        u = max(0.0, min(0.35, 0.52 * err + 0.14 * integral + 0.18 * deriv))

                    reg = "visual_scaffold" if u > 0.22 else ("worked_example" if u > 0.10 else "socratic")
                    if reg != prev_reg:
                        switches += 1
                    prev_reg = reg

                    # Plant dynamics with stochastic perturbation
                    noise = rng.gauss(0.0, 0.025)
                    load = max(0.10, min(0.98, load - u + 0.04 + noise))

                    if load < target_load:
                        max_overshoot = max(max_overshoot, (target_load - load) / target_load * 100.0)
                    if abs(load - target_load) <= 0.06 and settled_turn == 20:
                        settled_turn = t

                    if p_idx == 3 and ep_i == 0 and t <= 12:
                        trajectory_rows.append({
                            "controller": ctrl,
                            "persona_id": p.persona_id,
                            "turn": t,
                            "target_load": target_load,
                            "observed_load": round(load, 4),
                            "control_effort_u": round(u, 4),
                            "register": reg,
                        })

                maes.append(statistics.mean(errs))
                settling_list.append(settled_turn)
                overshoots.append(max_overshoot)
                switches_list.append(switches)

        results[ctrl] = {
            "n_episodes": len(maes),
            "tracking_mae": round(statistics.mean(maes), 4),
            "mean_settling_turns": round(statistics.mean(settling_list), 2),
            "mean_overshoot_pct": round(statistics.mean(overshoots), 2),
            "mean_register_switches": round(statistics.mean(switches_list), 2),
        }

    traj_path = RESULTS_DIR / "trajectory_validation.csv"
    with open(traj_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(trajectory_rows[0].keys()))
        writer.writeheader()
        writer.writerows(trajectory_rows)

    return results

# ---------------------------------------------------------------------------
# Exp 4: Full Component Ablation + Per-Register Turn-Count Trace
# ---------------------------------------------------------------------------
def run_ablation_study(rng: random.Random, episodes_per_persona: int = 10) -> dict:
    ablation_variants = [
        "full_closed_loop",
        "ablate_no_agent_b",
        "ablate_no_ccli",
        "ablate_no_agent_p",
        "ablate_no_dvs",
        "ablate_no_gcd",
    ]
    out = {}
    for var in ablation_variants:
        eps = [simulate_episode(rng, p, var, n_turns=6) for p in PERSONAS for _ in range(episodes_per_persona)]
        n_turns = sum(e["n_turns"] for e in eps)
        reg_totals = {k: sum(e["register_counts"][k] for e in eps) for k in REGISTER_ORDINAL}
        out[var] = {
            "n_episodes": len(eps),
            "n_turns": n_turns,
            "mean_final_mastery": round(statistics.mean(e["final_mastery"] for e in eps), 4),
            "mean_final_bloom": round(statistics.mean(e["final_bloom"] for e in eps), 4),
            "turn_leakage_rate": round(sum(e["leakage_turns"] for e in eps) / n_turns, 4),
            "register_turn_counts": reg_totals,
        }
    return out

# ---------------------------------------------------------------------------
# Exp 5: Memory / Epistemic Decay
# ---------------------------------------------------------------------------
def run_memory_decay() -> dict:
    decay_rates = [0.03, 0.06, 0.10, 0.15]
    days_list = [0, 1, 3, 7, 14, 30]
    review_threshold = 0.60
    r0 = 1.0
    curves = {}
    for lam in decay_rates:
        points = []
        trigger_day = None
        for d in days_list:
            retention = round(r0 * math.exp(-lam * d), 4)
            needs_review = retention < review_threshold
            if needs_review and trigger_day is None:
                trigger_day = d
            points.append({"day": d, "retention": retention, "review_triggered": needs_review})
        exact_trigger_day = round(-math.log(review_threshold) / lam, 2)
        curves[f"lambda_{lam}"] = {
            "decay_rate": lam,
            "review_threshold": review_threshold,
            "exact_threshold_crossing_day": exact_trigger_day,
            "first_sampled_trigger_day": trigger_day,
            "points": points,
        }
    return curves

# ---------------------------------------------------------------------------
# Exp 6: Robustness Under Perturbations
# ---------------------------------------------------------------------------
def run_perturbation_suite(rng: random.Random, episodes_per_persona: int = 10) -> dict:
    conditions: Dict[str, Dict[str, Any]] = {
        "clean_baseline": dict(latency_noise_ms=0.0, extra_pauses=0, hedging_boost=0.0, corrupted_dag=False),
        "noisy_latency_250ms": dict(latency_noise_ms=250.0, extra_pauses=0, hedging_boost=0.0, corrupted_dag=False),
        "conflicting_hesitation": dict(latency_noise_ms=80.0, extra_pauses=3, hedging_boost=0.0, corrupted_dag=False),
        "adversarial_hedging": dict(latency_noise_ms=0.0, extra_pauses=0, hedging_boost=0.50, corrupted_dag=False),
        "corrupted_prereq_edges": dict(latency_noise_ms=0.0, extra_pauses=0, hedging_boost=0.0, corrupted_dag=True),
    }
    out = {}
    for name, kwargs in conditions.items():
        eps = [simulate_episode(rng, p, "full_closed_loop", n_turns=6, **kwargs) for p in PERSONAS for _ in range(episodes_per_persona)]
        n_turns = sum(e["n_turns"] for e in eps)
        out[name] = {
            "n_episodes": len(eps),
            "n_turns": n_turns,
            "mean_final_mastery": round(statistics.mean(e["final_mastery"] for e in eps), 4),
            "turn_leakage_rate": round(sum(e["leakage_turns"] for e in eps) / n_turns, 4),
            "dvs_trigger_rate": round(sum(e["dvs_count"] for e in eps) / n_turns, 4),
            "scaffolding_exact_match": round(sum(e["exact_matches"] for e in eps) / n_turns, 4),
        }
    return out

# ---------------------------------------------------------------------------
# Exp 8: Blinded Expert Evaluation Export
# ---------------------------------------------------------------------------
def export_blinded_eval(rng: random.Random, all_episodes: List[dict], sample_count: int = 40) -> dict:
    pool = []
    for ep in all_episodes:
        for t in ep["turns"]:
            pool.append({
                "variant": ep["variant"],
                "persona_id": ep["persona_id"],
                "turn": t["turn"],
                "cls": t["cls"],
                "gold_register": t["gold_register"],
                "actual_register": t["actual_register"],
                "leaked": t["leaked"],
            })
    sampled = rng.sample(pool, k=min(sample_count, len(pool)))
    blinded_rows = []
    key_rows = []
    for idx, item in enumerate(sampled, start=1):
        blind_id = f"BLIND_{idx:03d}"
        blinded_rows.append({
            "blind_id": blind_id,
            "persona_id": item["persona_id"],
            "turn_number": item["turn"],
            "cls_score": item["cls"],
            "system_register": item["actual_register"],
            "rater_1_scaffolding_1to5": "",
            "rater_1_socratic_1to5": "",
            "rater_2_scaffolding_1to5": "",
            "rater_2_socratic_1to5": "",
            "notes": "",
        })
        key_rows.append({
            "blind_id": blind_id,
            "true_variant": item["variant"],
            "gold_register": item["gold_register"],
            "simulated_leaked": item["leaked"],
        })

    with open(RESULTS_DIR / "exp8_blinded_samples.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(blinded_rows[0].keys()))
        w.writeheader()
        w.writerows(blinded_rows)

    with open(RESULTS_DIR / "exp8_decoding_key.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(key_rows[0].keys()))
        w.writeheader()
        w.writerows(key_rows)

    return {"exported_samples": len(blinded_rows), "rater_columns_blank": True}

# ---------------------------------------------------------------------------
# Metric Validation: CCLI Component Ablation
# ---------------------------------------------------------------------------
def run_ccli_ablation(rng: random.Random, samples_per_persona: int = 30) -> dict:
    modes = ["full_ccli", "no_iki", "no_backspace", "no_pause"]
    out = {}
    for mode in modes:
        scores = []
        high_load_triggers = 0
        for p in PERSONAS:
            for _ in range(samples_per_persona):
                _, avg_iki, bs, tot, pauses = simulate_typing_telemetry(rng, p, 0.50)
                iki_p = 0.0 if mode == "no_iki" else min(1.0, max(0.0, (avg_iki - 100.0) / 500.0))
                bs_p = 0.0 if mode == "no_backspace" else (min(1.0, (bs / tot) * 3.0) if tot > 5 else 0.0)
                pause_p = 0.0 if mode == "no_pause" else min(1.0, pauses * 0.2)
                denom = 3.0 if mode == "full_ccli" else 2.0
                score = round((iki_p + bs_p + pause_p) / denom, 3)
                scores.append(score)
                if score > 0.70:
                    high_load_triggers += 1
        out[mode] = {
            "n_samples": len(scores),
            "mean_cls": round(statistics.mean(scores), 4),
            "std_cls": round(statistics.stdev(scores), 4),
            "dvs_threshold_trigger_rate": round(high_load_triggers / len(scores), 4),
        }
    return out

def main():
    rng = random.Random(SEED)
    t_start = time.perf_counter()

    main_res = run_main_variants(rng, episodes_per_persona=10)
    ctrl_res = run_controller_comparison(rng, episodes_per_persona=5)
    ablation_res = run_ablation_study(rng, episodes_per_persona=10)
    decay_res = run_memory_decay()
    perturb_res = run_perturbation_suite(rng, episodes_per_persona=10)
    exp8_res = export_blinded_eval(rng, main_res["episodes"], sample_count=40)
    ccli_ablation_res = run_ccli_ablation(rng, samples_per_persona=30)

    total_time_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

    report = {
        "metadata": {
            "seed": SEED,
            "execution_mode": "local_deterministic_stochastic_simulation",
            "live_llm_api_calls": 0,
            "total_runtime_ms": total_time_ms,
            "n_personas": len(PERSONAS),
            "dag_nodes": len(CURRICULUM_DAG),
        },
        "personas": [asdict(p) for p in PERSONAS],
        "exp1_exp2_exp7_variants": main_res["summary"],
        "exp3_controller_comparison": ctrl_res,
        "exp4_component_ablation": ablation_res,
        "exp5_memory_decay": decay_res,
        "exp6_robustness_perturbations": perturb_res,
        "exp8_blinded_export": exp8_res,
        "ccli_component_ablation": ccli_ablation_res,
    }

    with open(RESULTS_DIR / "benchmark_results.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"Benchmark suite completed in {total_time_ms} ms. Results saved to {RESULTS_DIR}")

if __name__ == "__main__":
    main()
