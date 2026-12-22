"""LangGraph StateGraph Programming Tutor Agent with 3-Layer Memory, RAG & Tool Calling.

Workflow:
1. identify_context   -> Detect language, topic, and pedagogical intent
2. load_memory        -> Retrieve short-term, episodic, and semantic memories (student + language isolated)
3. load_rag_resources -> Retrieve filtered ChromaDB learning materials
4. reason_and_act     -> Run Gemini/LLM with bound tools (preserving thought signatures), bounded retries & fallback
5. persist_memory     -> Save meaningful episodic events, update semantic beliefs, compute next recommendation
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Optional, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from backend.ai.llm import (
    LLMInvocationError,
    extract_text_content,
    invoke_with_retry_and_fallback,
)
from backend.ai.memory import (
    get_short_term_memory,
    retrieve_relevant_memories,
    save_learning_event,
    update_semantic_memory,
)
from backend.ai.rag import retrieve_learning_material
from backend.ai.tools import build_tutor_tools
from backend.config import settings
from backend.models import Student
from backend.services.analytics_service import recommend_next_topic_data, refresh_recommendations

logger = logging.getLogger("codementor.agent")

LANGUAGE_ALIASES = {
    "python": "python",
    "py": "python",
    "java": "java",
    "c++": "cpp",
    "cpp": "cpp",
    "javascript": "javascript",
    "js": "javascript",
    "node": "javascript",
}

TOPIC_KEYWORDS: dict[str, list[str]] = {
    "variables-data-types": ["variable", "data type", "int", "float", "boolean", "casting", "const", "let", "var"],
    "operators": ["operator", "modulo", "coercion", "equality", "===", "bitwise", "precedence"],
    "conditionals": ["if ", "else", "elif", "switch", "conditional", "branch", "ternary"],
    "loops": ["loop", "nested loop", "for ", "while", "do-while", "range(", "break", "continue", "iteration"],
    "functions": ["function", "def ", "return", "parameter", "argument", "recursion", "recursive", "scope", "closure", "arrow"],
    "methods": ["method", "overload", "static", "signature"],
    "lists-arrays": ["list", "array", "slice", "comprehension", "2d list", "append"],
    "arrays": ["array", "arraylist", "map(", "filter(", "reduce("],
    "vectors-arrays": ["vector", "push_back", "std::array"],
    "strings": ["string", "f-string", "substring", "palindrome", "char array", "null terminator", "stringbuilder"],
    "dictionaries": ["dict", "dictionary", "hash map", "key-value", "get("],
    "collections": ["collection", "hashmap", "arraylist", "hashset", "generics"],
    "objects": ["object", "json", "destructuring", "spread", "prototype"],
    "pointers": ["pointer", "dereference", "address", "malloc", "&x", "*p"],
    "pointers-memory": ["pointer", "smart pointer", "unique_ptr", "raii", "reference"],
    "structs": ["struct", "typedef"],
    "dynamic-memory": ["malloc", "calloc", "realloc", "free", "memory leak"],
    "oop": ["class", "object", "oop", "inheritance", "polymorphism", "encapsulation", "constructor", "interface"],
    "stl": ["stl", "unordered_map", "priority_queue", "std::sort"],
    "async-js": ["async", "await", "promise", "event loop", "callback"],
    "file-handling": ["file", "open(", "fopen", "csv", "read file", "write file"],
    "file-io": ["bufferedreader", "files api", "file io"],
    "exception-handling": ["exception", "try", "except", "catch", "finally", "throw", "raise"],
    "error-handling": ["error", "try/catch", "finally"],
    "dsa": ["stack", "queue", "binary search", "sort", "big-o", "algorithm", "linked list", "tree", "graph", "complexity"],
}

STRUGGLE_PATTERNS = [
    r"\bstruggl(?:e|ed|ing)\b",
    r"\bconfus(?:ed|ing)\b",
    r"\bdon'?t understand\b",
    r"\bhard for me\b",
    r"\bstuck\b",
    r"\bkeep getting (?:it )?wrong\b",
    r"\bdon'?t get\b",
    r"\btrouble with\b",
]
PREFERENCE_PATTERNS = [
    (r"\bsimple\b|\bbeginner\b|\beasy to understand\b|\belia?5\b", "simple", "Student prefers simple, beginner-friendly explanations."),
    (r"\bconcise\b|\bshort\b|\bbrief\b", "concise", "Student prefers concise, direct explanations."),
    (r"\bstep[- ]by[- ]step\b|\bline[- ]by[- ]line\b", "step_by_step", "Student prefers step-by-step and line-by-line explanations."),
]


def detect_language_topic_intent(message: str, selected_lang: str, selected_topic: Optional[str]) -> tuple[str, Optional[str], str]:
    msg = message.lower()

    lang = (selected_lang or "python").lower().strip()
    if re.search(r"\b(?:switch|move|learn|in)\s+java\b", msg) and "javascript" not in msg:
        lang = "java"
    elif re.search(r"\b(?:switch|move|learn|in)\s+python\b", msg):
        lang = "python"
    elif re.search(r"\b(?:switch|move|learn|in)\s+c\+\+\b|\bcpp\b", msg):
        lang = "cpp"
    elif re.search(r"\b(?:switch|move|learn|in)\s+javascript\b|\bjs\b", msg):
        lang = "javascript"
    elif re.search(r"\b(?:switch|move|learn|in)\s+c\b", msg):
        lang = "c"

    topic = selected_topic.lower().strip() if selected_topic else None
    for t_slug, kws in TOPIC_KEYWORDS.items():
        if any(kw in msg for kw in kws):
            if topic is None or t_slug == topic or (t_slug == "loops" and "nested" in msg):
                topic = t_slug
                break

    if any(w in msg for w in ["debug", "error", "traceback", "why doesn't", "fix my code", "bug", "crash", "exception"]):
        intent = "debugging"
    elif any(w in msg for w in ["quiz", "test me", "mcq"]):
        intent = "quiz"
    elif any(w in msg for w in ["exercise", "practice", "problem", "challenge", "give me a task"]):
        intent = "practice"
    elif any(w in msg for w in ["evaluate", "check my code", "review my solution", "is this right"]):
        intent = "evaluation"
    elif any(w in msg for w in ["remember", "my weak", "my progress", "what should i learn", "recommend"]):
        intent = "memory_check"
    else:
        intent = "explanation"

    return lang, topic, intent


def _extract_percentage(text: str) -> Optional[float]:
    m = re.search(r"(\d{1,3})\s*%", text)
    if m:
        val = float(m.group(1))
        if 0 <= val <= 100:
            return val
    m2 = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})", text)
    if m2 and int(m2.group(2)) > 0:
        return round((int(m2.group(1)) / int(m2.group(2))) * 100.0, 1)
    return None


class TutorState(TypedDict, total=False):
    message: str
    language_slug: str
    topic_slug: Optional[str]
    intent: str
    short_term: dict[str, Any]
    memories: dict[str, Any]
    rag_resources: list[dict[str, Any]]
    tools_used: list[str]
    reply: str
    llm_configured: bool
    llm_model_used: Optional[str]
    llm_error_category: Optional[str]
    used_fallback: bool
    saved_events: list[str]
    memory_updates: list[str]
    recommended_next: dict[str, Any]
    suggested_followups: list[str]


def _build_system_prompt(student: Student, state: TutorState) -> str:
    mem = state.get("memories") or {}
    sem_lines = "\n".join(
        f"- [{m.get('status')}] {m.get('statement')} (mastery={m.get('mastery_score')}%, confidence={m.get('confidence')})"
        for m in (mem.get("semantic") or [])
    ) or "- No prior semantic profile for this language yet."
    ep_lines = "\n".join(
        f"- ({e.get('event_type')}) {e.get('summary')}"
        for e in (mem.get("episodic") or [])
    ) or "- No prior episodic events for this language yet."
    rag_lines = "\n\n".join(
        f"### Source: {r.get('title')} ({r.get('source_file')})\n{r.get('content')}"
        for r in (state.get("rag_resources") or [])
    ) or "No matching reference chunk found."

    return f"""You are **CodeMentor AI**, an intelligent, encouraging programming tutor with persistent long-term memory.

