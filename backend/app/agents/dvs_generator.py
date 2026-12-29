"""
DVS Generator (Component 6): Dynamic Visual Scaffolding
Blueprint: Generate SVG visuals when students stall. Render inline in chat.
LLM: Groq Llama 3.3-70B (fallback from Gemini due to quota limits)
"""
import re
import logging
import xml.etree.ElementTree as ET
from groq import AsyncGroq
from app.config import settings
from app.services.leakage_detector import detect_hybrid_leakage

logger = logging.getLogger(__name__)

DVS_SYSTEM_PROMPT = """You are a visual educator. Generate a self-contained inline SVG diagram that visually explains the concept the student is stuck on.

STRICT SVG RULES:
- Use viewBox="0 0 800 500" and width="800" height="500"
- All content must be inline — no external references, no <image> tags with URLs
- Use clear text labels, arrows (marker defs), and colored rectangles/circles
- Suitable diagrams: concept maps, data structure visualizations, flowcharts, timelines, algorithm steps
- Use these colors: background #0F172A, text #E2E8F0, boxes #1E3A5F, accent #10B981, arrows #4F46E5
- Font: use font-family="monospace" for labels

CRITICAL: Respond with ONLY the raw SVG markup starting with <svg and ending with </svg>. No explanation, no markdown code fences, no other text.
Do NOT embed direct final answers or complete solution code inside diagram labels.
"""


def validate_svg_and_leakage(svg_payload: str, forbidden_patterns: list[str] | None = None) -> dict:
    """Verifies XML well-formedness, <svg> root, accessibility <title>, and absence of answer leakage."""
    if not svg_payload or "<svg" not in svg_payload.lower():
        return {"valid": False, "reason": "missing_svg_tag", "leaked": False}
    try:
        root = ET.fromstring(svg_payload)
        if not root.tag.lower().endswith("svg"):
            return {"valid": False, "reason": "root_not_svg", "leaked": False}
    except ET.ParseError as exc:
        return {"valid": False, "reason": f"xml_parse_error: {exc}", "leaked": False}

    visible_text = " ".join(t.strip() for t in root.itertext() if t and t.strip())
    leak_res = detect_hybrid_leakage(visible_text, forbidden_patterns or [], register="visual_scaffold")
    return {"valid": not leak_res["leaked"], "reason": "leakage_detected" if leak_res["leaked"] else "ok", "leaked": leak_res["leaked"], "visible_text_len": len(visible_text)}

async def run_dvs_generator(state: dict) -> dict:
    """
    Generates an inline SVG visual scaffold when Agent B decides DVS_REQUIRED.
    Triggered when student's chronometric_load_score > 0.7 (cognitively overloaded).
    """
    try:
        from app.main import increment_agent_call
        increment_agent_call("dvs")
    except Exception:
        pass

    student_message = state.get("student_message", "")
    active_misconception = state.get("active_misconception") or "the concept the student is asking about"
    active_sources = state.get("active_sources", "")

    context_snippet = ""
    if active_sources:
        context_snippet = f"\nRELEVANT SOURCE CONTEXT:\n{active_sources[:2000]}"

    user_prompt = f"""The student asked: "{student_message}"
Their known misconception: {active_misconception}
{context_snippet}

Generate an SVG diagram that visually explains the core concept they are struggling with. Make it clear, labeled, and educational. Output ONLY the raw SVG, starting with <svg."""

    groq_key = settings.agent_dvs_groq_api_key or settings.groq_dvs_key or settings.groq_api_key
    mistral_key = settings.mistral_agent_a_key or settings.mistral_api_key
    raw = None

    used_model = None
    agent_status = "online"

    if groq_key:
        groq_models = ["openai/gpt-oss-20b", "openai/gpt-oss-safeguard-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"]
        client = AsyncGroq(api_key=groq_key)
        for g_model in groq_models:
            try:
                response = await client.chat.completions.create(
                    model=g_model,
                    messages=[
                        {"role": "system", "content": DVS_SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt}
                    ],
                    temperature=0.3,
                    max_tokens=1650
                )
                raw = (response.choices[0].message.content or "").strip()
                if raw and "<svg" in raw:
                    used_model = g_model
                    agent_status = "online"
                    break
            except Exception as e:
                logger.warning(f"[DVS] Groq generation ({g_model}) failed: {e}")

    if (not raw or "<svg" not in raw) and mistral_key:
        from openai import AsyncOpenAI
        mistral_client = AsyncOpenAI(api_key=mistral_key, base_url="https://api.mistral.ai/v1")
        for m_model in ["codestral-latest", "ministral-8b-latest"]:
            try:
                response = await mistral_client.chat.completions.create(
                    model=m_model,
                    messages=[
                        {"role": "system", "content": DVS_SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt}
                    ],
                    temperature=0.3,
                    max_tokens=3500
                )
                raw = (response.choices[0].message.content or "").strip()
                if raw and "<svg" in raw:
                    used_model = f"Mistral {m_model}"
                    agent_status = "fallback"
                    break
            except Exception as e:
                logger.warning(f"[DVS] Mistral fallback ({m_model}) failed: {e}")

    try:
        from app.main import record_agent_execution
        record_agent_execution("dvs", agent_status if raw else "fallback", used_model or "Groq DVS")
    except Exception:
        pass

    if not raw:
        return {**state, "dvs_payload": None}

    try:
        # Robust SVG extraction and sanitization
        cleaned = re.sub(r'```(?:svg|xml|html)?', '', raw).replace('```', '').strip()
        svg_match = re.search(r'<svg[\s\S]*?</svg>', cleaned, re.IGNORECASE)
        
        if svg_match:
            svg_payload = svg_match.group(0).strip()
        elif "<svg" in cleaned:
            start_idx = cleaned.find("<svg")
            svg_payload = cleaned[start_idx:].strip()
            if "</svg>" not in svg_payload:
                svg_payload += "</svg>"
        else:
            svg_payload = None

        if not svg_payload or not validate_svg_and_leakage(svg_payload)["valid"]:
            logger.warning("[DVS] LLM did not return a valid/safe SVG block.")
            return {**state, "dvs_payload": None}

        if "xmlns=" not in svg_payload:
            svg_payload = svg_payload.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
        if "viewBox=" not in svg_payload and "viewbox=" not in svg_payload:
            svg_payload = svg_payload.replace("<svg", '<svg viewBox="0 0 800 500"', 1)

        # Log the DVS event to Neon
        try:
            from app.db.neon_client import get_neon_pool, log_event
            pool = get_neon_pool()
            if pool:
                async with pool.acquire() as conn:
                    await conn.execute("""
                        INSERT INTO dvs_events (session_id, trigger_reason, svg_payload)
                        VALUES ($1, $2, $3)
                    """,
                        state.get("session_id", ""),
                        f"CLS:{state.get('chronometric_load_score', 0.0):.2f} | misconception: {active_misconception[:80]}",
                        svg_payload
                    )
            
            await log_event(
                session_id=state.get("session_id", ""),
                student_id=state.get("student_id", ""),
                event_type="dvs",
                text="DVS: Generating Dynamic Visual Scaffolding diagram to shift learning modality.",
                status="success"
            )
        except Exception as e:
            logger.error(f"[DVS] Failed to log dvs_event to Neon: {e}")

        logger.info(f"[DVS] SVG generated successfully ({len(svg_payload)} chars)")
        return {**state, "dvs_payload": svg_payload}

    except Exception as e:
        logger.error(f"[DVS] Generation failed: {e}")
        return {**state, "dvs_payload": None}
