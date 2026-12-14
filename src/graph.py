import os
from typing import Any, Literal
from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from src.analytics import compute_batch_stats, confidence_for_count
from src.schemas import Insight, MarketBrief, Recommendations, RunNotes
from src.state import ScoutState
from src.tools import _infer_country_code, deduplicate_postings, fetch_job_postings

MIN_TARGET_POSTINGS = 15
BATCH_SIZE = 200


def _get_llm() -> ChatGoogleGenerativeAI | None:
    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    return ChatGoogleGenerativeAI(model=model, api_key=api_key)


def intake_and_assess(state: ScoutState) -> dict[str, Any]:
    raw = (state.get("raw_request") or "").strip()
    role = state.get("role")
    location = state.get("location")

    if not role or not location:
        parts = [p.strip() for p in raw.split(",", 1)]
        if len(parts) == 2:
            role = role or parts[0]
            location = location or parts[1]
        elif raw and not role:
            role = raw

    generic_roles = {"engineer", "developer", "analyst", "manager", "consultant", "specialist"}
    broad_locations = {"texas", "california", "usa", "us", "india", "uk", "europe", "remote"}

    role_clean = (role or "").strip().lower()
    loc_clean = (location or "").strip().lower()

    ambiguous = (
        not role_clean
        or not loc_clean
        or role_clean in generic_roles
        or loc_clean in broad_locations
    )

    questions: list[str] = []
    if ambiguous:
        if not role_clean or role_clean in generic_roles:
            questions.append("Which specific role or specialization are you hiring for (e.g., Backend Engineer, Data Analyst)?")
        if not loc_clean or loc_clean in broad_locations:
            questions.append("Which city or metro area should we focus on, or should we include remote roles?")
        questions.append("Do you have a preferred seniority level or salary period (annual vs. hourly)?")

    return {
        "role": role,
        "location": location,
        "country_code": state.get("country_code") or _infer_country_code(location or ""),
        "is_clear": not ambiguous,
        "clarifying_questions": questions[:3],
        "clarification_answers": state.get("clarification_answers") or {},
        "retry_count": state.get("retry_count") or 0,
        "raw_postings": state.get("raw_postings") or [],
        "batch_analyses": [],
    }


def clarify_user(state: ScoutState) -> dict[str, Any]:
    questions = state.get("clarifying_questions") or [
        "Which specific role or domain are you hiring for?",
        "Which city or location should we target?",
    ]
    answers = interrupt({"questions": questions})

    qa_dict: dict[str, str]
    if isinstance(answers, dict):
        qa_dict = {str(k): str(v) for k, v in answers.items()}
    else:
        qa_dict = {"clarification": str(answers)}

    role = state.get("role")
    location = state.get("location")
    seniority = state.get("seniority")
    work_mode = state.get("work_mode")

    for val in qa_dict.values():
        v_low = val.lower().strip()
        if any(w in v_low for w in ["senior", "junior", "mid", "lead", "intern"]):
            seniority = val
        if "remote" in v_low:
            work_mode = "remote"
        # Simple heuristic: if user gives "Role, City" in answer
        if "," in val and len(val) < 80:
            left, right = [x.strip() for x in val.split(",", 1)]
            if left:
                role = left
            if right:
                location = right
        elif not role or (role or "").lower() in {"engineer", "developer", "analyst", "manager"}:
            if len(val.split()) <= 4 and not any(c in v_low for c in ["austin", "dallas", "houston", "texas"]):
                role = val
        elif not location or (location or "").lower() in {"texas", "california", "india", "us"}:
            if len(val.split()) <= 4:
                location = val

    merged_qa = {**state.get("clarification_answers", {}), **qa_dict}
    return {
        "role": role,
        "location": location,
        "country_code": _infer_country_code(location or ""),
        "seniority": seniority,
        "work_mode": work_mode,
        "clarification_answers": merged_qa,
        "is_clear": True,
    }


def route_after_intake(state: ScoutState) -> Literal["clarify_user", "plan_search"]:
    return "plan_search" if state.get("is_clear") else "clarify_user"