### Current Student Profile
- Name: {student.full_name}
- Skill level: {student.skill_level}
- Preferred explanation style: {student.explanation_style}
- Active language: {state.get('language_slug')}
- Active topic: {state.get('topic_slug') or 'general'}
- Detected intent: {state.get('intent')}

### Already-Loaded Long-Term Semantic Memory (STRICTLY for {state.get('language_slug')})
{sem_lines}

### Already-Loaded Recent Episodic Memory (STRICTLY for {state.get('language_slug')})
{ep_lines}

### Already-Loaded Knowledge Base Material (PRIORITIZE THIS)
{rag_lines}

### Teaching Approach
1. Introduce the concept briefly and connect it to the student's prior progress when relevant.
2. Explain in {student.explanation_style} language tailored to a {student.skill_level} learner.
3. Show a clean, practical code example and explain it line by line when helpful.
4. For coding exercises: give **progressive hints** BEFORE revealing full solutions.
5. For debugging/errors: explain what went wrong, WHY it happened, and how to fix it conceptually.
6. End with a concrete next step or small practice prompt.
7. **Tool Efficiency:** Memory and knowledge base material for the active language/topic are ALREADY preloaded above — do NOT call `get_student_memory` or `retrieve_learning_material` redundantly unless you need a different topic. Call `generate_quiz` when the student asks for a quiz, `get_weak_topics` / `get_learning_history` for broader history, `save_learning_event` / `update_semantic_memory` for notable new evidence, and `recommend_next_topic` when asked what to learn next.
"""


def _build_grounded_fallback_reply(
    state: TutorState,
    rec: dict[str, Any],
    header: str,
) -> str:
    sem_list = (state.get("memories") or {}).get("semantic") or []
    ep_list = (state.get("memories") or {}).get("episodic") or []
    rag_list = state.get("rag_resources") or []

    mem_summary = "\n".join(f"- {m['statement']}" for m in sem_list[:3]) or "- No stored semantic profile for this language yet."
    ep_summary = "\n".join(f"- {e['summary']}" for e in ep_list[:3]) or "- No prior events for this language yet."
    rag_excerpt = rag_list[0]["content"][:650] if rag_list else "No matching lesson chunk found for this topic."

    return (
        f"{header}\n\n"
        f"**Here is what I retrieved from your saved memory and knowledge base for `{state['language_slug']}` / `{state.get('topic_slug') or 'general'}`:**\n\n"
        f"{rag_excerpt}\n\n"
        f"**Your Learning Memory:**\n{mem_summary}\n\n"
        f"**Recent Events:**\n{ep_summary}\n\n"
        f"**Recommended Next Step:** {rec.get('title')} — {rec.get('reason')}"
    )


def run_tutor_agent(
    db: Session,
    student: Student,
    message: str,
    language_slug: str,
    topic_slug: Optional[str] = None,
    session_id: Optional[int] = None,
) -> TutorState:
    """Execute the full LangGraph tutor workflow for one student turn."""
    t_total = time.perf_counter()
    deadline_ts = time.monotonic() + settings.agent_max_wall_time_sec

    # Code execution is intentionally skipped in this project (no Judge0/Docker tool calls).
    tools = build_tutor_tools(
        db,
        student.id,
        student.skill_level,
        session_id=session_id,
        include_code_execution=False,
    )
    tool_map = {t.name: t for t in tools}

    def identify_context(state: TutorState) -> TutorState:
        t0 = time.perf_counter()
        lang, topic, intent = detect_language_topic_intent(
            state["message"], state.get("language_slug", "python"), state.get("topic_slug")
        )
        logger.info(
            "agent.identify_context lang=%s topic=%s intent=%s elapsed_ms=%.1f",
            lang,
            topic,
            intent,
            (time.perf_counter() - t0) * 1000.0,
        )
        return {
            "language_slug": lang,
            "topic_slug": topic,
            "intent": intent,
            "tools_used": [],
            "saved_events": [],
            "memory_updates": [],
            "used_fallback": False,
            "llm_error_category": None,
        }

    def load_memory(state: TutorState) -> TutorState:
        t0 = time.perf_counter()
        try:
            st_mem = get_short_term_memory(db, student.id, session_id, limit=6)
        except Exception as exc:
            logger.warning("agent.load_memory short_term failed: %s", exc)
            st_mem = {"session_id": session_id, "recent_messages": []}
        try:
            lt_mem = retrieve_relevant_memories(
                db,
                student.id,
                query=state["message"],
                language_slug=state["language_slug"],
                topic_slug=state.get("topic_slug"),
                limit=5,
            )
        except Exception as exc:
            logger.warning("agent.load_memory long_term failed: %s", exc)
            lt_mem = {"semantic": [], "episodic": [], "vector_matches": []}

        used = list(state.get("tools_used") or [])
        used.extend(["get_student_memory", "get_weak_topics"])
        logger.info(
            "agent.load_memory st_msgs=%d sem=%d ep=%d elapsed_ms=%.1f",
            len(st_mem.get("recent_messages") or []),
            len(lt_mem.get("semantic") or []),
            len(lt_mem.get("episodic") or []),
            (time.perf_counter() - t0) * 1000.0,
        )
        return {"short_term": st_mem, "memories": lt_mem, "tools_used": used}

    def load_rag_resources(state: TutorState) -> TutorState:
        t0 = time.perf_counter()
        docs = retrieve_learning_material(
            query=state["message"],
            language_slug=state["language_slug"],
            topic_slug=state.get("topic_slug"),
            n_results=3,
        )
        used = list(state.get("tools_used") or [])
        used.append("retrieve_learning_material")
        logger.info(
            "agent.load_rag_resources docs=%d elapsed_ms=%.1f",
            len(docs),
            (time.perf_counter() - t0) * 1000.0,
        )
        return {"rag_resources": docs, "tools_used": used}

    def reason_and_act(state: TutorState) -> TutorState:
        used = list(state.get("tools_used") or [])
        llm_cfg = settings.resolve_llm_config()

        if not llm_cfg["configured"]:
            rec = recommend_next_topic_data(db, student.id, state["language_slug"])
            used.append("recommend_next_topic")
            header = (
                "> **LLM API Not Configured**: Add `GEMINI_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`, "
                "or `LLM_BASE_URL` to your `.env` file to enable live conversational AI tutoring with tool calling."
            )
            return {
                "reply": _build_grounded_fallback_reply(state, rec, header),
                "llm_configured": False,
                "llm_model_used": None,
                "used_fallback": True,
                "tools_used": used,
                "recommended_next": rec,
            }

        # Build conversation history cleanly; skip prior raw error bubbles so history stays clean
        messages: list[BaseMessage] = [SystemMessage(content=_build_system_prompt(student, state))]
        for turn in (state.get("short_term") or {}).get("recent_messages", [])[-6:]:
            content = (turn.get("content") or "").strip()
            if not content:
                continue
            if turn["role"] == "user":
                messages.append(HumanMessage(content=content))
            elif turn["role"] == "assistant" and not content.startswith(("> **LLM Request Error**", "> **Temporary AI Fallback")):
                messages.append(AIMessage(content=content))
        messages.append(HumanMessage(content=state["message"]))

        final_text = ""
        model_used: Optional[str] = None
        err_category: Optional[str] = None
        used_fallback = False
        seen_calls: set[tuple[str, str]] = set()
        max_tool_rounds = 3

        try:
            for round_idx in range(1, max_tool_rounds + 1):
                ai_msg, meta = invoke_with_retry_and_fallback(
                    messages=messages,
                    tools=tools,
                    deadline_ts=deadline_ts,
                )
                model_used = meta.get("model")
                # IMPORTANT: Append the ORIGINAL untouched AIMessage so Gemini 3.x
                # thought_signature / additional_kwargs metadata is fully preserved!
                messages.append(ai_msg)

                tool_calls = getattr(ai_msg, "tool_calls", None) or []
                if not tool_calls:
                    final_text = extract_text_content(ai_msg.content)
                    logger.info(
                        "agent.reason_and_act final round=%d model=%s chars=%d",
                        round_idx,
                        model_used,
                        len(final_text),
                    )
                    break

                logger.info(
                    "agent.reason_and_act round=%d tool_calls=%s",
                    round_idx,
                    [tc.get("name") for tc in tool_calls],
                )
                any_new_call = False
                for tc in tool_calls:
                    t_name = tc.get("name", "")
                    t_args = tc.get("args", {}) or {}
                    t_id = tc.get("id") or t_name
                    sig = (t_name, json.dumps(t_args, sort_keys=True, default=str))

                    if sig in seen_calls:
                        out = json.dumps({"note": f"Already called {t_name} with identical arguments this turn. Use the previous result and answer the student now."})
                    elif t_name in tool_map:
                        seen_calls.add(sig)
                        any_new_call = True
                        used.append(t_name)
                        t_tool = time.perf_counter()
                        try:
                            out = tool_map[t_name].invoke(t_args)
                            logger.info(
                                "agent.tool OK name=%s elapsed_ms=%.1f",
                                t_name,
                                (time.perf_counter() - t_tool) * 1000.0,
                            )
                        except Exception as exc:
                            logger.warning("agent.tool FAIL name=%s err=%s", t_name, exc)
                            out = json.dumps({"error": str(exc)})
                    else:
                        out = json.dumps({"error": f"Unknown tool {t_name}"})

                    messages.append(ToolMessage(content=str(out), tool_call_id=t_id))

                # If we hit the final round or every call was a duplicate, request a clean text answer without tools
                if round_idx == max_tool_rounds or not any_new_call:
                    try:
                        final_msg, meta_f = invoke_with_retry_and_fallback(
                            messages=messages,
                            tools=None,
                            deadline_ts=deadline_ts,
                        )
                        model_used = meta_f.get("model") or model_used
                        final_text = extract_text_content(final_msg.content)
                    except LLMInvocationError:
                        final_text = extract_text_content(ai_msg.content)
                    break

            if not final_text:
                final_text = "I gathered your learning context and updated your memory. What would you like to practice next?"
        except LLMInvocationError as exc:
            err_category = exc.category
            used_fallback = True
            rec = recommend_next_topic_data(db, student.id, state["language_slug"])
            header = f"> **Temporary AI Fallback ({exc.category})**: {exc.user_message}"
            final_text = _build_grounded_fallback_reply(state, rec, header)
            logger.warning(
                "agent.reason_and_act fallback category=%s model=%s detail=%s",
                exc.category,
                exc.model,
                exc.detail[:200],
            )
        except Exception as exc:
            err_category = "unknown"
            used_fallback = True
            rec = recommend_next_topic_data(db, student.id, state["language_slug"])
            header = f"> **Unexpected Tutor Error**: {type(exc).__name__}. Showing a grounded knowledge-base response instead."
            final_text = _build_grounded_fallback_reply(state, rec, header)
            logger.exception("agent.reason_and_act unexpected error")

        rec = recommend_next_topic_data(db, student.id, state["language_slug"])
        return {
            "reply": final_text,
            "llm_configured": True,
            "llm_model_used": model_used,
            "llm_error_category": err_category,
            "used_fallback": used_fallback,
            "tools_used": list(dict.fromkeys(used)),
            "recommended_next": rec,
        }

    def persist_memory(state: TutorState) -> TutorState:
        t0 = time.perf_counter()
        msg = state["message"]
        msg_l = msg.lower()
        lang = state["language_slug"]
        topic = state.get("topic_slug") or "general"
        saved_events = list(state.get("saved_events") or [])
        mem_updates = list(state.get("memory_updates") or [])
        used = list(state.get("tools_used") or [])

        try:
            if any(re.search(p, msg_l) for p in STRUGGLE_PATTERNS):
                ev, created = save_learning_event(
                    db=db,
                    student_id=student.id,
                    event_type="struggle",
                    summary=f"Student reported struggling with {lang} {topic.replace('-', ' ')}: {msg[:120]}",
                    language_slug=lang,
                    topic_slug=topic,
                    session_id=session_id,
                    evidence_score=35.0,
                    importance=0.85,
                )
                if created:
                    saved_events.append(ev.summary)
                    used.append("save_learning_event")
                sem = update_semantic_memory(
                    db=db,
                    student_id=student.id,
                    language_slug=lang,
                    topic_slug=topic,
                    signal="struggle",
                    observed_score=35.0,
                    reason="Student explicitly reported difficulty during tutoring chat",
                )
                mem_updates.append(sem.statement)
                used.append("update_semantic_memory")

            elif pct := _extract_percentage(msg_l):
                ev, created = save_learning_event(
                    db=db,
                    student_id=student.id,
                    event_type="quiz_score",
                    summary=f"Self-reported score {pct:.0f}% on {lang} {topic.replace('-', ' ')}.",
                    language_slug=lang,
                    topic_slug=topic,
                    session_id=session_id,
                    evidence_score=pct,
                    importance=0.75,
                )
                if created:
                    saved_events.append(ev.summary)
                    used.append("save_learning_event")
                sem = update_semantic_memory(
                    db=db,
                    student_id=student.id,
                    language_slug=lang,
                    topic_slug=topic,
                    observed_score=pct,
                    reason=f"Student reported score {pct:.0f}%",
                )
                mem_updates.append(sem.statement)
                used.append("update_semantic_memory")

            elif any(k in msg_l for k in ["explain", "what is", "how does", "don't know", "example of"]):
                ev, created = save_learning_event(
                    db=db,
                    student_id=student.id,
                    event_type="explanation_request",
                    summary=f"Requested explanation about {lang} {topic.replace('-', ' ')}.",
                    language_slug=lang,
                    topic_slug=topic,
                    session_id=session_id,
                    importance=0.55,
                )
                if created:
                    saved_events.append(ev.summary)
                    used.append("save_learning_event")

            for pat, pref_key, stmt in PREFERENCE_PATTERNS:
                if re.search(pat, msg_l) and any(w in msg_l for w in ["prefer", "explain", "keep it", "teach me", "like"]):
                    sem = update_semantic_memory(
                        db=db,
                        student_id=student.id,
                        language_slug=lang,
                        topic_slug=pref_key,
                        signal="preference",
                        statement=stmt,
                        reason="Student stated explanation preference",
                    )
                    mem_updates.append(sem.statement)
                    used.append("update_semantic_memory")
                    break

            refresh_recommendations(db, student.id, focus_language=lang)
        except Exception as exc:
            logger.warning("agent.persist_memory error (non-fatal): %s", exc)
            db.rollback()

        rec = recommend_next_topic_data(db, student.id, lang)
        pretty_topic = (state.get("topic_slug") or "this topic").replace("-", " ")
        followups = [
            f"Give me a beginner {lang} exercise on {pretty_topic} with a hint first.",
            f"Explain the most common mistake in {lang} {pretty_topic}.",
            f"Quiz me on {lang} {pretty_topic}.",
            "What should I learn next based on my memory?",
        ]
        logger.info(
            "agent.persist_memory events=%d updates=%d elapsed_ms=%.1f",
            len(saved_events),
            len(mem_updates),
            (time.perf_counter() - t0) * 1000.0,
        )
        return {
            "saved_events": saved_events,
            "memory_updates": mem_updates,
            "recommended_next": rec,
            "tools_used": list(dict.fromkeys(used)),
            "suggested_followups": followups,
        }

    graph = StateGraph(TutorState)
    graph.add_node("identify_context", identify_context)
    graph.add_node("load_memory", load_memory)
    graph.add_node("load_rag_resources", load_rag_resources)
    graph.add_node("reason_and_act", reason_and_act)
    graph.add_node("persist_memory", persist_memory)

    graph.add_edge(START, "identify_context")
    graph.add_edge("identify_context", "load_memory")
    graph.add_edge("load_memory", "load_rag_resources")
    graph.add_edge("load_rag_resources", "reason_and_act")
    graph.add_edge("reason_and_act", "persist_memory")
    graph.add_edge("persist_memory", END)

    app_graph = graph.compile()
    result = app_graph.invoke(
        {
            "message": message,
            "language_slug": language_slug,
            "topic_slug": topic_slug,
        }
    )
    logger.info(
        "agent.total elapsed_ms=%.1f model=%s fallback=%s tools=%s",
        (time.perf_counter() - t_total) * 1000.0,
        result.get("llm_model_used"),
        result.get("used_fallback"),
        result.get("tools_used"),
    )
    return result
