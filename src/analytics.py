from collections import Counter
from statistics import median
from typing import Any

SKILL_ALIASES: dict[str, str] = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "psql": "PostgreSQL",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "node.js": "Node.js",
    "nodejs": "Node.js",
    "react.js": "React",
    "reactjs": "React",
    "scikit-learn": "Scikit-learn",
    "sklearn": "Scikit-learn",
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "sql": "SQL",
    "python": "Python",
    "excel": "Excel",
    "tableau": "Tableau",
    "aws": "AWS",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "git": "Git",
}


def normalize_annual_salary(raw_val: Any, pay_period: str = "annual") -> float | None:
    if raw_val is None:
        return None
    try:
        val = float(raw_val)
    except (TypeError, ValueError):
        return None
    if val <= 0:
        return None

    period = (pay_period or "annual").lower()
    if period == "hourly" or (period == "auto" and val < 250):
        return round(val * 2080, 2)
    if period == "monthly" or (period == "auto" and 250 <= val < 20000):
        return round(val * 12, 2)
    return round(val, 2)


def extract_skills_once_per_posting(text: str) -> list[str]:
    lower = f" {(text or '').lower()} "
    found: set[str] = set()
    for token, canonical in SKILL_ALIASES.items():
        if f" {token} " in lower or f" {token}," in lower or f" {token}." in lower:
            found.add(canonical)
    return sorted(found)


def compute_batch_stats(postings: list[dict[str, Any]], pay_period: str = "auto") -> dict[str, Any]:
    companies: Counter[str] = Counter()
    skills: Counter[str] = Counter()
    salaries: list[float] = []
    disclosed_count = 0

    for p in postings:
        companies[p.get("company") or "Unknown"] += 1

        s_min = normalize_annual_salary(p.get("salary_min"), pay_period)
        s_max = normalize_annual_salary(p.get("salary_max"), pay_period)
        if s_min and s_max:
            salaries.append((s_min + s_max) / 2.0)
            disclosed_count += 1
        elif s_min:
            salaries.append(s_min)
            disclosed_count += 1
        elif s_max:
            salaries.append(s_max)
            disclosed_count += 1

        blob = f"{p.get('title', '')} {p.get('description', '')}"
        for sk in extract_skills_once_per_posting(blob):
            skills[sk] += 1

    salaries.sort()
    median_sal = round(median(salaries), 2) if salaries else None
    p25 = round(salaries[len(salaries) // 4], 2) if len(salaries) >= 4 else None
    p75 = round(salaries[(3 * len(salaries)) // 4], 2) if len(salaries) >= 4 else None

    total = len(postings)
    return {
        "postings_count": total,
        "top_employers": [{"name": k, "count": v} for k, v in companies.most_common(5)],
        "top_skills": [{"skill": k, "count": v} for k, v in skills.most_common(10)],
        "salary_disclosure_share": round((disclosed_count / total) * 100, 1) if total else 0.0,
        "annualized_median": median_sal,
        "annualized_p25": p25,
        "annualized_p75": p75,
    }


def confidence_for_count(n: int) -> tuple[str, str]:
    if n >= 25:
        return "High", f"Backed by {n} deduplicated postings (>=25 threshold)."
    if n >= 8:
        return "Medium", f"Backed by {n} deduplicated postings (8-24 range; interpret with caveats)."
    return "Low", f"Backed by only {n} postings (<8 threshold; directional only)."