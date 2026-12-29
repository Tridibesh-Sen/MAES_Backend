import asyncpg
import json
import logging
from app.config import settings

logger = logging.getLogger(__name__)

_pool = None


async def init_neon_pool():
    global _pool
    if not _pool:
        try:
            _pool = await asyncpg.create_pool(settings.neon_database_url, min_size=1, max_size=10)
            async with _pool.acquire() as conn:
                await conn.execute("""
                    CREATE TABLE IF NOT EXISTS concept_memory_state (
                        student_id TEXT NOT NULL,
                        concept TEXT NOT NULL,
                        mastery DOUBLE PRECISION NOT NULL DEFAULT 0.15,
                        stability DOUBLE PRECISION NOT NULL DEFAULT 1.0,
                        decay_lambda DOUBLE PRECISION NOT NULL DEFAULT 0.10,
                        last_retention DOUBLE PRECISION NOT NULL DEFAULT 1.0,
                        recall_count INTEGER NOT NULL DEFAULT 0,
                        last_practiced_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                        PRIMARY KEY (student_id, concept)
                    );
                """)
            logger.info("Neon database connection pool initialized and v3 schema ensured.")
        except Exception as e:
            logger.warning(f"Neon pool initialization skipped/failed (fallback to Supabase): {e}")
            _pool = None


async def close_neon_pool():
    global _pool
    if _pool:
        try:
            await _pool.close()
        except Exception as e:
            logger.warning(f"Error closing Neon pool: {e}")
        _pool = None
        logger.info("Neon database connection pool closed.")


def get_neon_pool():
    """Returns the Neon pool if available, otherwise None."""
    return _pool


async def log_audit_entry(session_id: str, student_id: str, turn_number: int, data: dict):
    """Logs an agent turn audit event to the Neon database."""
    pool = get_neon_pool()
    if not pool:
        return

    try:
        metadata = {
            "turn_number": turn_number,
            "student_message": data.get("student_message"),
            "hint_delivered": data.get("hint_delivered"),
            "bloom_tag_student": data.get("bloom_tag_student"),
            "bloom_tag_hint": data.get("bloom_tag_hint"),
            "register_at_turn": data.get("register_at_turn"),
            "decision": data.get("decision"),
            "correction_applied": data.get("correction_applied", False),
            "struggle_level": data.get("struggle_level"),
            "scores": {
                "hint_quality": data.get("score_hint_quality"),
                "tone": data.get("score_tone"),
                "correctness": data.get("score_correctness"),
                "bloom_alignment": data.get("score_bloom_alignment"),
            },
        }

        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO audit_logs (session_id, student_id, event_type, text, status)
                VALUES ($1, $2, $3, $4, $5)
                """,
                session_id,
                student_id,
                "audit",
                json.dumps(metadata),
                data.get("decision", "APPROVED"),
            )
    except Exception as e:
        logger.warning(f"Failed to log audit entry to Neon: {e}")


async def log_event(session_id: str, student_id: str, event_type: str, text: str, status: str = "info"):
    """Generic logger for system telemetry events to Neon and memory buffer."""
    try:
        from app.routes.audit import record_memory_log
        record_memory_log(session_id, event_type, text, status)
    except Exception:
        pass

    pool = get_neon_pool()
    if not pool:
        return

    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO audit_logs (session_id, student_id, event_type, text, status)
                VALUES ($1, $2, $3, $4, $5)
                """,
                session_id,
                student_id,
                event_type,
                text,
                status,
            )
    except Exception as e:
        logger.error(f"Failed to log event: {e}")


async def upsert_concept_memory(
    student_id: str,
    concept: str,
    mastery: float,
    stability: float,
    decay_lambda: float = 0.10,
    last_retention: float = 1.0,
    recall_count: int = 1,
):
    """Persists cross-session concept mastery, stability, and retention in Neon DB."""
    pool = get_neon_pool()
    if not pool:
        return
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO concept_memory_state (
                student_id, concept, mastery, stability, decay_lambda, last_retention, recall_count, last_practiced_at, updated_at
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, now(), now())
            ON CONFLICT (student_id, concept) DO UPDATE SET
                mastery = EXCLUDED.mastery,
                stability = EXCLUDED.stability,
                decay_lambda = EXCLUDED.decay_lambda,
                last_retention = EXCLUDED.last_retention,
                recall_count = concept_memory_state.recall_count + 1,
                last_practiced_at = now(),
                updated_at = now()
            """,
            student_id, concept, mastery, stability, decay_lambda, last_retention, recall_count,
        )


async def get_student_memory_profile(student_id: str) -> list[dict]:
    """Fetches persisted cross-session concept memory states for a learner."""
    pool = get_neon_pool()
    if not pool:
        return []
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT concept, mastery, stability, decay_lambda, last_retention, recall_count, last_practiced_at
            FROM concept_memory_state
            WHERE student_id = $1
            """,
            student_id,
        )
        return [dict(r) for r in rows]
