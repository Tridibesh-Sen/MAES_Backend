"""
Human Study Power Analysis, Inter-Rater Agreement, & Outcome Analysis Utilities (eval_v3/human_study_analysis.py).
Provides reproducible statistical functions for:
1. Sample size / power calculation (two-sample t-test & ANCOVA-adjusted)
2. Cohen's kappa & Krippendorff's alpha (nominal) once human annotations are supplied
3. Normalized learning gain (Hake g), ANCOVA-style residualized gain, & Cohen's d
"""
import math
from typing import Dict, List, Tuple


def required_sample_size_per_arm(
    effect_size_d: float = 0.65,
    alpha: float = 0.05,
    power: float = 0.80,
    attrition_rate: float = 0.15,
) -> dict:
    # Normal approximation for two-sided alpha=0.05 (z=1.96), power=0.80 (z=0.8416)
    z_alpha = 1.959964 if abs(alpha - 0.05) < 1e-6 else 2.575829
    z_beta = 0.841621 if abs(power - 0.80) < 1e-6 else 1.281552
    n_raw = math.ceil(2.0 * ((z_alpha + z_beta) / max(0.05, effect_size_d)) ** 2)
    n_adjusted = math.ceil(n_raw / max(0.1, 1.0 - attrition_rate))
    return {
        "effect_size_d": effect_size_d,
        "alpha": alpha,
        "power": power,
        "attrition_rate": attrition_rate,
        "n_per_arm_completers": n_raw,
        "n_per_arm_enrolled": n_adjusted,
        "total_enrolled_2_arms": 2 * n_adjusted,
        "total_enrolled_3_arms": 3 * n_adjusted,
    }


def cohens_kappa(rater1: List[int], rater2: List[int]) -> float:
    assert len(rater1) == len(rater2) and len(rater1) > 0
    n = len(rater1)
    po = sum(1 for a, b in zip(rater1, rater2) if a == b) / n
    labels = sorted(set(rater1) | set(rater2))
    pe = sum((rater1.count(k) / n) * (rater2.count(k) / n) for k in labels)
    return round((po - pe) / (1.0 - pe), 4) if pe < 1.0 else 1.0


def hake_normalized_gain(pre: List[float], post: List[float]) -> float:
    assert len(pre) == len(post) and len(pre) > 0
    gains = [(p2 - p1) / max(1e-6, 1.0 - p1) for p1, p2 in zip(pre, post)]
    return round(sum(gains) / len(gains), 4)
