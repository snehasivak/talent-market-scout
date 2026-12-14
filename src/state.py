import operator
from typing import Annotated, Any, TypedDict


class ScoutState(TypedDict):
    raw_request: str
    role: str | None
    location: str | None
    country_code: str
    seniority: str | None
    work_mode: str | None
    currency: str | None

    is_clear: bool
    clarifying_questions: list[str]
    clarification_answers: dict[str, str]

    search_plan: dict[str, Any]
    retry_count: int
    raw_postings: list[dict[str, Any]]
    fetch_warnings: Annotated[list[str], operator.add]

    batch_analyses: Annotated[list[dict[str, Any]], operator.add]
    market_brief: dict[str, Any] | None
    markdown_brief: str | None