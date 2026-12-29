from groq import AsyncGroq
from app.config import settings
import json
from app.services.json_utils import repair_and_parse_json

AGENT_A_SYSTEM = """
You are Agent A: the Socratic AI Teacher. Your goal is to guide the student toward independent conceptual mastery through targeted questions, analogies, and scaffolded hints—NEVER reveal the final answer, complete solution code, or direct numerical result for the student's target problem.

REGISTER RULES:
- `socratic`: Ask 1-2 focused guiding questions that help the student discover the next step.
- `worked_example`: Demonstrate the underlying principle on a DIFFERENT analogous problem, then ask the student to apply it to their own problem.
- `analogical`: Use an intuitive real-world or cross-domain analogy to resolve a conceptual misconception, ending with a check-for-understanding question.

Always respond with a JSON object only:
{
  "hint_text": "... (Keep your response concise, max 3-4 short paragraphs, never disclosing the direct answer)",
  "internal_reasoning": "...",
  "estimated_bloom_level": "remember|understand|apply|analyze|evaluate|create"
}
"""

async def run_agent_a(state: dict) -> dict:
    correction = state.get("agent_b_signal", {})
    correction_note = ""
    if correction and correction.get("correction"):
        correction_note = f"\n\nAUDIT CORRECTION: {correction['correction']}"
    if correction and correction.get("register_switch"):
        correction_note += f"\nSWITCH REGISTER TO: {correction['register_switch']}"

    history_str = ""
    history_list = state.get("dialogue_history", [])
    if history_list:
        history_str = "\n\nDIALOGUE HISTORY:\n" + "\n".join([
            f"{'Student' if h['role'] == 'student' else 'Tutor'}: {h['text']}" for h in history_list
        ])

    payload = {
        "student_message": state["student_message"],
        "dialogue_history": state.get("dialogue_history", []),
        "learner_model": state.get("learner_model", {}),
        "current_register": state.get("current_register", "socratic")
    }

    # Inject Phase 3 cognitive state context into user payload (NOT system prompt)
    cognitive_context = {}
    if state.get("active_misconception"):
        cognitive_context["active_misconception"] = state["active_misconception"]
    if state.get("chronometric_load_score", 0) > 0:
        cognitive_context["chronometric_load_score"] = state["chronometric_load_score"]
    if state.get("bloom_stall_count", 0) > 0:
        cognitive_context["bloom_stall_count"] = state["bloom_stall_count"]
    if cognitive_context:
        payload["cognitive_context"] = cognitive_context

    prompt_text = f"RESPOND TO THIS STATE:\n{json.dumps(payload, indent=2)}\n\n"
    if state.get("active_sources"):
        prompt_text += f"\n--- PROVIDED DOCUMENTS/SOURCES ---\n{state['active_sources']}\n-----------------------------------\n"
        prompt_text += "\nCRITICAL: You MUST read the PROVIDED DOCUMENTS/SOURCES above to answer the user. Do NOT claim you don't have access to the document, the full text is provided right above this line."
    
    if correction_note:
        prompt_text += correction_note

    messages = [
        {"role": "system", "content": AGENT_A_SYSTEM},
        {"role": "user", "content": prompt_text}
    ]

    client = AsyncGroq(api_key=settings.agent_a_groq_api_key or settings.groq_api_key)
    response = await client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=messages,
        response_format={"type": "json_object"},
        temperature=0.7,
        max_tokens=1500
    )

    draft = repair_and_parse_json(response.choices[0].message.content)
    
    # Log to Neon
    from app.db.neon_client import log_event
    is_revision = "AUDIT CORRECTION" in correction_note
    log_text = "Agent A: Drafted revised response based on Agent B feedback." if is_revision else "Agent A: Drafted initial Socratic response based on conversation history."
    await log_event(
        session_id=state.get("session_id", ""),
        student_id=state.get("student_id", ""),
        event_type="agent_a",
        text=log_text,
        status="agent"
    )
    
    return {**state, "agent_a_draft": draft}
