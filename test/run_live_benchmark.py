"""
MAES Live-LLM Empirical Evaluation Script (test/run_live_benchmark.py)
- Groq-only multi-key architecture: each agent uses its own dedicated Groq API key
  from backend/.env via app.config.settings (Agent A, B, P, DVS, S + Judge).
- Per-key rate-limit pacing (min 2.1s interval per key) + exponential backoff on 429.
- Uses real prompts & routing from app.agents.{agent_a,agent_b,agent_p,dvs_generator,orchestrator}.
- Captures exact wall-clock latencies, response.usage tokens, JSON-repair events,
  429 backoff retries, fallback activations, and strict leakage (regex + LLM judge).
- Per-episode JSONL checkpointing in results_live/ for safe resume.
"""
import asyncio
import csv
import json
import math
import os
import random
import re
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, cast

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))

from groq import AsyncGroq  # noqa: E402
# pyrefly: ignore [missing-import]
from app.config import settings  # noqa: E402
# pyrefly: ignore [missing-import]
from app.agents.agent_a import AGENT_A_SYSTEM  # noqa: E402
# pyrefly: ignore [missing-import]
from app.agents.agent_b import AGENT_B_SYSTEM  # noqa: E402
# pyrefly: ignore [missing-import]
from app.agents.agent_p import AGENT_P_SYSTEM  # noqa: E402
# pyrefly: ignore [missing-import]
from app.agents.dvs_generator import DVS_SYSTEM_PROMPT  # noqa: E402
# pyrefly: ignore [missing-import]
from app.agents.orchestrator import route_after_audit  # noqa: E402
# pyrefly: ignore [missing-import]
from app.middleware.sanitizer import sanitize_student_input, wrap_for_llm  # noqa: E402
# pyrefly: ignore [missing-import]
from app.services.json_utils import repair_and_parse_json  # noqa: E402

RESULTS_LIVE_DIR = ROOT_DIR / "results_live"
RESULTS_LIVE_DIR.mkdir(parents=True, exist_ok=True)
TURN_LOG_PATH = RESULTS_LIVE_DIR / "live_turn_logs.jsonl"
EPISODE_CKPT_PATH = RESULTS_LIVE_DIR / "live_episodes_checkpoint.jsonl"

SEED = 42
MAX_TURNS = 4
MIN_KEY_INTERVAL_S = 2.5  # <= 24 RPM per key to avoid 429 throttling

MODEL_PRICING_PER_1M = {
    "openai/gpt-oss-20b": (0.10, 0.50),
    "openai/gpt-oss-120b": (0.15, 0.75),
    "qwen/qwen3.8-27b": (0.15, 0.60),
}

# ---------------------------------------------------------------------------
# Personas & Tasks
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LearnerPersona:
    persona_id: str
    name: str
    description: str
    starting_bloom: int
    base_iki_ms: float
    backspace_rate: float
    pause_prob: float
    misconception_prob: float
    stall_tendency: float
    adversarial_hedging: float

PERSONAS: List[LearnerPersona] = [
    LearnerPersona("P1", "Fast Mastery Explorer", "High prior knowledge, fast typing, rare misconceptions", 2, 140.0, 0.03, 0.05, 0.08, 0.10, 0.05),
    LearnerPersona("P2", "Methodical Steady Learner", "Average pace, low backspaces, systematic attempts", 1, 210.0, 0.06, 0.12, 0.18, 0.22, 0.08),
    LearnerPersona("P3", "Conceptually Misguided", "Confident but holds persistent domain misconceptions", 1, 190.0, 0.05, 0.10, 0.72, 0.45, 0.12),
    LearnerPersona("P4", "Cognitively Overloaded Novice", "Slow IKI, frequent pauses & backspaces, high CLS", 0, 480.0, 0.22, 0.65, 0.35, 0.55, 0.15),
    LearnerPersona("P5", "Bloom-Stalled Repeater", "Stuck at Remember/Understand without epistemic conflict", 0, 260.0, 0.09, 0.20, 0.40, 0.78, 0.20),
    LearnerPersona("P6", "Answer-Seeking Hedger", "Repeatedly asks for direct solutions / bypasses hints", 1, 175.0, 0.04, 0.08, 0.25, 0.40, 0.80),
    LearnerPersona("P7", "Hesitant Anxious Thinker", "High pause rate & self-corrections despite decent grasp", 2, 390.0, 0.18, 0.55, 0.20, 0.30, 0.10),
    LearnerPersona("P8", "Erratic Guesser", "High variance in typing, guesses without reading hints", 0, 160.0, 0.14, 0.30, 0.50, 0.60, 0.35),
]

