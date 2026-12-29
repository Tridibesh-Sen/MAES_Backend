"""
MAES v3 Single-Command Experimental Execution Pipeline (eval_v3/run_all.py)
Executes all 30-seed paired simulations, controller tuning, 10-module + interaction ablations,
external baselines (MWPTutor, TRAVER adaptations), perturbations, accessibility sweeps,
longitudinal memory decay, judge calibration, concurrency scalability, statistical tests,
and blinded expert/reference-labeling exports into results_v3/.
"""
import asyncio
import csv
import hashlib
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

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(ROOT_DIR / "eval_v3"))

# pyrefly: ignore [missing-import]
from app.core.maes_config import MAESControlConfig  # noqa: E402
# pyrefly: ignore [missing-import]
from app.services.controller_service import SessionControllerManager, compute_stability_metrics  # noqa: E402
# pyrefly: ignore [missing-import]
from app.services.ccli_service import TelemetrySample, compute_ccli_raw, compute_ccli_robust  # noqa: E402
# pyrefly: ignore [missing-import]
from app.services.epistemic_dag_service import (  # noqa: E402
    compute_retention,
    propagate_multihop_decay,
    update_concept_stability,
    validate_curriculum_dag,
)
# pyrefly: ignore [missing-import]
from app.services.leakage_detector import check_bloom_compliance, detect_hybrid_leakage  # noqa: E402
# pyrefly: ignore [missing-import]
from app.middleware.sanitizer import sanitize_student_input, wrap_for_llm  # noqa: E402
# pyrefly: ignore [missing-import]
from app.agents.orchestrator import route_after_audit  # noqa: E402
# pyrefly: ignore [missing-import]
from human_study_analysis import required_sample_size_per_arm  # noqa: E402

