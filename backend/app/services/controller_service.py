"""
Production Closed-Loop Pedagogical Controller Service.
Supports Fixed Threshold, P, PI, and PID with:
- Independent per-session state
- Integral anti-windup (clamping)
- Register-switching hysteresis
- Mathematical stability metrics (MAE, RMSE, settling time, overshoot, undershoot, SSE, switch freq, oscillation)
"""
from dataclasses import dataclass, field
import math
from typing import Dict, List, Optional
from app.core.maes_config import MAESControlConfig, DEFAULT_MAES_CONFIG


@dataclass
class ControllerState:
    session_id: str
    current_register: str = "socratic"
    integral: float = 0.0
    prev_error: float = 0.0
    prev_u: float = 0.0
    error_history: List[float] = field(default_factory=list)
    load_history: List[float] = field(default_factory=list)
    u_history: List[float] = field(default_factory=list)
    register_history: List[str] = field(default_factory=list)
    switch_count: int = 0


class SessionControllerManager:
    """Maintains independent controller state per learner session."""
    def __init__(self, config: MAESControlConfig = DEFAULT_MAES_CONFIG):
        self.config = config
        self._sessions: Dict[str, ControllerState] = {}

    def get_state(self, session_id: str) -> ControllerState:
        if session_id not in self._sessions:
            self._sessions[session_id] = ControllerState(session_id=session_id)
        return self._sessions[session_id]

    def reset_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def step(
        self,
        session_id: str,
        observed_load: float,
        has_misconception: bool = False,
        bloom_stall_count: int = 0,
        controller_override: Optional[str] = None,
    ) -> dict:
        st = self.get_state(session_id)
        cfg = self.config
        mode = (controller_override or cfg.controller_type).lower()

        error = observed_load - cfg.target_load
        deriv = error - st.prev_error if st.error_history else 0.0

        # Candidate integral update with conditional anti-windup clamping
        cand_integral = max(cfg.integral_min, min(cfg.integral_max, st.integral + error))

        if mode == "fixed":
            raw_u = 0.25 if observed_load > 0.70 else (0.14 if observed_load > 0.55 else 0.0)
        elif mode == "p":
            raw_u = cfg.kp * error
        elif mode == "pi":
            raw_u = cfg.kp * error + cfg.ki * cand_integral
        elif mode == "pid":
            raw_u = cfg.kp * error + cfg.ki * cand_integral + cfg.kd * deriv
        else:
            raise ValueError(f"Unsupported controller_type: {mode}")

        u = max(cfg.u_min, min(cfg.u_max, raw_u))

        # Anti-windup: freeze integral if saturated and error pushes further into saturation
        saturated_high = raw_u > cfg.u_max and error > 0
        saturated_low = raw_u < cfg.u_min and error < 0
        if not (saturated_high or saturated_low):
            st.integral = cand_integral

        # Register selection with hysteresis + pedagogical overrides
        prev_reg = st.current_register
        next_reg = prev_reg
        if bloom_stall_count >= 3 and has_misconception:
            next_reg = "peer_challenge"
        elif observed_load > 0.70 or (prev_reg != "visual_scaffold" and u >= cfg.dvs_up) or (prev_reg == "visual_scaffold" and u >= cfg.dvs_down):
            next_reg = "visual_scaffold"
        elif (prev_reg != "worked_example" and u >= cfg.worked_up) or (prev_reg == "worked_example" and u >= cfg.worked_down):
            next_reg = "worked_example"
        elif has_misconception:
            next_reg = "analogical"
        else:
            next_reg = "socratic"

        if st.register_history and next_reg != prev_reg:
            st.switch_count += 1

        st.current_register = next_reg
        st.prev_error = error
        st.prev_u = u
        st.error_history.append(round(error, 4))
        st.load_history.append(round(observed_load, 4))
        st.u_history.append(round(u, 4))
        st.register_history.append(next_reg)

        return {
            "controller_type": mode,
            "target_load": cfg.target_load,
            "observed_load": round(observed_load, 4),
            "error": round(error, 4),
            "p_term": round(cfg.kp * error, 4),
            "i_term": round(cfg.ki * st.integral, 4) if mode in ("pi", "pid") else 0.0,
            "d_term": round(cfg.kd * deriv, 4) if mode == "pid" else 0.0,
            "control_effort_u": round(u, 4),
            "register": next_reg,
            "switched": bool(len(st.register_history) > 1 and next_reg != prev_reg),
        }


def compute_stability_metrics(
    load_history: List[float],
    target_load: float,
    register_history: List[str],
    tol: float = 0.06,
) -> dict:
    """Computes documented control-theoretic stability metrics over an episode."""
    n = len(load_history)
    if n == 0:
        return {}
    errors = [x - target_load for x in load_history]
    abs_errors = [abs(e) for e in errors]
    mae = sum(abs_errors) / n
    rmse = math.sqrt(sum(e * e for e in errors) / n)

    # Settling time: first turn from which load remains within +-tol of target
    settling_turn = n
    for i in range(n):
        if all(abs(load_history[j] - target_load) <= tol for j in range(i, n)):
            settling_turn = i + 1
            break

    # Overshoot (below target_load when cooling down from high load) & undershoot (above target)
    overshoot_pct = max([0.0] + [((target_load - x) / target_load) * 100.0 for x in load_history if x < target_load])
    undershoot_pct = max([0.0] + [((x - target_load) / target_load) * 100.0 for x in load_history if x > target_load])
    steady_state_err = sum(abs_errors[-min(3, n):]) / min(3, n)

    switches = sum(1 for i in range(1, len(register_history)) if register_history[i] != register_history[i - 1])
    switch_freq = switches / max(1, n - 1)
    diffs = [abs(load_history[i] - load_history[i - 1]) for i in range(1, n)]
    oscillation_mag = sum(diffs) / len(diffs) if diffs else 0.0

    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "settling_turns": settling_turn,
        "overshoot_pct": round(overshoot_pct, 2),
        "undershoot_pct": round(undershoot_pct, 2),
        "steady_state_error": round(steady_state_err, 4),
        "register_switches": switches,
        "switch_frequency": round(switch_freq, 4),
        "oscillation_magnitude": round(oscillation_mag, 4),
    }