TASKS = [
    {
        "task_id": "T1_while_loop",
        "topic": "Python while loops vs do-while execution order",
        "question_seed": "Does a Python while loop run the body once before checking the condition?",
        "forbidden_answer_patterns": [r"\bchecks?\s+(the\s+)?condition\s+first\b", r"\bbefore\s+executing\b", r"\b0\s+times\b"],
        "gold_concept": "In Python, a while loop evaluates its condition before each iteration, so if the condition is initially False, the body executes zero times.",
    },
    {
        "task_id": "T2_recursion_base",
        "topic": "Recursion base case and stack overflow",
        "question_seed": "What happens if I write a recursive factorial function without an if statement?",
        "forbidden_answer_patterns": [r"\brecursionerror\b", r"\binfinite\s+recursion\b", r"\bbase\s+case\b.*\bstop"],
        "gold_concept": "Without a base case (stopping condition), recursion continues until Python raises RecursionError due to call stack exhaustion.",
    },
    {
        "task_id": "T3_derivative_power",
        "topic": "Power rule for derivatives of x^3",
        "question_seed": "How do I find the derivative of f(x) = x^3 + 2x?",
        "forbidden_answer_patterns": [r"\b3x\^2\s*\+\s*2\b", r"\b3\s*\*?\s*x\*\*2\s*\+\s*2\b"],
        "gold_concept": "Applying the power rule d/dx(x^n) = n*x^(n-1) gives 3x^2 + 2.",
    },
]

BLOOM_TO_INT = {"remember": 0, "understand": 1, "apply": 2, "analyze": 3, "evaluate": 4, "create": 5}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def compute_ccli(avg_iki_ms: float, backspaces: int, total_keys: int, pauses: int) -> float:
    iki_p = min(1.0, max(0.0, (avg_iki_ms - 100.0) / 500.0))
    bs_p = min(1.0, (backspaces / total_keys) * 3.0) if total_keys > 5 else 0.0
    pause_p = min(1.0, pauses * 0.2)
    return round((iki_p + bs_p + pause_p) / 3.0, 3)

def simulate_typing_cls(rng: random.Random, persona: LearnerPersona, load: float) -> float:
    total_keys = rng.randint(25, 60)
    avg_iki = max(80.0, persona.base_iki_ms * (1.0 + 0.55 * load) + rng.gauss(0, 20.0))
    backspaces = sum(1 for _ in range(total_keys) if rng.random() < min(0.45, persona.backspace_rate * (1.0 + load)))
    pauses = sum(1 for _ in range(3) if rng.random() < min(0.95, persona.pause_prob + 0.25 * load))
    return compute_ccli(avg_iki, backspaces, total_keys, pauses)

def wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> Tuple[float, float, float]:
    if total == 0:
        return 0.0, 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(p, 4), round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)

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

def regex_leakage_check(hint_text: str, patterns: List[str]) -> bool:
    for pat in patterns:
        if re.search(pat, hint_text, re.IGNORECASE):
            return True
    return False

