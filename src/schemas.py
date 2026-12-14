from typing import Literal
from pydantic import BaseModel, Field

ConfidenceTag = Literal["High", "Medium", "Low"]
HiringOutlook = Literal["Favourable", "Competitive", "Hard to fill"]


class Insight(BaseModel):
    topic: Literal["demand", "compensation", "skills", "competition"]
    finding: str = Field(..., description="Specific finding grounded in fetched postings")
    confidence: ConfidenceTag
    postings_count: int = Field(..., ge=0)
    justification: str = Field(..., description="Why this confidence rating applies")


class Recommendations(BaseModel):
    suggested_job_title: str
    salary_band: str = Field(..., description="Normalized range, currency, and period (e.g., annual)")
    top_skills_to_lead_with: list[str] = Field(..., min_length=1, max_length=8)


class RunNotes(BaseModel):
    questions_and_answers: dict[str, str] = Field(default_factory=dict)
    postings_fetched: int = Field(..., ge=0)
    postings_analysed: int = Field(..., ge=0)
    retries_used: int = Field(..., ge=0, le=2)
    assumptions_and_warnings: list[str] = Field(default_factory=list)


class MarketBrief(BaseModel):
    summary: str = Field(..., description="2-3 sentences summarizing the market for role and location")
    insights: list[Insight] = Field(..., min_length=1)
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    outlook_reason: str = Field(..., description="One-line reason for the hiring outlook")
    run_notes: RunNotes