def plan_search(state: ScoutState) -> dict[str, Any]:
    role = (state.get("role") or "Software Engineer").strip()
    location = (state.get("location") or "").strip()
    retry = state.get("retry_count", 0)

    if retry == 0:
        queries = [role]
        loc_query = location
    elif retry == 1:
        queries = [role, f"{role.split()[-1]} specialist"]
        loc_query = location
    else:
        queries = [role, role.split()[-1]]
        loc_query = ""  # Broaden location if still sparse

    plan = {
        "queries": queries,
        "location": loc_query,
        "country_code": state.get("country_code") or _infer_country_code(location),
        "target_postings": MIN_TARGET_POSTINGS,
        "retry_attempt": retry,
    }
    return {"search_plan": plan}


def fetch_and_dedupe(state: ScoutState) -> dict[str, Any]:
    plan = state.get("search_plan") or {}
    queries = plan.get("queries") or [state.get("role") or "Data Analyst"]
    loc = plan.get("location") or ""
    cc = plan.get("country_code") or "us"

    collected = list(state.get("raw_postings") or [])
    warnings: list[str] = []

    for q in queries:
        res = fetch_job_postings.invoke(
            {
                "query": q,
                "location": loc,
                "country_code": cc,
                "page": 1,
                "results_per_page": 50,
            }
        )
        if not res.get("ok"):
            warnings.append(res.get("error", "Unknown fetch warning"))
        else:
            collected.extend(res.get("postings", []))

    deduped = deduplicate_postings(collected)
    return {
        "raw_postings": deduped,
        "fetch_warnings": warnings,
    }


def route_after_fetch(state: ScoutState) -> Literal["plan_search", "analyze_batches"]:
    postings = state.get("raw_postings") or []
    retry = state.get("retry_count", 0)
    if len(postings) < MIN_TARGET_POSTINGS and retry < 2:
        return "plan_search"
    return "analyze_batches"


def increment_retry_or_analyze(state: ScoutState) -> dict[str, Any]:
    return {"retry_count": state.get("retry_count", 0) + 1}


def analyze_batches(state: ScoutState) -> dict[str, Any]:
    postings = state.get("raw_postings") or []
    if not postings:
        return {
            "batch_analyses": [
                {
                    "batch_index": 0,
                    "postings_count": 0,
                    "top_employers": [],
                    "top_skills": [],
                    "salary_disclosure_share": 0.0,
                    "annualized_median": None,
                    "annualized_p25": None,
                    "annualized_p75": None,
                }
            ]
        }

    analyses: list[dict[str, Any]] = []
    for idx in range(0, len(postings), BATCH_SIZE):
        chunk = postings[idx : idx + BATCH_SIZE]
        stats = compute_batch_stats(chunk)
        stats["batch_index"] = idx // BATCH_SIZE
        analyses.append(stats)

    return {"batch_analyses": analyses}


