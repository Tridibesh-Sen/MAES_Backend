"""
Chronometric Cognitive Load Index (CCLI) Backend Service.
Matches frontend/src/hooks/useCCLI.ts mathematically, plus:
- Adaptive per-learner IKI baseline normalization
- Active-window / tab-switch / network-stall filtering
- Copy-paste, short-input, mobile, and accessibility-pause robustness
"""
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class TelemetrySample:
    iki_samples_ms: List[float]
    backspaces: int
    total_keys: int
    pauses: int
    window_active: bool = True
    tab_switched: bool = False
    paste_chars: int = 0
    accessibility_mode: bool = False
    network_rtt_ms: float = 0.0


def compute_ccli_raw(avg_iki_ms: float, backspaces: int, total_keys: int, pauses: int) -> float:
    """Exact parity with frontend/src/hooks/useCCLI.ts."""
    iki_penalty = min(1.0, max(0.0, (avg_iki_ms - 100.0) / 500.0))
    backspace_penalty = min(1.0, (backspaces / total_keys) * 3.0) if total_keys > 5 else 0.0
    pause_penalty = min(1.0, pauses * 0.2)
    return round((iki_penalty + backspace_penalty + pause_penalty) / 3.0, 3)


def compute_ccli_robust(
    sample: TelemetrySample,
    learner_baseline_iki_ms: float = 200.0,
    pause_threshold_ms: float = 2000.0,
    inactivity_cap_ms: float = 15000.0,
) -> dict:
    """
    Robust CCLI with:
    1. Filtering out inactive/tab-switch/network-RTT artifacts (>15s gaps or inactive window).
    2. Short-input & copy-paste guard (if paste_chars > 20 and total_keys <= 5, treat as low typing load).
    3. Learner-specific IKI baseline normalization + accessibility pause dampening.
    """
    if not sample.window_active or sample.tab_switched:
        return {"cls": 0.25, "filtered_reason": "inactive_or_tab_switch", "valid": False}

    # Filter out extreme inactivity spikes and subtract client-known network RTT if embedded
    clean_ikis = [
        max(50.0, iki - max(0.0, sample.network_rtt_ms))
        for iki in sample.iki_samples_ms
        if 0 < iki <= inactivity_cap_ms
    ]

    if sample.paste_chars > 20 and sample.total_keys <= 5:
        return {"cls": 0.15, "filtered_reason": "paste_dominant_input", "valid": True}

    avg_iki = sum(clean_ikis) / len(clean_ikis) if clean_ikis else learner_baseline_iki_ms
    # Adaptive normalization relative to learner's personal baseline
    rel_iki = max(100.0, 100.0 + (avg_iki - learner_baseline_iki_ms) + 100.0) if learner_baseline_iki_ms > 250.0 else avg_iki

    effective_pauses = max(0, sample.pauses - 2) if sample.accessibility_mode else sample.pauses
    cls = compute_ccli_raw(rel_iki, sample.backspaces, sample.total_keys, effective_pauses)

    return {
        "cls": cls,
        "avg_iki_clean_ms": round(avg_iki, 2),
        "effective_pauses": effective_pauses,
        "filtered_reason": None,
        "valid": True,
    }
