"""
Centralized MAES Production & Experimental Configuration (v3).
Allows selecting controller modes, gains, hysteresis, anti-windup, decay,
and Bloom enforcement without editing agent source code.
"""
from dataclasses import dataclass, asdict
from typing import Literal

ControllerType = Literal["fixed", "p", "pi", "pid"]

@dataclass
class MAESControlConfig:
    controller_type: ControllerType = "pi"
    target_load: float = 0.45
    kp: float = 0.50
    ki: float = 0.14
    kd: float = 0.16
    u_min: float = 0.0
    u_max: float = 0.35
    integral_min: float = -1.5
    integral_max: float = 1.5
    # Register-switching hysteresis bands
    worked_up: float = 0.12
    worked_down: float = 0.08
    dvs_up: float = 0.24
    dvs_down: float = 0.18
    # Epistemic memory decay
    decay_lambda_default: float = 0.10
    review_threshold: float = 0.60
    stability_success_mult: float = 1.35
    stability_fail_mult: float = 0.75
    # Guardrails & Prompts
    max_revision_loops: int = 3
    enforce_bloom_alignment: bool = True
    prompt_version: str = "v3.0-strict-socratic"

    def to_dict(self) -> dict:
        return asdict(self)

DEFAULT_MAES_CONFIG = MAESControlConfig()