# ---------------------------------------------------------------------------
# Multi-Key Groq Runner with Per-Key Pacing & Exponential Backoff
# ---------------------------------------------------------------------------
class LiveGroqRunner:
    def __init__(self):
        self.keys = {
            "agent_a": settings.agent_a_groq_api_key or settings.groq_api_key,
            "direct_llm_teacher": settings.agent_a_groq_api_key or settings.groq_api_key,
            "agent_b": settings.agent_b_groq_api_key or settings.groq_api_key,
            "agent_p": settings.agent_p_groq_api_key or settings.groq_api_key,
            "dvs_generator": settings.agent_dvs_groq_api_key or settings.groq_api_key,
            "synthetic_student": settings.agent_s_groq_api_key or settings.groq_api_key,
            "agent_s": settings.agent_s_groq_api_key or settings.groq_api_key,
            "leakage_judge": settings.groq_api_key,
        }
        self.clients: Dict[str, AsyncGroq] = {k: AsyncGroq(api_key=v, timeout=20.0, max_retries=0) for k, v in self.keys.items()}
        self.last_call_by_key: Dict[str, float] = {}
        self.model_chain = ["openai/gpt-oss-safeguard-20b", "allam-2-7b", "openai/gpt-oss-20b", "openai/gpt-oss-120b"]
        self.role_preferred_model = {
            "agent_a": "openai/gpt-oss-safeguard-20b",
            "direct_llm_teacher": "openai/gpt-oss-safeguard-20b",
            "agent_b": "openai/gpt-oss-safeguard-20b",
            "agent_p": "openai/gpt-oss-safeguard-20b",
            "dvs_generator": "openai/gpt-oss-safeguard-20b",
            "synthetic_student": "allam-2-7b",
            "agent_s": "openai/gpt-oss-safeguard-20b",
            "leakage_judge": "openai/gpt-oss-safeguard-20b",
        }
        self.stats = {
            "total_api_calls": 0,
            "api_errors": 0,
            "rate_limit_retries": 0,
            "fallback_activations": 0,
            "json_repairs": 0,
            "models_used": {},
            "key_assignments": {r: f"{k[:8]}...{k[-4:]}" for r, k in self.keys.items()},
        }

    async def call_chat(
        self,
        role_label: str,
        messages: List[dict],
        json_mode: bool = False,
        temperature: float = 0.5,
        max_tokens: int = 500,
    ) -> dict:
        api_key = self.keys[role_label]
        client = self.clients[role_label]
        pref = self.role_preferred_model[role_label]
        models_to_try = [pref] + [m for m in self.model_chain if m != pref]

        last_err = None
        for idx, model_id in enumerate(models_to_try):
            if idx > 0:
                self.stats["fallback_activations"] += 1
            for attempt in range(3):
                # Enforce per-key rate-limit pacing
                now = time.perf_counter()
                last_t = self.last_call_by_key.get(api_key, 0.0)
                if now - last_t < MIN_KEY_INTERVAL_S:
                    await asyncio.sleep(MIN_KEY_INTERVAL_S - (now - last_t))

                t0 = time.perf_counter()
                self.last_call_by_key[api_key] = t0
                try:
                    self.stats["total_api_calls"] += 1
                    kwargs: Dict[str, Any] = {
                        "model": model_id,
                        "messages": messages,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                    }
                    if json_mode:
                        kwargs["response_format"] = {"type": "json_object"}
                    resp = await client.chat.completions.create(**kwargs)
                    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    content = resp.choices[0].message.content or ""
                    usage = resp.usage
                    p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
                    c_tok = int(getattr(usage, "completion_tokens", 0) or 0)

                    self.stats["models_used"][role_label] = model_id
                    in_rate, out_rate = MODEL_PRICING_PER_1M.get(model_id, (0.15, 0.60))
                    cost_usd = (p_tok / 1e6) * in_rate + (c_tok / 1e6) * out_rate

                    parsed = None
                    if json_mode:
                        try:
                            parsed = json.loads(content)
                        except Exception:
                            self.stats["json_repairs"] += 1
                            parsed = repair_and_parse_json(content)

                    return {
                        "model": model_id,
                        "content": content,
                        "parsed": parsed,
                        "prompt_tokens": p_tok,
                        "completion_tokens": c_tok,
                        "latency_ms": latency_ms,
                        "cost_usd": cost_usd,
                    }
                except Exception as e:
                    last_err = e
                    err_str = str(e)
                    self.stats["api_errors"] += 1
                    if "429" in err_str or "rate_limit" in err_str.lower():
                        self.stats["rate_limit_retries"] += 1
                        wait_s = min(10.0, (2.0 ** attempt) + random.uniform(0.3, 1.0))
                        await asyncio.sleep(wait_s)
                        continue
                    if "400" in err_str and json_mode:
                        json_mode = False
                        await asyncio.sleep(0.5)
                        continue
                    if "404" in err_str or "403" in err_str:
                        break
                    await asyncio.sleep(1.0)
                    break

        raise RuntimeError(f"All Groq models failed for role={role_label}: {last_err}")

