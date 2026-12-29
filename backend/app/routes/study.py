"""
Blinded Expert Evaluation (#83) & Controlled Human Learner Study (#86) Routes.
- Stores submissions in local anonymized JSONL files in results_v3/ (and Neon DB if available).
"""
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/study", tags=["Research Study"])

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
RESULTS_V3_DIR = ROOT_DIR / "results_v3"
RESULTS_V3_DIR.mkdir(parents=True, exist_ok=True)

BLINDED_CSV = RESULTS_V3_DIR / "v3_blinded_expert_eval.csv"
ANNOTATIONS_JSONL = RESULTS_V3_DIR / "expert_annotations_submitted.jsonl"
PARTICIPANTS_JSONL = RESULTS_V3_DIR / "study_participants.jsonl"
ASSESSMENTS_JSONL = RESULTS_V3_DIR / "study_assessments.jsonl"


class ExpertAnnotationRequest(BaseModel):
    blind_id: str
    rater_id: str
    pedagogical_1to5: int = Field(ge=1, le=5)
    correctness_1to5: int = Field(ge=1, le=5)
    leakage_0or1: int = Field(ge=0, le=1)
    bloom_compliance_0or1: int = Field(ge=0, le=1)
    notes: Optional[str] = ""


class StudyRegisterRequest(BaseModel):
    participant_code: str
    cohort: str = "pilot"


class StudyAssessmentRequest(BaseModel):
    participant_id: str
    phase: str  # pretest | posttest | delayed_retention | transfer
    score: float = Field(ge=0.0, le=1.0)
    responses: Dict[str, str] = {}


@router.get("/annotate/next")
def get_next_blinded_item():
    if not BLINDED_CSV.exists():
        raise HTTPException(status_code=404, detail="Blinded evaluation file not found.")
    done_ids = set()
    if ANNOTATIONS_JSONL.exists():
        for line in ANNOTATIONS_JSONL.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done_ids.add(json.loads(line)["blind_id"])
    with open(BLINDED_CSV, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["blind_id"] not in done_ids:
                return {"item": row, "remaining": "available"}
    return {"item": None, "remaining": 0}


@router.post("/annotate/submit")
def submit_expert_annotation(req: ExpertAnnotationRequest):
    record = {**req.model_dump(), "submitted_at": datetime.now(timezone.utc).isoformat()}
    with open(ANNOTATIONS_JSONL, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    return {"status": "recorded", "blind_id": req.blind_id}


@router.post("/register")
def register_study_participant(req: StudyRegisterRequest):
    # Anonymous deterministic ID + balanced 3-arm allocation via SHA-256 hash
    digest = hashlib.sha256(req.participant_code.encode("utf-8")).hexdigest()
    participant_id = f"P_{digest[:10]}"
    arms = ["direct_llm", "open_loop", "full_closed_loop"]
    assigned_arm = arms[int(digest[:8], 16) % len(arms)]
    record = {
        "participant_id": participant_id,
        "assigned_arm": assigned_arm,
        "cohort": req.cohort,
        "registered_at": datetime.now(timezone.utc).isoformat(),
    }
    with open(PARTICIPANTS_JSONL, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    return record


@router.post("/assessment")
def submit_study_assessment(req: StudyAssessmentRequest):
    if req.phase not in ("pretest", "posttest", "delayed_retention", "transfer"):
        raise HTTPException(status_code=400, detail="Invalid assessment phase.")
    record = {**req.model_dump(), "submitted_at": datetime.now(timezone.utc).isoformat()}
    with open(ASSESSMENTS_JSONL, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    return {"status": "recorded", "participant_id": req.participant_id, "phase": req.phase}
