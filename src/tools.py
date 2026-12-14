import os
import re
from typing import Any
import httpx
from langchain_core.tools import tool


def _infer_country_code(location: str) -> str:
    loc = (location or "").lower()
    if any(k in loc for k in ["india", "bangalore", "bengaluru", "mumbai", "delhi", "hyderabad", "pune", "chennai", "kochi"]):
        return "in"
    if any(k in loc for k in ["uk", "united kingdom", "london", "manchester", "birmingham"]):
        return "gb"
    if any(k in loc for k in ["canada", "toronto", "vancouver"]):
        return "ca"
    if any(k in loc for k in ["australia", "sydney", "melbourne"]):
        return "au"
    return "us"


@tool
def fetch_job_postings(
    query: str,
    location: str = "",
    country_code: str = "us",
    page: int = 1,
    results_per_page: int = 50,
) -> dict[str, Any]:
    """Fetch job listings from the Adzuna API for a role query and location."""
    app_id = os.getenv("ADZUNA_APP_ID", "").strip()
    app_key = os.getenv("ADZUNA_APP_KEY", "").strip()
    if not app_id or not app_key:
        return {
            "ok": False,
            "error": "Missing ADZUNA_APP_ID or ADZUNA_APP_KEY in environment.",
            "postings": [],
        }

    cc = (country_code or _infer_country_code(location)).lower()
    url = f"https://api.adzuna.com/v1/api/jobs/{cc}/search/{max(1, page)}"
    params: dict[str, Any] = {
        "app_id": app_id,
        "app_key": app_key,
        "results_per_page": min(max(1, results_per_page), 50),
        "what": query,
        "content-type": "application/json",
    }
    if location.strip():
        params["where"] = location.strip()

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(url, params=params)
            if resp.status_code == 429:
                return {"ok": False, "error": "Adzuna rate limit (429) hit.", "postings": []}
            resp.raise_for_status()
            data = resp.json()
    except httpx.TimeoutException:
        return {"ok": False, "error": "Adzuna request timed out.", "postings": []}
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"Adzuna HTTP error: {exc}", "postings": []}
    except ValueError:
        return {"ok": False, "error": "Adzuna returned invalid JSON.", "postings": []}

    postings: list[dict[str, Any]] = []
    for item in data.get("results", []):
        company_obj = item.get("company") or {}
        loc_obj = item.get("location") or {}
        postings.append(
            {
                "id": str(item.get("id", "")),
                "title": (item.get("title") or "").strip(),
                "company": (company_obj.get("display_name") or "Unknown").strip(),
                "location": (loc_obj.get("display_name") or location or "Unknown").strip(),
                "created": item.get("created") or "",
                "salary_min": item.get("salary_min"),
                "salary_max": item.get("salary_max"),
                "salary_predicted": bool(item.get("salary_is_predicted", False)),
                "description": re.sub(r"\s+", " ", item.get("description") or "").strip(),
                "redirect_url": item.get("redirect_url") or "",
            }
        )

    return {
        "ok": True,
        "count": data.get("count", len(postings)),
        "postings": postings,
    }


def deduplicate_postings(postings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for p in postings:
        key = (
            p.get("id")
            or f"{p.get('title', '').lower()}|{p.get('company', '').lower()}|{p.get('location', '').lower()}"
        )
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique