import json
from pathlib import Path
import uuid
from dotenv import load_dotenv
from langgraph.types import Command

from src.graph import build_scout_graph


def run_request(request_text: str, save_dir: str | None = None) -> None:
    load_dotenv()
    app = build_scout_graph()
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    transcript: list[str] = [f"Initial Request: {request_text}"]
    state_out = app.invoke({"raw_request": request_text}, config=config)

    while True:
        snap = app.get_state(config)
        if not snap.next:
            break
        interrupts = snap.tasks[0].interrupts if snap.tasks else ()
        questions = []
        if interrupts:
            val = interrupts[0].value
            questions = val.get("questions", [str(val)]) if isinstance(val, dict) else [str(val)]

        print("\n--- Clarification Needed ---")
        answers: dict[str, str] = {}
        for q in questions:
            print(f"Agent: {q}")
            transcript.append(f"Q: {q}")
            ans = input("Your answer: ").strip()
            transcript.append(f"A: {ans}")
            answers[q] = ans

        state_out = app.invoke(Command(resume=answers), config=config)

    md = state_out.get("markdown_brief") or ""
    brief_dict = state_out.get("market_brief") or {}

    print("\n" + md)

    if save_dir:
        out_path = Path(save_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        (out_path / "brief.md").write_text(md, encoding="utf-8")
        (out_path / "brief.json").write_text(json.dumps(brief_dict, indent=2), encoding="utf-8")
        (out_path / "run_log.txt").write_text("\n".join(transcript) + "\n", encoding="utf-8")
        print(f"Saved artifacts to {out_path}")


if __name__ == "__main__":
    user_input = input("Enter hiring request (e.g., 'Data Analyst, Bangalore' or 'Engineer, Texas'): ").strip()
    run_request(user_input)