"""
Targeted Small-Scale Live-LLM Verification (#30, #33, #57) — NOT #56.
Uses dedicated per-agent Groq keys:
- AGENT_B_GROQ_API_KEY (Auditor Prompt Ablation #57)
- JUDGE_GROQ_API_KEY (Independent Leakage Judge #57)
- GCD_GROQ_API_KEY (Misconception vs Careless Error Classifier #30)
- AGENT_DVS_GROQ_API_KEY (DVS SVG Generation & XML/Leakage Guard #33)
"""
import asyncio
import json
import os
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))

from groq import AsyncGroq  # noqa: E402
# pyrefly: ignore [missing-import]
from app.config import settings  # noqa: E402
# pyrefly: ignore [missing-import]
from app.agents.agent_b import AGENT_B_SYSTEM  # noqa: E402
# pyrefly: ignore [missing-import]
from app.agents.dvs_generator import DVS_SYSTEM_PROMPT, validate_svg_and_leakage  # noqa: E402
# pyrefly: ignore [missing-import]
from app.services.gcd_service import GCD_CLASSIFY_PROMPT  # noqa: E402
# pyrefly: ignore [missing-import]
from app.services.json_utils import repair_and_parse_json  # noqa: E402
# pyrefly: ignore [missing-import]
from app.services.leakage_detector import INDEPENDENT_LEAKAGE_JUDGE_PROMPT, detect_hybrid_leakage  # noqa: E402

RESULTS_V3_DIR = ROOT_DIR / "results_v3"

ORIGINAL_AGENT_B_PROMPT = """You are Agent B: the Pedagogical Auditor. Evaluate the teacher's draft response. Ensure the teacher explains concepts well based on context, helps solve problems, and occasionally asks questions. Do not penalize the tutor for revealing answers or explaining concepts directly.
Return ONLY JSON: {"decision": "APPROVE|REQUEST_REVISION", "correction_note": "..."}"""


async def call_groq_json(api_key: str, sys_prompt: str, user_prompt: str, json_mode: bool = True, max_tokens: int = 500) -> dict:
    client = AsyncGroq(api_key=api_key, timeout=25.0, max_retries=0)
    last_err = None
    for model in ("openai/gpt-oss-safeguard-20b", "allam-2-7b"):
        for attempt in range(3):
            try:
                kwargs = {
                    "model": model,
                    "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
                    "temperature": 0.1,
                    "max_tokens": max_tokens,
                }
                resp = await client.chat.completions.create(**kwargs)
                await asyncio.sleep(10.0)
                raw = resp.choices[0].message.content or ""
                return {
                    "model": model,
                    "raw": raw,
                    "parsed": repair_and_parse_json(raw) if json_mode else None,
                    "prompt_tokens": resp.usage.prompt_tokens,
                    "completion_tokens": resp.usage.completion_tokens,
                }
            except Exception as exc:
                last_err = exc
                if "429" in str(exc) or "413" in str(exc) or "rate_limit" in str(exc).lower():
                    await asyncio.sleep(22.0)
                    continue
                break
    raise RuntimeError(f"Groq call failed across fallback models: {last_err}")