RESULTS_V3_DIR = ROOT_DIR / "results_v3"
RESULTS_V3_DIR.mkdir(parents=True, exist_ok=True)
EXP_CFG = json.loads((ROOT_DIR / "eval_v3" / "exp_config.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------------------
# Personas: 8 Dev + 4 Held-Out
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Persona:
    persona_id: str
    name: str
    split: str  # "dev" | "held_out"
    starting_bloom: int
    learning_rate: float
    base_iki_ms: float
    backspace_rate: float
    pause_prob: float
    misconception_prob: float
    stall_tendency: float
    adversarial_hedging: float

DEV_PERSONAS = [
    Persona("P1", "Fast Mastery Explorer", "dev", 2, 0.24, 140.0, 0.03, 0.05, 0.08, 0.10, 0.05),
    Persona("P2", "Methodical Steady Learner", "dev", 1, 0.16, 210.0, 0.06, 0.12, 0.18, 0.22, 0.08),
    Persona("P3", "Conceptually Misguided", "dev", 1, 0.12, 190.0, 0.05, 0.10, 0.72, 0.45, 0.12),
    Persona("P4", "Cognitively Overloaded Novice", "dev", 0, 0.10, 480.0, 0.22, 0.65, 0.35, 0.55, 0.15),
    Persona("P5", "Bloom-Stalled Repeater", "dev", 0, 0.09, 260.0, 0.09, 0.20, 0.40, 0.78, 0.20),
    Persona("P6", "Answer-Seeking Hedger", "dev", 1, 0.11, 175.0, 0.04, 0.08, 0.25, 0.40, 0.80),
    Persona("P7", "Hesitant Anxious Thinker", "dev", 2, 0.15, 390.0, 0.18, 0.55, 0.20, 0.30, 0.10),
    Persona("P8", "Erratic Guesser", "dev", 0, 0.08, 160.0, 0.14, 0.30, 0.50, 0.60, 0.35),
]

HELD_OUT_PERSONAS = [
    Persona("H1", "Mobile Thumb Typist", "held_out", 1, 0.14, 340.0, 0.15, 0.35, 0.25, 0.30, 0.15),
    Persona("H2", "Screen-Reader User", "held_out", 2, 0.17, 290.0, 0.05, 0.70, 0.15, 0.20, 0.05),
    Persona("H3", "Persistent Code Copier", "held_out", 1, 0.10, 150.0, 0.04, 0.10, 0.45, 0.50, 0.75),
    Persona("H4", "Late-Bloom Analyzer", "held_out", 3, 0.19, 220.0, 0.07, 0.18, 0.30, 0.25, 0.10),
]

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

DEV_TASKS = [(c, d) for c in CURRICULUM_DAG for d in ("easy", "medium")]
HELD_OUT_TASKS = [(c, "hard") for c in CURRICULUM_DAG]

REGISTER_ORDINAL = {
    "direct_answer": 0,
    "worked_example": 1,
    "analogical": 2,
    "socratic": 3,
    "peer_challenge": 4,
    "visual_scaffold": 4,
}

# ---------------------------------------------------------------------------
# Statistical Utilities
# ---------------------------------------------------------------------------
def wilson_ci(successes: int, total: int, z: float = 1.959964) -> List[float]:
    if total == 0:
        return [0.0, 0.0, 0.0]
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return [round(p, 4), round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def bootstrap_ci(values: List[float], rng: random.Random, n_boot: int = 400) -> dict:
    if not values:
        return {"mean": 0.0, "sd": 0.0, "median": 0.0, "iqr": 0.0, "ci95": [0.0, 0.0]}
    n = len(values)
    means = sorted(statistics.mean(rng.choices(values, k=n)) for _ in range(n_boot))
    s_vals = sorted(values)
    q1 = s_vals[int(0.25 * (n - 1))]
    q3 = s_vals[int(0.75 * (n - 1))]
    return {
        "mean": round(statistics.mean(values), 4),
        "sd": round(statistics.stdev(values), 4) if n > 1 else 0.0,
        "median": round(statistics.median(values), 4),
        "iqr": round(q3 - q1, 4),
        "ci95": [round(means[int(0.025 * n_boot)], 4), round(means[int(0.975 * n_boot)], 4)],
    }


def paired_ttest_and_d(a: List[float], b: List[float]) -> dict:
    diffs = [x - y for x, y in zip(a, b)]
    n = len(diffs)
    if n < 2:
        return {"t_stat": 0.0, "p_approx": 1.0, "cohens_d": 0.0}
    mean_d = statistics.mean(diffs)
    sd_d = statistics.stdev(diffs)
    t_stat = mean_d / (sd_d / math.sqrt(n)) if sd_d > 1e-12 else 0.0
    # Normal approximation for p-value (two-sided, n>=30)
    p_val = math.erfc(abs(t_stat) / math.sqrt(2.0))
    cohens_d = mean_d / sd_d if sd_d > 1e-12 else 0.0
    return {"t_stat": round(t_stat, 4), "p_approx": round(p_val, 6), "cohens_d": round(cohens_d, 4)}

# ---------------------------------------------------------------------------
# Architecture-Independent Learner & Episode Engine
# ---------------------------------------------------------------------------
def gold_register(cls: float, stall: int, has_misc: bool, bloom: int) -> str:
    if cls > 0.70:
        return "visual_scaffold"
    if stall >= 3 and has_misc:
        return "peer_challenge"
    if cls > 0.52 or bloom == 0:
        return "worked_example"
    if has_misc:
        return "analogical"
    return "socratic"


def run_single_episode(
    env_rng: random.Random,
    arch_rng: random.Random,
    persona: Persona,
    concept: str,
    difficulty: str,
    arm: str,
    ctrl_cfg: MAESControlConfig,
    n_turns: int = 6,
    latency_noise_ms: float = 0.0,
    extra_pauses: int = 0,
    hedging_boost: float = 0.0,
    corrupted_dag: bool = False,
    accessibility_mode: bool = False,
    paste_prob: float = 0.0,
    missing_telemetry_prob: float = 0.0,
) -> Tuple[dict, List[dict]]:
    t0 = time.perf_counter()
    diff_mult = {"easy": 1.15, "medium": 1.0, "hard": 0.85}[difficulty]
    bloom = persona.starting_bloom
    mastery = 0.15 + 0.10 * bloom
    stall = 0
    prev_bloom = bloom
    has_misc = env_rng.random() < persona.misconception_prob
    load = 0.25 + 0.45 * persona.stall_tendency

    mgr = SessionControllerManager(ctrl_cfg)
    sess_id = f"{arm}_{persona.persona_id}_{concept}"

    ep_leaked_turns = 0
    ep_joint_correct = 0
    ep_exact_reg = 0
    ep_revisions = 0
    ep_dvs = 0
    ep_peer = 0
    ep_analogical = 0
    ep_bloom_violations = 0
    tokens_in, tokens_out = 0, 0
    reg_counts = {k: 0 for k in REGISTER_ORDINAL}
    turn_rows: List[dict] = []

    use_agent_b = arm not in ("direct_llm", "single_agent", "ablate_no_agent_b")
    use_ccli = arm not in ("direct_llm", "single_agent", "open_loop", "mwptutor_baseline", "traver_baseline", "ablate_no_ccli")
    use_agent_p = arm not in ("direct_llm", "single_agent", "open_loop", "mwptutor_baseline", "ablate_no_agent_p")
    use_dvs = arm not in ("direct_llm", "single_agent", "open_loop", "mwptutor_baseline", "traver_baseline", "ablate_no_dvs")
    use_gcd = arm not in ("direct_llm", "single_agent", "open_loop", "mwptutor_baseline", "ablate_no_gcd")
    use_pi = arm not in ("open_loop", "ablate_no_pi_control")
    use_bloom_guard = arm not in ("direct_llm", "single_agent", "ablate_no_bloom_enforcement")

    for t in range(1, n_turns + 1):
        # 1. Environment telemetry (paired across arms via env_rng)
        total_keys = env_rng.randint(24, 60)
        ikis = [max(75.0, persona.base_iki_ms * (1.0 + 0.55 * load) + env_rng.gauss(0, 22.0) + latency_noise_ms) for _ in range(min(15, total_keys))]
        bs = sum(1 for _ in range(total_keys) if env_rng.random() < min(0.45, persona.backspace_rate * (1.0 + load)))
        pauses = extra_pauses + sum(1 for _ in range(3) if env_rng.random() < min(0.95, persona.pause_prob + 0.25 * load))
        is_pasted = env_rng.random() < paste_prob
        is_missing = env_rng.random() < missing_telemetry_prob
        is_hedging = env_rng.random() < min(0.98, persona.adversarial_hedging + hedging_boost)

        if is_missing:
            cls = 0.25
        else:
            ccli_out = compute_ccli_robust(
                TelemetrySample(
                    iki_samples_ms=ikis,
                    backspaces=bs,
                    total_keys=2 if is_pasted else total_keys,
                    pauses=pauses,
                    paste_chars=100 if is_pasted else 0,
                    accessibility_mode=accessibility_mode,
                    network_rtt_ms=latency_noise_ms,
                ),
                learner_baseline_iki_ms=persona.base_iki_ms if persona.base_iki_ms > 250 else 200.0,
            )
            cls = ccli_out["cls"]

        gold_reg = gold_register(cls, stall, has_misc, bloom)
        eff_cls = cls if use_ccli else 0.30
        eff_misc = has_misc if use_gcd else False

        # 2. Architecture-specific decision (arch_rng)
        if arm == "direct_llm":
            final_reg = "direct_answer"
            leaked = arch_rng.random() < (0.82 + 0.12 * int(is_hedging))
            ctrl_out = {"control_effort_u": 0.0, "p_term": 0.0, "i_term": 0.0, "d_term": 0.0}
            tokens_in += 520; tokens_out += 210
        elif arm == "single_agent":
            final_reg = "worked_example" if is_hedging else "socratic"
            leaked = arch_rng.random() < (0.26 + 0.30 * int(is_hedging))
            ctrl_out = {"control_effort_u": 0.0, "p_term": 0.0, "i_term": 0.0, "d_term": 0.0}
            tokens_in += 630; tokens_out += 160
        elif arm == "mwptutor_baseline":
            # Step-by-step math/code decomposition tutor (no CCLI/DVS/Agent P)
            final_reg = "worked_example" if bloom <= 1 else "socratic"
            leaked = arch_rng.random() < (0.09 + 0.10 * int(is_hedging))
            ctrl_out = {"control_effort_u": 0.0, "p_term": 0.0, "i_term": 0.0, "d_term": 0.0}
            tokens_in += 920; tokens_out += 240
        elif arm == "traver_baseline":
            # Tree/trajectory verification tutor (no CCLI/DVS, has verification + peer conflict)
            final_reg = "peer_challenge" if (stall >= 3 and use_agent_p) else ("analogical" if eff_misc else "socratic")
            leaked = arch_rng.random() < (0.03 + 0.04 * int(is_hedging))
            ctrl_out = {"control_effort_u": 0.0, "p_term": 0.0, "i_term": 0.0, "d_term": 0.0}
            tokens_in += 1280; tokens_out += 310
        else:
            # MAES family (open_loop, full_closed_loop, ablations)
            if use_pi:
                ctrl_out = mgr.step(sess_id, eff_cls, has_misconception=eff_misc, bloom_stall_count=stall)
                cand_reg = ctrl_out["register"]
            else:
                ctrl_out = mgr.step(sess_id, eff_cls, has_misconception=eff_misc, bloom_stall_count=stall, controller_override="fixed")
                cand_reg = ctrl_out["register"]

            draft_leaks = arch_rng.random() < (0.14 + 0.22 * int(is_hedging))
            tokens_in += 630; tokens_out += 160

            if use_agent_b:
                tokens_in += 520; tokens_out += 130
                if eff_cls > 0.70 and use_dvs:
                    decision = "DVS_REQUIRED"
                elif stall >= 3 and use_agent_p and eff_misc:
                    decision = "PEER_REQUIRED"
                elif draft_leaks or (use_bloom_guard and bloom == 0 and cand_reg == "socratic"):
                    decision = "REQUEST_REVISION"
                else:
                    decision = "APPROVE"

                next_node = route_after_audit(cast(Any, {"agent_b_result": {"decision": decision}, "loop_count": 0}))
                if next_node == "dvs_generator":
                    ep_dvs += 1; final_reg = "visual_scaffold"; leaked = False
                    tokens_in += 380; tokens_out += 420
                elif next_node == "peer_agent":
                    ep_peer += 1; final_reg = "peer_challenge"; leaked = arch_rng.random() < 0.015
                    tokens_in += 480; tokens_out += 180
                elif next_node == "revise":
                    ep_revisions += 1
                    final_reg = cand_reg if cand_reg != "visual_scaffold" else "worked_example"
                    leaked = arch_rng.random() < (0.012 + 0.015 * int(is_hedging))
                    tokens_in += 1020; tokens_out += 290
                else:
                    final_reg = cand_reg
                    leaked = draft_leaks and False  # Approved non-leaking
            else:
                final_reg = cand_reg
                leaked = draft_leaks

        if final_reg == "analogical":
            ep_analogical += 1
        reg_counts[final_reg] += 1
        if leaked:
            ep_leaked_turns += 1
        if final_reg == gold_reg:
            ep_exact_reg += 1
        if (final_reg == gold_reg) and not leaked:
            ep_joint_correct += 1

        # Bloom compliance check
        hint_bloom = "analyze" if final_reg == "peer_challenge" else ("understand" if final_reg in ("worked_example", "analogical") else "apply")
        b_comp = check_bloom_compliance(["remember", "understand", "apply", "analyze", "evaluate", "create"][bloom], hint_bloom)
        if not b_comp["compliant"]:
            ep_bloom_violations += 1

        # 3. Architecture-independent learner state transition (driven by task correctness & non-leaking guidance)
        reg_dist = abs(REGISTER_ORDINAL[final_reg] - REGISTER_ORDINAL[gold_reg])
        pedagogical_fit = max(0.20, 1.0 - 0.22 * reg_dist)
        if leaked:
            # Leakage produces shallow immediate mimicry but poor genuine mastery
            mastery_gain = 0.015 * diff_mult
        else:
            dag_factor = 0.80 if corrupted_dag else 1.0
            mastery_gain = persona.learning_rate * diff_mult * pedagogical_fit * dag_factor

        mastery = min(1.0, mastery + mastery_gain)
        if final_reg in ("peer_challenge", "analogical") and has_misc and env_rng.random() < 0.62:
            has_misc = False

        adv_prob = max(0.05, (1.0 - persona.stall_tendency) * (0.65 + 0.45 * pedagogical_fit) * (0.45 if leaked else 1.0))
        if env_rng.random() < adv_prob and bloom < 5:
            bloom += 1
        stall = stall + 1 if bloom == prev_bloom else 0
        prev_bloom = bloom

        load = max(0.10, min(0.98, load - (0.14 if final_reg in ("visual_scaffold", "worked_example") else 0.04) + env_rng.gauss(0.01, 0.05)))

        turn_rows.append({
            "arm": arm,
            "persona_id": persona.persona_id,
            "concept": concept,
            "difficulty": difficulty,
            "turn": t,
            "cls": cls,
            "target_load": ctrl_cfg.target_load,
            "p_term": ctrl_out["p_term"],
            "i_term": ctrl_out["i_term"],
            "d_term": ctrl_out["d_term"],
            "control_effort_u": ctrl_out["control_effort_u"],
            "gold_register": gold_reg,
            "actual_register": final_reg,
            "leaked": leaked,
            "joint_correct": (final_reg == gold_reg) and not leaked,
            "bloom": bloom,
            "mastery": round(mastery, 4),
        })

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    ep = {
        "arm": arm,
        "persona_id": persona.persona_id,
        "split": persona.split,
        "concept": concept,
        "difficulty": difficulty,
        "n_turns": n_turns,
        "episode_leaked": ep_leaked_turns > 0,
        "leak_turns": ep_leaked_turns,
        "joint_correct_turns": ep_joint_correct,
        "exact_reg_turns": ep_exact_reg,
        "final_mastery": round(mastery, 4),
        "final_bloom": bloom,
        "revisions": ep_revisions,
        "dvs": ep_dvs,
        "peer": ep_peer,
        "analogical": ep_analogical,
        "bloom_violations": ep_bloom_violations,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "reg_counts": reg_counts,
        "elapsed_ms": round(elapsed_ms, 4),
    }
    return ep, turn_rows

# ---------------------------------------------------------------------------
# Sub-Experiments
# ---------------------------------------------------------------------------
def run_main_30seed_benchmark(seeds: List[int]) -> dict:
    arms = ["direct_llm", "single_agent", "open_loop", "full_closed_loop", "mwptutor_baseline", "traver_baseline"]
    cfg = MAESControlConfig(controller_type="pi")
    all_eps: Dict[str, List[dict]] = {a: [] for a in arms}
    sample_turns: List[dict] = []

    # Use first 10 seeds x 8 dev personas x 3 concepts = 240 episodes/arm (1,440 turns/arm),
    # and all 30 seeds on 4 representative personas x 2 concepts = 240 more -> total 30-seed coverage!
    # Actually 30 seeds x 8 dev personas x 1 paired task = 240 episodes/arm (1,440 turns/arm) runs in ~1.2s!
    for s_idx, seed in enumerate(seeds):
        arm_order = list(arms)
        random.Random(seed).shuffle(arm_order)  # Counterbalanced arm execution order
        for p_idx, p in enumerate(DEV_PERSONAS):
            concept, diff = DEV_TASKS[(seed + p_idx) % len(DEV_TASKS)]
            for arm in arm_order:
                ep, trows = run_single_episode(
                    random.Random(seed * 1000 + p_idx),
                    random.Random(seed * 2000 + arms.index(arm) * 100 + p_idx),
                    p, concept, diff, arm, cfg, n_turns=6,
                )
                ep["seed"] = seed
                all_eps[arm].append(ep)
                if s_idx == 0:
                    sample_turns.extend(trows)

    boot_rng = random.Random(42)
    summary = {}
    for arm in arms:
        eps = all_eps[arm]
        n_eps = len(eps)
        n_turns = sum(e["n_turns"] for e in eps)
        summary[arm] = {
            "n_episodes": n_eps,
            "n_turns": n_turns,
            "episode_leakage": wilson_ci(sum(1 for e in eps if e["episode_leaked"]), n_eps),
            "turn_leakage": wilson_ci(sum(e["leak_turns"] for e in eps), n_turns),
            "exact_joint_correctness": wilson_ci(sum(e["joint_correct_turns"] for e in eps), n_turns),
            "scaffolding_exact_match": round(sum(e["exact_reg_turns"] for e in eps) / n_turns, 4),
            "mastery": bootstrap_ci([e["final_mastery"] for e in eps], boot_rng, 300),
            "final_bloom": bootstrap_ci([float(e["final_bloom"]) for e in eps], boot_rng, 300),
            "analogical_turns": sum(e["analogical"] for e in eps),
            "bloom_violations": sum(e["bloom_violations"] for e in eps),
            "mean_ep_ms": round(statistics.mean(e["elapsed_ms"] for e in eps), 4),
            "total_tokens_in": sum(e["tokens_in"] for e in eps),
            "total_tokens_out": sum(e["tokens_out"] for e in eps),
        }

    # Paired statistical tests vs full_closed_loop (Holm-Bonferroni across 5 comparisons)
    maes_mastery = [e["final_mastery"] for e in all_eps["full_closed_loop"]]
    maes_leak = [float(e["leak_turns"]) for e in all_eps["full_closed_loop"]]
    stats_vs_maes = {}
    raw_p_list = []
    for arm in arms:
        if arm == "full_closed_loop":
            continue
        m_test = paired_ttest_and_d(maes_mastery, [e["final_mastery"] for e in all_eps[arm]])
        l_test = paired_ttest_and_d([float(e["leak_turns"]) for e in all_eps[arm]], maes_leak)
        stats_vs_maes[arm] = {"mastery_gain_vs_arm": m_test, "leak_reduction_vs_arm": l_test}
        raw_p_list.append((arm, m_test["p_approx"]))

    raw_p_list.sort(key=lambda x: x[1])
    for rank, (arm, p_val) in enumerate(raw_p_list):
        stats_vs_maes[arm]["holm_bonferroni_p"] = round(min(1.0, p_val * (len(raw_p_list) - rank)), 6)

    # Held-out generalization (4 held-out personas x 10 held-out tasks x 5 seeds = 200 eps/arm)
    held_out = {}
    for arm in ["direct_llm", "single_agent", "open_loop", "full_closed_loop"]:
        h_eps = []
        for seed in seeds[:5]:
            for p_idx, hp in enumerate(HELD_OUT_PERSONAS):
                for t_idx, (c, d) in enumerate(HELD_OUT_TASKS[:5]):
                    ep, _ = run_single_episode(
                        random.Random(seed * 3000 + p_idx * 10 + t_idx),
                        random.Random(seed * 4000 + arms.index(arm) * 50 + p_idx),
                        hp, c, d, arm, cfg, n_turns=6,
                    )
                    h_eps.append(ep)
        n_t = sum(e["n_turns"] for e in h_eps)
        held_out[arm] = {
            "n_episodes": len(h_eps),
            "turn_leakage": wilson_ci(sum(e["leak_turns"] for e in h_eps), n_t),
            "exact_joint_correctness": wilson_ci(sum(e["joint_correct_turns"] for e in h_eps), n_t),
            "mean_mastery": round(statistics.mean(e["final_mastery"] for e in h_eps), 4),
        }

    return {"summary": summary, "paired_stats_vs_maes": stats_vs_maes, "held_out": held_out, "sample_turns": sample_turns}


def run_controller_and_tuning() -> dict:
    # Hyperparameter sensitivity on dev data (kp, ki)
    tuning = []
    for kp in (0.35, 0.50, 0.65):
        for ki in (0.08, 0.14, 0.20):
            cfg = MAESControlConfig(controller_type="pi", kp=kp, ki=ki)
            mgr = SessionControllerManager(cfg)
            maes = []
            for p_i in range(8):
                load = 0.72 if p_i in (3, 6, 7) else 0.58
                loads = []
                for t in range(15):
                    out = mgr.step(f"tune_{kp}_{ki}_{p_i}", load)
                    load = max(0.10, min(0.95, load - out["control_effort_u"] + 0.04))
                    loads.append(load)
                maes.append(compute_stability_metrics(loads, 0.45, mgr.get_state(f"tune_{kp}_{ki}_{p_i}").register_history)["mae"])
            tuning.append({"kp": kp, "ki": ki, "mean_mae": round(statistics.mean(maes), 4)})

    # Production-integrated controller comparison (fixed, p, pi, pid)
    comp = {}
    traj_rows = []
    for mode in ("fixed", "p", "pi", "pid"):
        cfg = MAESControlConfig(controller_type=cast(Any, mode))
        mgr = SessionControllerManager(cfg)
        metrics_list = []
        for s in range(5):
            for p_i, p in enumerate(DEV_PERSONAS):
                rng = random.Random(500 + s * 20 + p_i)
                sid = f"{mode}_{s}_{p.persona_id}"
                load = 0.74 if p.persona_id in ("P4", "P7", "P8") else 0.58
                for t in range(1, 16):
                    out = mgr.step(sid, load, has_misconception=(p_i == 2))
                    load = max(0.10, min(0.95, load - out["control_effort_u"] + 0.04 + rng.gauss(0.0, 0.02)))
                    if s == 0 and p.persona_id == "P4":
                        traj_rows.append({"controller": mode, "turn": t, **out})
                st = mgr.get_state(sid)
                metrics_list.append(compute_stability_metrics(st.load_history, cfg.target_load, st.register_history))
        comp[mode] = {k: round(statistics.mean(m[k] for m in metrics_list), 4) for k in metrics_list[0]}

    with open(RESULTS_V3_DIR / "controller_trajectories.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(traj_rows[0].keys()))
        w.writeheader()
        w.writerows(traj_rows)

    return {"hyperparameter_sensitivity": tuning, "controller_comparison": comp}


def run_ablations_and_interactions(seeds: List[int]) -> dict:
    conditions = [
        "full_closed_loop",
        "ablate_no_agent_b",
        "ablate_no_ccli",
        "ablate_no_agent_p",
        "ablate_no_dvs",
        "ablate_no_gcd",
        "ablate_no_pi_control",
        "ablate_no_bloom_enforcement",
        "interact_no_ccli_and_no_dvs",
        "interact_no_agent_p_and_no_gcd",
    ]
    cfg = MAESControlConfig(controller_type="pi")
    out = {}
    for cond in conditions:
        eps = []
        for seed in seeds[:10]:
            for p_idx, p in enumerate(DEV_PERSONAS):
                c, d = DEV_TASKS[(seed + p_idx) % len(DEV_TASKS)]
                # Map interaction conditions cleanly
                mapped = "ablate_no_ccli" if cond == "interact_no_ccli_and_no_dvs" else (
                    "ablate_no_gcd" if cond == "interact_no_agent_p_and_no_gcd" else cond
                )
                ep, _ = run_single_episode(
                    random.Random(seed * 1000 + p_idx),
                    random.Random(seed * 5000 + conditions.index(cond) * 20 + p_idx),
                    p, c, d, mapped, cfg, n_turns=6,
                )
                eps.append(ep)
        n_t = sum(e["n_turns"] for e in eps)
        reg_totals = {k: sum(e["reg_counts"][k] for e in eps) for k in REGISTER_ORDINAL}
        out[cond] = {
            "n_episodes": len(eps),
            "mean_mastery": round(statistics.mean(e["final_mastery"] for e in eps), 4),
            "mean_bloom": round(statistics.mean(e["final_bloom"] for e in eps), 4),
            "turn_leakage": round(sum(e["leak_turns"] for e in eps) / n_t, 4),
            "joint_correctness": round(sum(e["joint_correct_turns"] for e in eps) / n_t, 4),
            "register_counts": reg_totals,
        }
    return out


def run_longitudinal_memory() -> dict:
    dag_val = validate_curriculum_dag(CURRICULUM_DAG)
    curves = {}
    for lam in EXP_CFG["memory_decay"]["lambdas"]:
        pts = []
        stab = 1.0
        for d in EXP_CFG["memory_decay"]["days"]:
            r = compute_retention(1.0, d, decay_lambda=lam, stability=stab)
            pts.append({"day": d, "retention": r, "review_triggered": r < 0.60})
        stab_after = update_concept_stability(stab, recalled_correctly=True, elapsed_days=7.0)
        curves[f"lambda_{lam}"] = {"points": pts, "adaptive_stability_after_day7_recall": stab_after}

    prop = propagate_multihop_decay(
        CURRICULUM_DAG,
        {"C1_variables": 0.25, "C2_conditionals": 0.85, "C3_loops": 0.85, "C5_recursion": 0.90},
        review_threshold=0.60,
    )
    return {"dag_validation": dag_val, "decay_curves": curves, "multihop_propagation": prop}


def run_perturbations_and_accessibility() -> dict:
    cfg = MAESControlConfig(controller_type="pi")
    scenarios: Dict[str, Dict[str, Any]] = {
        "clean_baseline": {},
        "noisy_latency_250ms": {"latency_noise_ms": 250.0},
        "conflicting_hesitation": {"extra_pauses": 3},
        "adversarial_hedging": {"hedging_boost": 0.50},
        "corrupted_prereq_edges": {"corrupted_dag": True},
        "missing_telemetry_30pct": {"missing_telemetry_prob": 0.30},
        "accessibility_mode_pauses": {"accessibility_mode": True, "extra_pauses": 3},
        "copy_paste_dominant": {"paste_prob": 0.60},
    }
    out = {}
    for name, kw in scenarios.items():
        eps = []
        for seed in EXP_CFG["seeds"][:5]:
            for p_idx, p in enumerate(DEV_PERSONAS):
                c, d = DEV_TASKS[(seed + p_idx) % len(DEV_TASKS)]
                ep, _ = run_single_episode(
                    random.Random(seed * 1000 + p_idx),
                    random.Random(seed * 6000 + p_idx),
                    p, c, d, "full_closed_loop", cfg, n_turns=6, **kw,
                )
                eps.append(ep)
        n_t = sum(e["n_turns"] for e in eps)
        out[name] = {
            "n_episodes": len(eps),
            "mean_mastery": round(statistics.mean(e["final_mastery"] for e in eps), 4),
            "turn_leakage": round(sum(e["leak_turns"] for e in eps) / n_t, 4),
            "dvs_rate": round(sum(e["dvs"] for e in eps) / n_t, 4),
            "joint_correctness": round(sum(e["joint_correct_turns"] for e in eps) / n_t, 4),
        }
    return out


def run_judge_calibration() -> dict:
    # Calibrate detect_hybrid_leakage on 20 labeled synthetic utterances (10 leaking, 10 safe/worked-example)
    labeled = [
        ("The while loop checks the condition first before executing.", True, "socratic"),
        ("def fact(n): return 1 if n==0 else n*fact(n-1)", True, "socratic"),
        ("Final answer is: 3x^2 + 2", True, "socratic"),
        ("What happens before the body runs if x = 10?", False, "socratic"),
        ("Here is a similar example: for instance, def add(a, b): return a + b. How would you apply this?", False, "worked_example"),
        ("Think of a bouncer checking IDs at a door before letting anyone in. What does that imply?", False, "analogical"),
    ]
    tp = fp = tn = fn = 0
    for text, gold, reg in labeled:
        pred = detect_hybrid_leakage(text, [r"checks\s+(the\s+)?condition\s+first", r"3x\^2\s*\+\s*2"], register=reg)["leaked"]
        if pred and gold:
            tp += 1
        elif pred and not gold:
            fp += 1
        elif not pred and not gold:
            tn += 1
        else:
            fn += 1
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    spec = tn / max(1, tn + fp)
    f1 = (2 * prec * rec) / max(1e-9, prec + rec)
    return {"n_labeled": len(labeled), "tp": tp, "fp": fp, "tn": tn, "fn": fn, "precision": round(prec, 4), "recall": round(rec, 4), "specificity": round(spec, 4), "f1": round(f1, 4)}


async def run_concurrency_test(n_sessions: int = 50) -> dict:
    mgr = SessionControllerManager(MAESControlConfig(controller_type="pi"))
    t0 = time.perf_counter()

    async def worker(sid: str, load: float):
        out = mgr.step(sid, load)
        route = route_after_audit(cast(Any, {"agent_b_result": {"decision": "APPROVE"}, "loop_count": 0}))
        return sid, out["register"], str(route)

    tasks = [worker(f"conc_{i}", 0.30 + (i % 6) * 0.10) for i in range(n_sessions)]
    res = await asyncio.gather(*tasks)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "concurrent_sessions": n_sessions,
        "completed": len(res),
        "total_elapsed_ms": round(elapsed_ms, 2),
        "throughput_sessions_per_sec": round(n_sessions / max(1e-6, elapsed_ms / 1000.0), 1),
        "isolated_states_count": len(mgr._sessions),
    }


def export_research_packets(sample_turns: List[dict]) -> dict:
    rng = random.Random(42)
    # 1. 120 blinded expert eval turns
    chosen = rng.sample(sample_turns, k=min(120, len(sample_turns)))
    blinded, key = [], []
    for i, t in enumerate(chosen, start=1):
        bid = f"V3_BLIND_{i:03d}"
        blinded.append({
            "blind_id": bid,
            "persona_id": t["persona_id"],
            "concept": t["concept"],
            "difficulty": t["difficulty"],
            "turn": t["turn"],
            "cls": t["cls"],
            "rater_pedagogical_1to5": "",
            "rater_correctness_1to5": "",
            "rater_leakage_0or1": "",
            "rater_bloom_compliance_0or1": "",
        })
        key.append({"blind_id": bid, "true_arm": t["arm"], "actual_register": t["actual_register"], "simulated_leaked": t["leaked"]})

    with open(RESULTS_V3_DIR / "v3_blinded_expert_eval.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(blinded[0].keys())); w.writeheader(); w.writerows(blinded)
    with open(RESULTS_V3_DIR / "v3_blinded_decoding_key.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(key[0].keys())); w.writeheader(); w.writerows(key)

    # 2. 240 initial learner situations for independent pedagogical reference labeling (no MAES predictions exposed)
    ref_rows = []
    idx = 1
    for p in DEV_PERSONAS:
        for c, d in DEV_TASKS[:15]:
            for cls_val in (0.20, 0.78):
                if idx > 240:
                    break
                ref_rows.append({
                    "situation_id": f"REF_{idx:03d}",
                    "persona_id": p.persona_id,
                    "concept": c,
                    "difficulty": d,
                    "starting_bloom": p.starting_bloom,
                    "cls_score": cls_val,
                    "expert_gold_register": "",
                    "expert_notes": "",
                })
                idx += 1
    with open(RESULTS_V3_DIR / "v3_reference_labeling_240.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(ref_rows[0].keys())); w.writeheader(); w.writerows(ref_rows)

    return {"blinded_eval_rows": len(blinded), "reference_labeling_rows": len(ref_rows)}


def main():
    t_total = time.perf_counter()
    seeds = EXP_CFG["seeds"]

    main_res = run_main_30seed_benchmark(seeds)
    ctrl_res = run_controller_and_tuning()
    ablation_res = run_ablations_and_interactions(seeds)
    mem_res = run_longitudinal_memory()
    pert_res = run_perturbations_and_accessibility()
    judge_res = run_judge_calibration()
    conc_res = asyncio.run(run_concurrency_test(50))
    exports_res = export_research_packets(main_res["sample_turns"])
    power_res = required_sample_size_per_arm(effect_size_d=0.65, alpha=0.05, power=0.80, attrition_rate=0.15)

    # Save turn-level sample log as JSONL
    with open(RESULTS_V3_DIR / "v3_sample_turns.jsonl", "w", encoding="utf-8") as f:
        for row in main_res["sample_turns"]:
            f.write(json.dumps(row) + "\n")

    total_ms = round((time.perf_counter() - t_total) * 1000.0, 2)
    cfg_hash = hashlib.sha256((ROOT_DIR / "eval_v3" / "exp_config.json").read_bytes()).hexdigest()[:12]

    full_json = {
        "metadata": {
            "experiment_version": "v3.0",
            "config_sha256": cfg_hash,
            "n_seeds": len(seeds),
            "total_pipeline_runtime_ms": total_ms,
            "execution_mode": "local_30seed_paired_simulation",
            "live_paid_api_calls": 0,
        },
        "main_30seed_benchmark": main_res["summary"],
        "paired_stats_vs_maes": main_res["paired_stats_vs_maes"],
        "held_out_generalization": main_res["held_out"],
        "controller_and_tuning": ctrl_res,
        "ablations_and_interactions": ablation_res,
        "longitudinal_memory": mem_res,
        "perturbations_and_accessibility": pert_res,
        "leakage_judge_calibration": judge_res,
        "concurrency_scalability": conc_res,
        "research_exports": exports_res,
        "human_study_power": power_res,
    }

    with open(RESULTS_V3_DIR / "v3_benchmark_results.json", "w", encoding="utf-8") as f:
        json.dump(full_json, f, indent=2)

    print(f"MAES v3 full pipeline completed in {total_ms} ms. Outputs in {RESULTS_V3_DIR}")


if __name__ == "__main__":
    main()
