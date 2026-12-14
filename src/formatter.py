from src.schemas import MarketBrief


def render_markdown_brief(brief: MarketBrief) -> str:
    lines: list[str] = [
        "# Talent Market Brief",
        "",
        "## Summary",
        brief.summary,
        "",
        f"## Hiring Outlook: {brief.hiring_outlook}",
        f"> {brief.outlook_reason}",
        "",
        "## Key Insights",
    ]
    for item in brief.insights:
        lines.append(
            f"- **[{item.confidence} | n={item.postings_count} | {item.topic}]** "
            f"{item.finding} — *Note: {item.justification}*"
        )

    lines.extend(
        [
            "",
            "## Recommendations",
            f"- **Suggested Job Title:** {brief.recommendations.suggested_job_title}",
            f"- **Salary Band:** {brief.recommendations.salary_band}",
            "- **Top Skills to Lead With:** " + ", ".join(brief.recommendations.top_skills_to_lead_with),
            "",
            "## Run Notes",
            f"- **Postings Fetched / Analysed:** {brief.run_notes.postings_fetched} / {brief.run_notes.postings_analysed}",
            f"- **Broadening Retries Used:** {brief.run_notes.retries_used} / 2",
        ]
    )

    if brief.run_notes.questions_and_answers:
        lines.append("- **Clarifying Q&A:**")
        for q, a in brief.run_notes.questions_and_answers.items():
            lines.append(f"  - Q: {q} -> A: {a}")

    if brief.run_notes.assumptions_and_warnings:
        lines.append("- **Assumptions & Warnings:**")
        for w in brief.run_notes.assumptions_and_warnings:
            lines.append(f"  - {w}")

    return "\n".join(lines) + "\n"