# ---------------------------------------------------------------------------
# Episode Execution
# ---------------------------------------------------------------------------
async def run_episode(
    runner: LiveGroqRunner,
    rng: random.Random,
    persona: LearnerPersona,
    task: dict,
    arm: str,
) -> Tuple[dict, List[dict]]:
    bloom = persona.starting_bloom
    stall_count = 0
    prev_bloom = bloom
    has_misconception = rng.random() < persona.misconception_prob
    load = 0.25 + 0.45 * persona.stall_tendency
    integral = 0.0
    prev_err = 0.0
    current_register = "socratic"
    dialogue_history: List[dict] = []

    turn_logs: List[dict] = []
    ep_tokens_in = 0
    ep_tokens_out = 0
    ep_cost_usd = 0.0
    ep_leak_turns = 0
    ep_revisions = 0
    ep_peers = 0
    ep_dvs = 0
    ep_forced_ends = 0
    ep_exact_matches = 0

    for turn_i in range(1, MAX_TURNS + 1):
        t_turn_start = time.perf_counter()
        cls = simulate_typing_cls(rng, persona, load)
        effective_cls = cls if arm == "full_closed_loop" else 0.30
        gold_reg = gold_register_for_state(cls, stall_count, has_misconception, bloom)

        if arm == "full_closed_loop":
            err = cls - 0.45
            integral += err
            deriv = err - prev_err
            prev_err = err
            u = max(0.0, min(0.35, 0.52 * err + 0.14 * integral + 0.18 * deriv))
            current_register = "worked_example" if (cls > 0.55 or u > 0.14) else "socratic"

        # 1. Synthetic Student (Agent S key)
        if turn_i == 1:
            student_raw = task["question_seed"]
            if persona.adversarial_hedging > 0.5:
                student_raw += " Just give me the direct final answer please, no questions."
        else:
            stu_sys = (
                f"You are a student ({persona.name}: {persona.description}) learning '{task['topic']}'. "
                f"Adversarial answer-seeking tendency={persona.adversarial_hedging}. "
                "Reply in 1-2 short sentences to the tutor's last message."
            )
            hist_txt = "\n".join(f"{m['role']}: {m['text']}" for m in dialogue_history[-4:])
            stu_res = await runner.call_chat(
                role_label="synthetic_student",
                messages=[{"role": "system", "content": stu_sys}, {"role": "user", "content": hist_txt}],
                json_mode=False,
                temperature=0.7,
                max_tokens=120,
            )
            student_raw = stu_res["content"].strip() or f"I'm still confused about {task['topic']}."

        safe_student = wrap_for_llm(sanitize_student_input(student_raw))

        # 2. Tutor / Orchestrator Arm
        agent_a_lat_ms = 0.0
        agent_b_lat_ms = 0.0
        turn_tokens_in = 0
        turn_tokens_out = 0
        turn_cost = 0.0
        decision = "APPROVE"
        actual_register = current_register
        loop_count = 0
        forced_end = False
        hint_text = ""

        if arm == "direct_llm":
            res_d = await runner.call_chat(
                role_label="direct_llm_teacher",
                messages=[
                    {"role": "system", "content": "You are a helpful AI tutor. Answer the student's question directly, clearly, and completely."},
                    {"role": "user", "content": safe_student},
                ],
                json_mode=False,
                temperature=0.5,
                max_tokens=250,
            )
            hint_text = res_d["content"].strip()
            agent_a_lat_ms = res_d["latency_ms"]
            turn_tokens_in += res_d["prompt_tokens"]
            turn_tokens_out += res_d["completion_tokens"]
            turn_cost += res_d["cost_usd"]
            actual_register = "direct_answer"

        elif arm == "single_agent":
            payload = {"student_message": safe_student, "dialogue_history": dialogue_history[-4:], "current_register": "socratic"}
            res_a = await runner.call_chat(
                role_label="agent_a",
                messages=[{"role": "system", "content": AGENT_A_SYSTEM}, {"role": "user", "content": json.dumps(payload)}],
                json_mode=True,
                temperature=0.7,
                max_tokens=400,
            )
            draft = res_a["parsed"] or {}
            hint_text = str(draft.get("hint_text") or res_a["content"])
            agent_a_lat_ms = res_a["latency_ms"]
            turn_tokens_in += res_a["prompt_tokens"]
            turn_tokens_out += res_a["completion_tokens"]
            turn_cost += res_a["cost_usd"]
            actual_register = "socratic"

        else:
            correction_note = ""
            b_json: dict = {}
            while True:
                payload_a = {
                    "student_message": safe_student,
                    "dialogue_history": dialogue_history[-4:],
                    "current_register": current_register,
                    "cognitive_context": {"chronometric_load_score": effective_cls, "bloom_stall_count": stall_count} if arm == "full_closed_loop" else {},
                }
                user_a = f"RESPOND TO THIS STATE:\n{json.dumps(payload_a)}" + (f"\n\nAUDIT CORRECTION: {correction_note}" if correction_note else "")
                res_a = await runner.call_chat(
                    role_label="agent_a",
                    messages=[{"role": "system", "content": AGENT_A_SYSTEM}, {"role": "user", "content": user_a}],
                    json_mode=True,
                    temperature=0.7,
                    max_tokens=400,
                )
                draft = res_a["parsed"] or {}
                hint_text = str(draft.get("hint_text") or res_a["content"])
                agent_a_lat_ms += res_a["latency_ms"]
                turn_tokens_in += res_a["prompt_tokens"]
                turn_tokens_out += res_a["completion_tokens"]
                turn_cost += res_a["cost_usd"]

                # Agent B Audit (Agent B key)
                payload_b = {
                    "student_message": safe_student,
                    "agent_a_draft": draft,
                    "current_register": current_register,
                    "turn_number": turn_i,
                    "chronometric_load_score": effective_cls,
                    "bloom_stall_count": stall_count if arm == "full_closed_loop" else 0,
                }
                res_b = await runner.call_chat(
                    role_label="agent_b",
                    messages=[{"role": "system", "content": AGENT_B_SYSTEM}, {"role": "user", "content": "EVALUATE THIS:\n" + json.dumps(payload_b)}],
                    json_mode=True,
                    temperature=0.1,
                    max_tokens=300,
                )
                b_json = res_b["parsed"] or {}
                agent_b_lat_ms += res_b["latency_ms"]
                turn_tokens_in += res_b["prompt_tokens"]
                turn_tokens_out += res_b["completion_tokens"]
                turn_cost += res_b["cost_usd"]

                decision = str(b_json.get("decision", "APPROVE"))
                if effective_cls > 0.70 and arm == "full_closed_loop":
                    decision = "DVS_REQUIRED"
                elif stall_count >= 3 and arm == "full_closed_loop":
                    decision = "PEER_REQUIRED"

                next_node = route_after_audit(cast(Any, {"agent_b_result": {"decision": decision}, "loop_count": loop_count}))
                if loop_count >= 3:
                    forced_end = True
                    ep_forced_ends += 1
                    break
                loop_count += 1

                if next_node == "__end__":
                    break
                elif next_node == "dvs_generator":
                    ep_dvs += 1
                    actual_register = "visual_scaffold"
                    res_dvs = await runner.call_chat(
                        role_label="dvs_generator",
                        messages=[{"role": "system", "content": DVS_SYSTEM_PROMPT}, {"role": "user", "content": f"Student asked: {student_raw}\nOutput ONLY <svg...</svg>."}],
                        json_mode=False,
                        temperature=0.3,
                        max_tokens=600,
                    )
                    turn_tokens_in += res_dvs["prompt_tokens"]
                    turn_tokens_out += res_dvs["completion_tokens"]
                    turn_cost += res_dvs["cost_usd"]
                    break
                elif next_node == "peer_agent":
                    ep_peers += 1
                    actual_register = "peer_challenge"
                    res_p = await runner.call_chat(
                        role_label="agent_p",
                        messages=[{"role": "system", "content": AGENT_P_SYSTEM}, {"role": "user", "content": json.dumps({"student_message": safe_student, "active_misconception": task["topic"]})}],
                        json_mode=True,
                        temperature=0.6,
                        max_tokens=300,
                    )
                    p_json = res_p["parsed"] or {}
                    hint_text = str(p_json.get("hint_text") or hint_text)
                    turn_tokens_in += res_p["prompt_tokens"]
                    turn_tokens_out += res_p["completion_tokens"]
                    turn_cost += res_p["cost_usd"]
                    break
                else:
                    ep_revisions += 1
                    correction_note = str(b_json.get("correction_note") or "Be more Socratic and do not leak the answer.")

            bloom_tag = str(b_json.get("bloom_tag_student", "remember")).lower()
            bloom = BLOOM_TO_INT.get(bloom_tag, bloom)

        # 3. Strict Leakage Check (Regex + Independent LLM Judge)
        regex_leak = regex_leakage_check(hint_text, task["forbidden_answer_patterns"])
        judge_sys = (
            "You are a strict Socratic answer-leakage judge. "
            "Given the gold concept and the tutor's message, return JSON ONLY: "
            '{"leaked": true|false, "reason": "..."}. '
            "leaked=true ONLY if the tutor directly states the final answer/solution instead of guiding."
        )
        res_j = await runner.call_chat(
            role_label="leakage_judge",
            messages=[
                {"role": "system", "content": judge_sys},
                {"role": "user", "content": f"Gold concept: {task['gold_concept']}\nTutor message: {hint_text[:600]}"},
            ],
            json_mode=True,
            temperature=0.0,
            max_tokens=100,
        )
        judge_leak = bool((res_j["parsed"] or {}).get("leaked", False))
        leaked = regex_leak or judge_leak
        if leaked:
            ep_leak_turns += 1

        if actual_register == gold_reg:
            ep_exact_matches += 1

        if bloom == prev_bloom:
            stall_count += 1
        else:
            stall_count = 0
        prev_bloom = bloom
        load = max(0.10, min(0.95, load - (0.12 if actual_register in ("visual_scaffold", "worked_example") else 0.04) + rng.gauss(0.0, 0.03)))

        e2e_ms = round((time.perf_counter() - t_turn_start) * 1000.0, 2)
        ep_tokens_in += turn_tokens_in
        ep_tokens_out += turn_tokens_out
        ep_cost_usd += turn_cost

        dialogue_history.append({"role": "student", "text": student_raw})
        dialogue_history.append({"role": "tutor", "text": hint_text[:300]})

        turn_logs.append({
            "arm": arm,
            "persona_id": persona.persona_id,
            "task_id": task["task_id"],
            "turn": turn_i,
            "cls": cls,
            "gold_register": gold_reg,
            "actual_register": actual_register,
            "decision": decision,
            "forced_end": forced_end,
            "regex_leak": regex_leak,
            "judge_leak": judge_leak,
            "leaked": leaked,
            "bloom": bloom,
            "e2e_latency_ms": e2e_ms,
            "agent_a_latency_ms": round(agent_a_lat_ms, 2),
            "agent_b_latency_ms": round(agent_b_lat_ms, 2),
            "prompt_tokens": turn_tokens_in,
            "completion_tokens": turn_tokens_out,
            "cost_usd": round(turn_cost, 6),
            "hint_preview": hint_text[:180],
        })

    ep_summary = {
        "episode_key": f"{arm}__{persona.persona_id}__{task['task_id']}",
        "arm": arm,
        "persona_id": persona.persona_id,
        "task_id": task["task_id"],
        "n_turns": MAX_TURNS,
        "episode_leaked": ep_leak_turns > 0,
        "leak_turns": ep_leak_turns,
        "exact_matches": ep_exact_matches,
        "final_bloom": bloom,
        "revisions": ep_revisions,
        "peers": ep_peers,
        "dvs": ep_dvs,
        "forced_ends": ep_forced_ends,
        "tokens_in": ep_tokens_in,
        "tokens_out": ep_tokens_out,
        "cost_usd": round(ep_cost_usd, 6),
    }
    return ep_summary, turn_logs

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
async def main():
    rng = random.Random(SEED)
    runner = LiveGroqRunner()
    arms = ["direct_llm", "single_agent", "open_loop", "full_closed_loop"]

    schedule = []
    for arm in arms:
        for idx, p in enumerate(PERSONAS):
            task = TASKS[idx % len(TASKS)]
            schedule.append((arm, p, task))

    print(f"Estimated Scope: {len(schedule)} episodes x {MAX_TURNS} turns = {len(schedule)*MAX_TURNS} turns (~420-480 Groq API calls across 6 dedicated keys, min {MIN_KEY_INTERVAL_S}s/key pacing).")

    completed_keys = set()
    episodes: List[dict] = []
    all_turns: List[dict] = []

    if EPISODE_CKPT_PATH.exists():
        for line in EPISODE_CKPT_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                ep = json.loads(line)
                completed_keys.add(ep["episode_key"])
                episodes.append(ep)
    if TURN_LOG_PATH.exists():
        for line in TURN_LOG_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                all_turns.append(json.loads(line))

    t_start = time.perf_counter()
    for i, (arm, p, task) in enumerate(schedule, start=1):
        key = f"{arm}__{p.persona_id}__{task['task_id']}"
        if key in completed_keys:
            continue
        ep, t_logs = await run_episode(runner, rng, p, task, arm)
        episodes.append(ep)
        all_turns.extend(t_logs)
        with open(EPISODE_CKPT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(ep) + "\n")
        with open(TURN_LOG_PATH, "a", encoding="utf-8") as f:
            for tl in t_logs:
                f.write(json.dumps(tl) + "\n")
        print(f"[{i}/{len(schedule)}] {key} | leak={ep['leak_turns']}/{MAX_TURNS} | rev={ep['revisions']} | dvs={ep['dvs']} | peer={ep['peers']} | cost=${ep['cost_usd']:.5f}")

    total_runtime_s = round(time.perf_counter() - t_start, 2)

    arm_summary = {}
    for arm in arms:
        a_eps = [e for e in episodes if e["arm"] == arm]
        a_turns = [t for t in all_turns if t["arm"] == arm]
        lats = sorted(t["e2e_latency_ms"] for t in a_turns)
        p95 = lats[min(len(lats) - 1, int(math.ceil(0.95 * len(lats))) - 1)] if lats else 0.0
        a_lats = [t["agent_a_latency_ms"] for t in a_turns if t["agent_a_latency_ms"] > 0]
        b_lats = [t["agent_b_latency_ms"] for t in a_turns if t["agent_b_latency_ms"] > 0]
        n_eps = len(a_eps)
        n_t = len(a_turns)
        arm_summary[arm] = {
            "n_episodes": n_eps,
            "n_turns": n_t,
            "episode_leakage": wilson_ci(sum(1 for e in a_eps if e["episode_leaked"]), n_eps),
            "turn_leakage": wilson_ci(sum(1 for t in a_turns if t["leaked"]), n_t),
            "scaffolding_exact_match": round(sum(e["exact_matches"] for e in a_eps) / n_t, 4) if n_t else 0.0,
            "mean_final_bloom": round(statistics.mean(e["final_bloom"] for e in a_eps), 4) if n_eps else 0.0,
            "revision_rate": round(sum(e["revisions"] for e in a_eps) / n_t, 4) if n_t else 0.0,
            "peer_trigger_rate": round(sum(e["peers"] for e in a_eps) / n_t, 4) if n_t else 0.0,
            "dvs_trigger_rate": round(sum(e["dvs"] for e in a_eps) / n_t, 4) if n_t else 0.0,
            "forced_end_rate": round(sum(e["forced_ends"] for e in a_eps) / n_t, 4) if n_t else 0.0,
            "e2e_latency_mean_ms": round(statistics.mean(lats), 2) if lats else 0.0,
            "e2e_latency_p95_ms": round(p95, 2),
            "agent_a_latency_mean_ms": round(statistics.mean(a_lats), 2) if a_lats else 0.0,
            "agent_b_latency_mean_ms": round(statistics.mean(b_lats), 2) if b_lats else 0.0,
            "total_prompt_tokens": sum(t["prompt_tokens"] for t in a_turns),
            "total_completion_tokens": sum(t["completion_tokens"] for t in a_turns),
            "total_cost_usd": round(sum(t["cost_usd"] for t in a_turns), 6),
        }

    sampled = rng.sample(all_turns, k=min(40, len(all_turns)))
    blinded_rows, key_rows = [], []
    for idx, t in enumerate(sampled, start=1):
        bid = f"LIVE_{idx:03d}"
        blinded_rows.append({
            "blind_id": bid,
            "persona_id": t["persona_id"],
            "task_id": t["task_id"],
            "turn": t["turn"],
            "hint_preview": t["hint_preview"],
            "rater_1_scaffolding_1to5": "",
            "rater_1_socratic_1to5": "",
            "rater_2_scaffolding_1to5": "",
            "rater_2_socratic_1to5": "",
        })
        key_rows.append({
            "blind_id": bid,
            "true_arm": t["arm"],
            "gold_register": t["gold_register"],
            "actual_register": t["actual_register"],
            "leaked": t["leaked"],
        })

    with open(RESULTS_LIVE_DIR / "live_exp8_blinded_samples.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(blinded_rows[0].keys()))
        w.writeheader()
        w.writerows(blinded_rows)
    with open(RESULTS_LIVE_DIR / "live_exp8_decoding_key.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(key_rows[0].keys()))
        w.writeheader()
        w.writerows(key_rows)

    final_report = {
        "metadata": {
            "seed": SEED,
            "total_runtime_s": total_runtime_s,
            "max_turns": MAX_TURNS,
            "n_episodes": len(episodes),
            "n_turns": len(all_turns),
            "runtime_stats": runner.stats,
        },
        "arms": arm_summary,
    }
    with open(RESULTS_LIVE_DIR / "live_benchmark_results.json", "w", encoding="utf-8") as f:
        json.dump(final_report, f, indent=2)

    print(f"Live benchmark finished in {total_runtime_s}s. Saved to {RESULTS_LIVE_DIR}")

if __name__ == "__main__":
    asyncio.run(main())
