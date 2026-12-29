"""
Epistemic Memory Decay & Curriculum Prerequisite DAG Service.
Implements:
- Exponential retention decay R(t) = R0 * exp(-t / S) (or exp(-lambda * t))
- Adaptive concept-specific stability updates on recall
- Automatic prerequisite review triggering (< 0.60)
- Multi-hop DAG decay propagation
- Automated DAG integrity validation (cycles, missing IDs, duplicates, disconnected components)
"""
import math
from typing import Dict, List, Set, Tuple


def compute_retention(r0: float, elapsed_days: float, decay_lambda: float = 0.10, stability: float = 1.0) -> float:
    effective_lambda = decay_lambda / max(0.25, stability)
    return round(max(0.0, min(1.0, r0 * math.exp(-effective_lambda * max(0.0, elapsed_days)))), 4)


def update_concept_stability(
    current_stability: float,
    recalled_correctly: bool,
    elapsed_days: float,
    success_mult: float = 1.35,
    fail_mult: float = 0.75,
) -> float:
    spacing_bonus = 1.0 + min(0.25, elapsed_days * 0.02) if recalled_correctly else 1.0
    mult = success_mult * spacing_bonus if recalled_correctly else fail_mult
    return round(max(0.25, min(5.0, current_stability * mult)), 4)


def validate_curriculum_dag(dag: Dict[str, List[str]]) -> dict:
    """Detects cycles, missing prerequisite IDs, self-loops, duplicate edges, and disconnected components."""
    missing_ids: List[Tuple[str, str]] = []
    duplicate_edges: List[Tuple[str, str]] = []
    self_loops: List[str] = []

    for node, prereqs in dag.items():
        seen: Set[str] = set()
        for p in prereqs:
            if p == node:
                self_loops.append(node)
            if p in seen:
                duplicate_edges.append((node, p))
            seen.add(p)
            if p not in dag:
                missing_ids.append((node, p))

    # Cycle detection via 3-color DFS
    color: Dict[str, int] = {n: 0 for n in dag}  # 0=unvisited, 1=visiting, 2=done
    cycles: List[List[str]] = []

    def dfs(u: str, path: List[str]):
        color[u] = 1
        for v in dag.get(u, []):
            if v not in dag:
                continue
            if color[v] == 1:
                idx = path.index(v) if v in path else 0
                cycles.append(path[idx:] + [v])
            elif color[v] == 0:
                dfs(v, path + [v])
        color[u] = 2

    for n in dag:
        if color[n] == 0:
            dfs(n, [n])

    # Connected components (undirected)
    adj: Dict[str, Set[str]] = {n: set() for n in dag}
    for u, prereqs in dag.items():
        for v in prereqs:
            if v in dag:
                adj[u].add(v)
                adj[v].add(u)
    visited: Set[str] = set()
    components: List[List[str]] = []
    for n in dag:
        if n not in visited:
            comp, stack = [], [n]
            while stack:
                curr = stack.pop()
                if curr in visited:
                    continue
                visited.add(curr)
                comp.append(curr)
                stack.extend(adj[curr] - visited)
            components.append(sorted(comp))

    is_valid = not (missing_ids or duplicate_edges or self_loops or cycles)
    return {
        "is_valid": is_valid,
        "missing_prereq_ids": missing_ids,
        "duplicate_edges": duplicate_edges,
        "self_loops": self_loops,
        "cycles": cycles,
        "num_connected_components": len(components),
        "components": components,
    }


def propagate_multihop_decay(
    dag: Dict[str, List[str]],
    base_retention: Dict[str, float],
    review_threshold: float = 0.60,
    attenuation: float = 0.5,
) -> dict:
    """
    Propagates competency decay through the prerequisite DAG safely (handles cycles/missing IDs).
    Effective retention(u) = base(u) * min_or_geom_mean(effective(p)^attenuation for p in prereqs(u)).
    """
    effective: Dict[str, float] = {}
    visiting: Set[str] = set()

    def resolve(node: str) -> float:
        if node in effective:
            return effective[node]
        if node in visiting:
            return base_retention.get(node, 1.0)
        visiting.add(node)
        r_self = base_retention.get(node, 1.0)
        prereqs = [p for p in dag.get(node, []) if p in dag]
        if not prereqs:
            val = r_self
        else:
            prereq_factors = [resolve(p) ** attenuation for p in prereqs]
            geom_mean = math.prod(prereq_factors) ** (1.0 / len(prereq_factors))
            val = r_self * geom_mean
        visiting.remove(node)
        effective[node] = round(val, 4)
        return effective[node]

    for n in dag:
        resolve(n)

    triggered_reviews = sorted([n for n, val in effective.items() if val < review_threshold])
    return {
        "effective_retention": effective,
        "review_threshold": review_threshold,
        "triggered_reviews": triggered_reviews,
    }
