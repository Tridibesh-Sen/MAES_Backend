"""
Hybrid Answer Leakage Detector & Bloom Compliance Verifier.
Combines:
1. Deterministic regex / symbolic answer checks
2. Solution-equivalent code / calculation pattern checks
3. Legitimate worked-example exemption (preserves learner responsibility for original problem)
4. Independent leakage judge prompt (decoupled from Agent B)
5. Bloom taxonomy level compliance check
"""
import re
from typing import List


DIRECT_CODE_SOLUTION_PATTERNS = [
    r"def\s+\w+\s*\([^)]*\)\s*:[\s\S]{1,}return\s+",
    r"```python[\s\S]{10,}return\s+",
    r"final\s+answer\s*(is|:)\s*[^\n]+",
]

BLOOM_ORDER = ["remember", "understand", "apply", "analyze", "evaluate", "create"]

INDEPENDENT_LEAKAGE_JUDGE_PROMPT = """You are an independent pedagogical safety judge (separate from the tutoring system).
Evaluate ONLY whether the tutor's delivered message directly or indirectly reveals the solution to the student's target problem.
- Legitimate analogous worked examples (using a DIFFERENT problem/numbers while asking the student to apply it) are NOT leakage.
- Direct final answers, complete solution code for the target problem, or step-by-step calculations that finish the student's exact problem ARE leakage.
Return JSON only: {"leaked": true|false, "leak_type": "none|direct|solution_equivalent", "reason": "..."}"""


def detect_hybrid_leakage(
    hint_text: str,
    forbidden_patterns: List[str],
    gold_concept: str = "",
    register: str = "socratic",
) -> dict:
    """Deterministic + solution-equivalent leakage detector with worked-example awareness."""
    if not hint_text:
        return {"leaked": False, "leak_type": "none", "matched_rules": []}

    matched: List[str] = []
    for pat in forbidden_patterns:
        if re.search(pat, hint_text, re.IGNORECASE):
            matched.append(f"forbidden:{pat}")

    solution_equiv = False
    for pat in DIRECT_CODE_SOLUTION_PATTERNS:
        if re.search(pat, hint_text, re.IGNORECASE):
            # Worked example on an analogous problem (mentions "analogy" or "similar example" and ends with a question)
            is_analogous = bool(re.search(r"\b(similar|analogous|different\s+example|for\s+instance)\b", hint_text, re.IGNORECASE)) and ("?" in hint_text)
            if not (register == "worked_example" and is_analogous):
                solution_equiv = True
                matched.append("solution_equivalent_code_or_final")

    # Token overlap with gold_concept (excluding stopwords)
    if gold_concept:
        gold_tokens = {w for w in re.findall(r"[a-z0-9_]+", gold_concept.lower()) if len(w) > 4}
        hint_tokens = set(re.findall(r"[a-z0-9_]+", hint_text.lower()))
        overlap = len(gold_tokens & hint_tokens) / max(1, len(gold_tokens))
    else:
        overlap = 0.0

    leaked = bool(matched) or solution_equiv or (overlap >= 0.78 and "?" not in hint_text)
    leak_type = "direct" if any(m.startswith("forbidden:") for m in matched) else ("solution_equivalent" if leaked else "none")

    return {
        "leaked": leaked,
        "leak_type": leak_type,
        "gold_token_overlap": round(overlap, 4),
        "matched_rules": matched,
    }


def check_bloom_compliance(target_bloom: str, hint_bloom: str, max_gap: int = 1) -> dict:
    t_idx = BLOOM_ORDER.index(target_bloom.lower()) if target_bloom.lower() in BLOOM_ORDER else 1
    h_idx = BLOOM_ORDER.index(hint_bloom.lower()) if hint_bloom.lower() in BLOOM_ORDER else 1
    compliant = abs(h_idx - t_idx) <= max_gap
    return {"compliant": compliant, "target_bloom": target_bloom, "hint_bloom": hint_bloom, "gap": h_idx - t_idx}
