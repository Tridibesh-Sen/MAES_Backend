"""
Pytest-discoverable wrapper for the MAES empirical evaluation & verification suite.
"""
import json
from pathlib import Path

# pyrefly: ignore [missing-import]
import run_benchmark_suite
# pyrefly: ignore [missing-import]
import verify_additional_details

ROOT_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT_DIR / "results"


def test_benchmark_suite_runs_and_writes_artifacts():
    run_benchmark_suite.main()
    bench_path = RESULTS_DIR / "benchmark_results.json"
    assert bench_path.exists()
    data = json.loads(bench_path.read_text(encoding="utf-8"))
    assert data["metadata"]["seed"] == 42
    assert data["metadata"]["n_personas"] == 8
    assert (RESULTS_DIR / "exp8_blinded_samples.csv").exists()
    assert (RESULTS_DIR / "exp8_decoding_key.csv").exists()
    assert (RESULTS_DIR / "trajectory_validation.csv").exists()


def test_verification_suite_runs_and_passes_invariants():
    verify_additional_details.main()
    ver_path = RESULTS_DIR / "verification_results.json"
    assert ver_path.exists()
    data = json.loads(ver_path.read_text(encoding="utf-8"))
    assert data["state_graph_invariants"]["routing_cases_passed"] == data["state_graph_invariants"]["routing_cases_total"]
    assert data["state_graph_invariants"]["compiled_nodes_match_expected"] is True
    assert data["dag_edge_cases"]["cycle_termination"]["cycle_detected"] is True
    assert len(data["artifact_manifest"]) >= 5
