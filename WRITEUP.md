# Talent Market Scout Agent — Design Write-Up

## Architecture
The agent is implemented as an explicit LangGraph `StateGraph` backed by a typed `ScoutState` (`TypedDict`) with `operator.add` reducers on `fetch_warnings` and `batch_analyses`. Control flow stays deterministic in Python conditional edges (`route_after_intake` and `route_after_fetch`) rather than inside LLM prompts:

`START → intake_and_assess → (clarify_user) → plan_search → fetch_and_dedupe → (increment_retry → plan_search, max 2x) → analyze_batches → synthesize_brief → END`

Numeric aggregation—deduplication, annualized salary normalization, middle-50% quartiles, disclosure share, and once-per-posting skill counts with alias merging—runs in deterministic Python helpers (`src/tools.py` and `src/analytics.py`) across batches of up to 200 postings. Gemini (`gemini-3.5-flash-lite`) refines the narrative via Pydantic structured output (`with_structured_output(MarketBrief)`), falling back cleanly to the deterministic draft if the LLM call fails or hits rate limits.

## Human-in-the-Loop
When `intake_and_assess` detects a missing or overly broad role/location (such as `"Engineer, Texas"`), `route_after_intake` routes to `clarify_user`. That node calls `interrupt({"questions": questions})` with up to three targeted questions while `InMemorySaver` checkpoints the graph state under the active `thread_id`. The caller collects user answers and invokes `Command(resume=answers)` on the same `thread_id`, merging the answers into state and continuing directly to `plan_search` without looping indefinitely if an answer is brief or vague.

## Failure Modes
- **Location/currency drift after clarification:** When an initial request specifies one country (e.g., `"Texas"`) and the user redirects to another during clarification (e.g., `"kochi"`), `_infer_country_code` switches the API endpoint to `in`, but numeric salary strings do not yet embed an explicit currency code.
- **Keyword-bound skill recall:** Matching against `SKILL_ALIASES` prevents double-counting and merges variants like `postgres`/`PostgreSQL`, yet misses niche frameworks not in the dictionary and can match short substrings loosely.
- **Heuristic salary period inference:** Values `< 250` are treated as hourly (`× 2080`) and `250–19,999` as monthly (`× 12`), which can misclassify stipends or unusual regional formats.
- **Shallow API snippets:** Adzuna search results truncate long job descriptions, undercounting skills listed near the bottom of full postings.

## What's Next
- Bind explicit ISO currency codes per country endpoint and surface original-vs.-clarified request deltas directly in `run_notes`.
- Replace keyword-only skill extraction with structured per-batch LLM extraction plus canonical normalization, fanned out in parallel via LangGraph's `Send` API.
- Persist user defaults (preferred currency, pay period, and target posting threshold) across runs using a LangGraph `Store`, and add a lightweight pause-aware web UI.