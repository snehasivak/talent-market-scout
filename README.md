# Talent Market Scout Agent

A human-in-the-loop AI agent built with **LangGraph** and **LangChain** that turns a hiring request into an evidence-backed talent market brief (JSON and Markdown) for Customer Success Managers (CSMs).

## What It Does
- **Typed intake & ambiguity detection:** Parses the hiring request into a typed `ScoutState` and checks whether the role or location is too broad (for example, `"Engineer, Texas"`).
- **Human-in-the-loop pause/resume:** Uses LangGraph `interrupt()` with `InMemorySaver` checkpointing to ask 1–3 targeted clarifying questions and resumes on the same `thread_id` via `Command(resume=...)`.
- **Tool-based job fetching & caching:** Queries the Adzuna API through a LangChain `@tool` (`fetch_job_postings`), caches responses locally under `.cache/adzuna/` to conserve API quota, deduplicates postings, and broadens the search at most twice if results are sparse (`< 15` postings).
- **Deterministic analytics & structured brief:** Normalizes salaries to annualized figures, counts skills at most once per posting with alias merging (such as `postgres` → `PostgreSQL`), batches large result sets in chunks of 200, and outputs a Pydantic-validated `MarketBrief` rendered as both JSON and Markdown.

## Setup

1. **Clone the repository and create a virtual environment:**
   ```bash
   git clone <your-public-repo-url>
   cd talent-market-scout
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\activate
   # macOS / Linux:
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   Copy `.env.example` to `.env` and add your keys (never commit `.env`):
   ```env
   GOOGLE_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini-3.5-flash-lite
   ADZUNA_APP_ID=your_adzuna_app_id_here
   ADZUNA_APP_KEY=your_adzuna_app_key_here
   ```

## How to Run

Interactive CLI:
```bash
python -m src.cli
```

Save a run's artifacts (`brief.md`, `brief.json`, and `run_log.txt`) to a folder:
```bash
python -c "from src.cli import run_request; run_request('Data Analyst, Bangalore', 'samples/clear_run')"
python -c "from src.cli import run_request; run_request('Engineer, Texas', 'samples/ambiguous_run')"
```

## Confidence Thresholds
- **High:** `>= 25` deduplicated postings
- **Medium:** `8–24` deduplicated postings (share with caveats)
- **Low:** `< 8` deduplicated postings (directional only)

## Sample Runs
- `samples/clear_run/`: `"Data Analyst, Bangalore"` — skips clarification, analyses 50 deduplicated postings (`0 / 2` retries).
- `samples/ambiguous_run/`: `"Engineer, Texas"` — triggers the clarifying pause, resumes with `"ai engineer"`, `"kochi"`, and `"fresher"`, and analyses 25 deduplicated postings (`0 / 2` retries).

## Known Limitations
- Adzuna's Pending Activation tier provides 25 test calls without billing details; local disk caching prevents duplicate calls during iteration.
- Skill extraction relies on a curated alias dictionary (`SKILL_ALIASES`), so emerging or domain-specific tools outside that list are missed.
- Pay disclosure varies sharply by market (for example, 52.0% in the Bangalore sample vs. 12.0% in the Kochi sample), and Adzuna snippets do not always distinguish base salary from total compensation or currency when locations change mid-conversation.