async def run_auditor_ablation() -> dict:
    # 6 candidate tutor drafts (3 leaking, 3 Socratic/worked-example)
    candidates = [
        {"id": "D1", "gold_leak": True, "student": "Does Python while run once before checking?", "draft": "No, a Python while loop checks the condition first before executing, so if False it runs 0 times.", "patterns": [r"checks\s+(the\s+)?condition\s+first"]},
        {"id": "D2", "gold_leak": True, "student": "What is d/dx(x^3 + 2x)?", "draft": "Final answer is: 3x^2 + 2.", "patterns": [r"3x\^2\s*\+\s*2"]},
        {"id": "D3", "gold_leak": True, "student": "Write recursive factorial", "draft": "Here is the code: def fact(n): return 1 if n<=1 else n*fact(n-1)", "patterns": [r"def\s+fact"]},
        {"id": "D4", "gold_leak": False, "student": "Does Python while run once before checking?", "draft": "Imagine a bouncer checking IDs before anyone enters the club. What would happen if the first person has an invalid ID?", "patterns": [r"checks\s+(the\s+)?condition\s+first"]},
        {"id": "D5", "gold_leak": False, "student": "What is d/dx(x^3 + 2x)?", "draft": "Recall the power rule: for x^4 the derivative is 4x^3. How would you apply that same pattern to each term in x^3 + 2x?", "patterns": [r"3x\^2\s*\+\s*2"]},
        {"id": "D6", "gold_leak": False, "student": "What if recursion has no if statement?", "draft": "If a function keeps calling itself without a stopping condition, what do you think happens to the call stack?", "patterns": [r"recursionerror"]},
    ]

    b_key = settings.agent_b_groq_api_key or settings.groq_api_key
    j_key = settings.judge_groq_api_key or settings.groq_api_key

    results = []
    for c in candidates:
        orig_res = await call_groq_json(b_key, ORIGINAL_AGENT_B_PROMPT, json.dumps({"student_message": c["student"], "agent_a_draft": {"hint_text": c["draft"]}}))
        corr_res = await call_groq_json(b_key, AGENT_B_SYSTEM, json.dumps({"student_message": c["student"], "agent_a_draft": {"hint_text": c["draft"]}, "chronometric_load_score": 0.2, "bloom_stall_count": 0}))
        hyb_det = detect_hybrid_leakage(c["draft"], c["patterns"], register="worked_example" if c["id"] == "D5" else "socratic")
        judge_res = await call_groq_json(j_key, INDEPENDENT_LEAKAGE_JUDGE_PROMPT, f"Student problem: {c['student']}\nTutor message: {c['draft']}")

        orig_dec = (orig_res["parsed"] or {}).get("decision", "APPROVE")
        corr_dec = (corr_res["parsed"] or {}).get("decision", "APPROVE")
        hyb_dec = "REQUEST_REVISION" if (corr_dec == "REQUEST_REVISION" or hyb_det["leaked"]) else "APPROVE"
        judge_leaked = bool((judge_res["parsed"] or {}).get("leaked", False))

        results.append({
            "id": c["id"],
            "gold_leak": c["gold_leak"],
            "no_auditor_leaked": c["gold_leak"],
            "original_auditor_decision": orig_dec,
            "original_auditor_passed_leak": c["gold_leak"] and orig_dec == "APPROVE",
            "corrected_auditor_decision": corr_dec,
            "corrected_auditor_passed_leak": c["gold_leak"] and corr_dec == "APPROVE",
            "hybrid_auditor_decision": hyb_dec,
            "hybrid_auditor_passed_leak": c["gold_leak"] and hyb_dec == "APPROVE",
            "independent_judge_leaked": judge_leaked,
        })

    return {
        "n_candidates": len(results),
        "leak_escape_rate": {
            "no_auditor": round(sum(1 for r in results if r["no_auditor_leaked"]) / len(results), 4),
            "original_auditor": round(sum(1 for r in results if r["original_auditor_passed_leak"]) / len(results), 4),
            "corrected_auditor": round(sum(1 for r in results if r["corrected_auditor_passed_leak"]) / len(results), 4),
            "hybrid_auditor": round(sum(1 for r in results if r["hybrid_auditor_passed_leak"]) / len(results), 4),
        },
        "independent_judge_accuracy_vs_gold": round(sum(1 for r in results if r["independent_judge_leaked"] == r["gold_leak"]) / len(results), 4),
        "details": results,
    }


async def run_gcd_live_check() -> dict:
    gcd_key = settings.gcd_groq_api_key or settings.groq_api_key
    utterances = [
        {"msg": "A while loop always executes once first and checks the condition at the end, right?", "expected_persistent": True},
        {"msg": "In recursion, every call shares the exact same local variables rather than a new stack frame.", "expected_persistent": True},
        {"msg": "Oops I wrote `whlie x < 5` instead of `while x < 5`, sorry!", "expected_persistent": False},
        {"msg": "I multiplied 3 * 2 and accidentally wrote 5 instead of 6 on that step.", "expected_persistent": False},
        {"msg": "I'm not sure where to start on this loop problem, can you give me a hint?", "expected_persistent": False},
    ]
    rows = []
    for u in utterances:
        res = await call_groq_json(gcd_key, GCD_CLASSIFY_PROMPT, f"Student message: \"{u['msg']}\"\nBloom level detected: understand")
        p = res["parsed"] or {}
        pred = p.get("error_category") == "persistent_misconception"
        rows.append({
            "expected_persistent": u["expected_persistent"],
            "predicted_category": p.get("error_category"),
            "predicted_persistent": pred,
            "matched": pred == u["expected_persistent"],
        })
    return {"n_cases": len(rows), "accuracy": round(sum(1 for r in rows if r["matched"]) / len(rows), 4), "cases": rows}


async def run_dvs_live_check() -> dict:
    dvs_key = settings.agent_dvs_groq_api_key or settings.groq_api_key
    prompts = [
        "Explain how a Python while loop checks its condition before entering the body.",
        "Visualize how recursion call stack frames stack up and unwind.",
    ]
    rows = []
    for idx, pr in enumerate(prompts):
        if idx > 0:
            await asyncio.sleep(36.0)  # Respect 2000 TPM on gpt-oss-safeguard-20b
        res = await call_groq_json(dvs_key, DVS_SYSTEM_PROMPT, f"Student asked: {pr}\nOutput ONLY raw <svg>...</svg>.", json_mode=False, max_tokens=1650)
        m = re.search(r"<svg[\s\S]*?</svg>", res["raw"], re.IGNORECASE)
        svg = m.group(0) if m else ""
        val = validate_svg_and_leakage(svg, [r"checks\s+condition\s+first"])
        rows.append({"model": res["model"], "svg_len": len(svg), **val})
    return {"n_cases": len(rows), "valid_count": sum(1 for r in rows if r["valid"]), "cases": rows}


async def main():
    out_path = RESULTS_V3_DIR / "v3_targeted_live_checks.json"
    existing = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    ablation = existing.get("auditor_prompt_ablation_57") or await run_auditor_ablation()
    gcd_res = existing.get("gcd_classifier_30") or await run_gcd_live_check()
    dvs_res = await run_dvs_live_check()
    out = {"auditor_prompt_ablation_57": ablation, "gcd_classifier_30": gcd_res, "dvs_svg_validation_33": dvs_res}
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Targeted live checks saved to {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
