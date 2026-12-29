from fastapi import APIRouter, Depends, HTTPException
from app.db.models import SessionStartRequest, SessionEndRequest
from app.db.supabase_client import (
    create_session,
    get_learner_model,
    end_session as db_end_session,
    upsert_concept_memory_supabase,
)
from app.db.upstash_client import set_session_context, delete_session, get_session_context
from app.services.epistemic_dag_service import compute_retention, update_concept_stability
from app.middleware.auth import get_current_user
from datetime import datetime, timezone
import uuid
import asyncio
import logging

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/start")
async def start_session(req: SessionStartRequest, user: dict = Depends(get_current_user)):
    session_id = str(uuid.uuid4())
    student_id = user["user_id"]

    # Create session in Supabase (wrap in thread)
    await asyncio.to_thread(create_session, session_id, student_id, req.domain, req.notebook_id)

    # Load learner model (wrap in thread)
    learner_model = await asyncio.to_thread(get_learner_model, student_id)

    # Cross-session epistemic memory hydration (Neon primary, Supabase mastery_levels fallback)
    concept_memory = {}
    review_concepts = []
    try:
        from app.db.neon_client import get_student_memory_profile
        rows = await get_student_memory_profile(student_id)
        now = datetime.now(timezone.utc)
        for r in rows:
            last_ts = r.get("last_practiced_at") or now
            days = max(0.0, (now - last_ts).total_seconds() / 86400.0)
            ret = compute_retention(1.0, days, r.get("decay_lambda", 0.10), r.get("stability", 1.0))
            concept_memory[r["concept"]] = {**r, "last_practiced_at": last_ts.isoformat(), "current_retention": ret}
            if ret < 0.60:
                review_concepts.append(r["concept"])
    except Exception:
        levels = learner_model.get("mastery_levels") or {}
        if isinstance(levels, dict):
            concept_memory = levels

    # Initialize cache in Upstash Redis
    await set_session_context(session_id, {
        "student_id": student_id,
        "domain": req.domain,
        "notebook_id": req.notebook_id,
        "turn_number": 1,
        "current_register": learner_model.get("preferred_style", "socratic"),
        "learner_model": learner_model,
        "concept_memory": concept_memory,
        "review_concepts": review_concepts,
        "history": [],
    })
    # Log session start
    from app.db.neon_client import log_event
    await log_event(
        session_id=session_id,
        student_id=student_id,
        event_type="session_started",
        text=f"Session: Initialized active tutoring session '{session_id}' in domain '{req.domain}'.",
        status="done"
    )

    return {"session_id": session_id, "review_concepts": review_concepts}

@router.post("/end")
async def end_session(req: SessionEndRequest, user: dict = Depends(get_current_user)):
    context = await get_session_context(req.session_id)
    if context and context.get("student_id") != user["user_id"]:
        raise HTTPException(status_code=403, detail="Unauthorized access to this session.")

    # Persist cross-session concept mastery/stability on session end
    if context:
        student_id = context.get("student_id", user["user_id"])
        concept = context.get("domain") or "general"
        prev = (context.get("concept_memory") or {}).get(concept, {})
        turns = max(1, context.get("turn_number", 1) - 1)
        new_mastery = min(1.0, float(prev.get("mastery", 0.20)) + 0.05 * min(5, turns))
        new_stab = update_concept_stability(float(prev.get("stability", 1.0)), recalled_correctly=True, elapsed_days=1.0)
        try:
            await asyncio.to_thread(upsert_concept_memory_supabase, student_id, concept, new_mastery, new_stab, 0.10, 1.0)
        except Exception as e:
            logger.warning(f"Supabase concept memory save skipped: {e}")
        try:
            from app.db.neon_client import upsert_concept_memory
            await upsert_concept_memory(student_id, concept, new_mastery, new_stab, 0.10, 1.0)
        except Exception as e:
            logger.warning(f"Neon concept memory save skipped: {e}")

    # End in DB
    await asyncio.to_thread(db_end_session, req.session_id)
    # Clear cache
    await delete_session(req.session_id)
    
    # Log session end
    from app.db.neon_client import log_event
    await log_event(
        session_id=req.session_id,
        student_id=user["user_id"],
        event_type="session_ended",
        text=f"Session: Tutoring session '{req.session_id}' concluded and context cleared.",
        status="done"
    )
    
    return {"status": "ended"}