def synthesize_brief(state: ScoutState) -> dict[str, Any]:
    postings = state.get("raw_postings") or []
    total_count = len(postings)
    role = state.get("role") or "Target Role"
    location = state.get("location") or "Target Market"
    retries_used = state.get("retry_count", 0)
    qa = state.get("clarification_answers") or {}
    warnings = list(state.get("fetch_warnings") or [])

    combined_stats = compute_batch_stats(postings) if postings else {
        "postings_count": 0,
        "top_employers": [],
        "top_skills": [],
        "salary_disclosure_share": 0.0,
        "annualized_median": None,
        "annualized_p25": None,
        "annualized_p75": None,
    }

    conf, conf_reason = confidence_for_count(total_count)

    top_skills_list = [item["skill"] for item in combined_stats["top_skills"][:5]] or [
        "Role-specific domain skills",
        "Communication",
        "Problem solving",
    ]
    top_emp_text = (
        ", ".join(f"{e['name']} ({e['count']})" for e in combined_stats["top_employers"][:3])
        or "None identified"
    )

    if combined_stats["annualized_median"] is not None:
        med = combined_stats["annualized_median"]
        p25 = combined_stats["annualized_p25"]
        p75 = combined_stats["annualized_p75"]
        if p25 is not None and p75 is not None:
            salary_band = f"~{med:,.0f}/yr annualized (middle 50%: {p25:,.0f} - {p75:,.0f}/yr; {combined_stats['salary_disclosure_share']}% disclose pay)"
        else:
            salary_band = f"~{med:,.0f}/yr annualized ({combined_stats['salary_disclosure_share']}% disclose pay)"
    else:
        salary_band = "Pay rarely disclosed in returned postings; benchmark directly with target candidates"
        warnings.append("No usable salary figures returned in postings.")

    if total_count >= 25:
        outlook: Literal["Favourable", "Competitive", "Hard to fill"] = "Competitive"
        outlook_reason = "Active hiring volume means multiple employers are competing for qualified candidates."
    elif total_count >= 8:
        outlook = "Competitive"
        outlook_reason = "Moderate listing count requires a clear role scope and competitive compensation."
    else:
        outlook = "Hard to fill"
        outlook_reason = "Low active posting volume in this search scope suggests narrower supply or niche demand."

    default_brief = MarketBrief(
        summary=(
            f"We found {total_count} deduplicated job postings for {role} in {location}. "
            f"Pay disclosure sits at {combined_stats['salary_disclosure_share']}% across active listings. "
            f"Top visible employers include {top_emp_text}."
        ),
        insights=[
            Insight(
                topic="demand",
                finding=f"{total_count} deduplicated postings found; top employers: {top_emp_text}.",
                confidence=conf,  # type: ignore[arg-type]
                postings_count=total_count,
                justification=conf_reason,
            ),
            Insight(
                topic="compensation",
                finding=salary_band,
                confidence=conf,  # type: ignore[arg-type]
                postings_count=total_count,
                justification="Salaries normalized to annualized equivalents where numeric values existed.",
            ),
            Insight(
                topic="skills",
                finding="Most frequently mentioned skills: " + ", ".join(top_skills_list) + ".",
                confidence=conf,  # type: ignore[arg-type]
                postings_count=total_count,
                justification="Counted at most once per posting with common spelling aliases merged.",
            ),
        ],
        recommendations=Recommendations(
            suggested_job_title=f"{state.get('seniority') + ' ' if state.get('seniority') else ''}{role}".strip(),
            salary_band=salary_band,
            top_skills_to_lead_with=top_skills_list,
        ),
        hiring_outlook=outlook,
        outlook_reason=outlook_reason,
        run_notes=RunNotes(
            questions_and_answers=qa,
            postings_fetched=total_count,
            postings_analysed=total_count,
            retries_used=retries_used,
            assumptions_and_warnings=warnings,
        ),
    )

    llm = _get_llm()
    if llm is not None and total_count > 0:
        try:
            structured_llm = llm.with_structured_output(MarketBrief)
            prompt = (
                "Refine the summary and outlook_reason so they are crisp, client-ready for a CSM, "
                "and strictly faithful to these computed statistics. Do not invent numbers.\n\n"
                f"Role: {role}\nLocation: {location}\nStats: {combined_stats}\n"
                f"Draft JSON: {default_brief.model_dump_json()}"
            )
            refined = structured_llm.invoke([HumanMessage(content=prompt)])
            if isinstance(refined, MarketBrief):
                refined.run_notes = default_brief.run_notes
                default_brief = refined
        except Exception as exc:
            warnings.append(f"LLM polish fell back to deterministic brief: {exc}")
            default_brief.run_notes.assumptions_and_warnings = warnings

    from src.formatter import render_markdown_brief

    return {
        "market_brief": default_brief.model_dump(),
        "markdown_brief": render_markdown_brief(default_brief),
    }


def build_scout_graph():
    builder = StateGraph(ScoutState)

    builder.add_node("intake_and_assess", intake_and_assess)
    builder.add_node("clarify_user", clarify_user)
    builder.add_node("plan_search", plan_search)
    builder.add_node("fetch_and_dedupe", fetch_and_dedupe)
    builder.add_node("increment_retry", increment_retry_or_analyze)
    builder.add_node("analyze_batches", analyze_batches)
    builder.add_node("synthesize_brief", synthesize_brief)

    builder.add_edge(START, "intake_and_assess")
    builder.add_conditional_edges(
        "intake_and_assess",
        route_after_intake,
        {"clarify_user": "clarify_user", "plan_search": "plan_search"},
    )
    builder.add_edge("clarify_user", "plan_search")
    builder.add_edge("plan_search", "fetch_and_dedupe")
    builder.add_conditional_edges(
        "fetch_and_dedupe",
        route_after_fetch,
        {"plan_search": "increment_retry", "analyze_batches": "analyze_batches"},
    )
    builder.add_edge("increment_retry", "plan_search")
    builder.add_edge("analyze_batches", "synthesize_brief")
    builder.add_edge("synthesize_brief", END)

    checkpointer = InMemorySaver()
    return builder.compile(checkpointer=checkpointer)