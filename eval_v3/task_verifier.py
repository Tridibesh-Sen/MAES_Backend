"""
Independent Executable Task Correctness Verifier (#51).
Verifies student/reference coding and mathematical answers via:
1. Safe subprocess unit-test execution for Python code tasks (e.g., factorial, reverse_string, while_loop_count).
2. Multi-point numerical evaluation for calculus/algebra expression tasks (e.g., derivative of x^3 + 2x).
"""
import math
import subprocess
import sys
from typing import Callable, Dict


def verify_python_function(code: str, fn_name: str, test_cases: list[tuple]) -> dict:
    """Executes student Python function against unit test cases in an isolated subprocess with a 3s timeout."""
    script = f"""
import json
{code}
results = []
cases = {repr(test_cases)}
for args, expected in cases:
    actual = {fn_name}(*args)
    results.append(actual == expected)
print(json.dumps({{"passed": sum(results), "total": len(results), "all_passed": all(results)}}))
"""
    try:
        proc = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if proc.returncode != 0:
            return {"all_passed": False, "passed": 0, "total": len(test_cases), "error": proc.stderr.strip()[:200]}
        import json
        return json.loads(proc.stdout.strip())
    except Exception as exc:
        return {"all_passed": False, "passed": 0, "total": len(test_cases), "error": str(exc)}


def verify_math_expression(expr: str, ref_fn: Callable[[float], float], test_points: list[float] | None = None) -> dict:
    """Evaluates a math expression string (e.g., '3*x**2 + 2') at multiple test points."""
    pts = test_points or [-2.0, -0.5, 0.0, 1.5, 3.0]
    norm = expr.replace("^", "**").replace("3x", "3*x").replace("2x", "2*x")
    safe_env = {"__builtins__": {}, "sin": math.sin, "cos": math.cos, "exp": math.exp, "log": math.log}
    matches = 0
    try:
        for x in pts:
            val = float(eval(norm, safe_env, {"x": x}))
            if abs(val - ref_fn(x)) < 1e-6:
                matches += 1
        return {"all_passed": matches == len(pts), "passed": matches, "total": len(pts)}
    except Exception as exc:
        return {"all_passed": False, "passed": 0, "total": len(pts), "error": str(exc)}
