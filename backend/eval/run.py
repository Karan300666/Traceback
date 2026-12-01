"""Run the evaluation: the questions in eval/questions.yaml through Traceback's real turn path,
against the fake workspace in eval/fixtures, graded by an OpenAI model (eval/grader.py).

Usage (from backend/):
  uv run python -m eval.run                      # run, grade and report (the full evaluation)
  uv run python -m eval.run --only ms-2 fu-1b    # some questions (their whole conversations)
  uv run python -m eval.run --no-grade           # run and report without grading
  uv run python -m eval.run --regrade eval/results/<run_id>   # grade an earlier run again
  uv run python -m eval.run --cleanup            # delete eval users left by a crashed run

Results: eval/results/<run_id>/ (results.json, grades.jsonl, summary.md) and eval/results/latest.md.
Needs only the usual backend/.env: the grader uses OPENAI_API_KEY. EVAL_GRADER_MODEL and
EVAL_GRADER_EFFORT override the grader (default gpt-5.4-2026-03-05 at effort high).

Safety:
- Refuses to run when ENVIRONMENT (or ENV) is production; the app itself refuses fixtures mode
  there too.
- Fixtures mode is on for the whole process: every Gmail, Notion and Jira search reads the fake
  workspace. No real account, token or search cache is used, and no real user's data is read.
- The questions run as a throwaway user (eval-<random>@example.invalid) with the fake memories;
  it is deleted at the end, and its conversations, memories and connections with it (cascade).
- Follow-up jobs (memory extraction, summaries) are skipped. Tracing stays in this process.
"""

import os
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent


def main() -> int:
    # Before any app import: settings are read once, at import time.
    os.environ["EVAL_FIXTURES_DIR"] = str(EVAL_DIR / "fixtures")
    os.environ["LOGFIRE_TOKEN"] = ""  # spans are only read in this process, never sent

    from pydantic import ValidationError

    from app.core.config import get_settings, is_production

    if is_production(os.environ.get("ENVIRONMENT", "")) or is_production(os.environ.get("ENV", "")):
        print("Refusing to run: the environment is production.")
        return 2
    try:
        settings = get_settings()
    except ValidationError as exc:
        print(f"Refusing to run: the settings did not load ({exc.error_count()} errors).")
        print(exc)
        return 2
    if is_production(settings.environment):
        print("Refusing to run: the environment is production.")
        return 2

    from eval import runner  # imports the app (database, agent) with fixtures mode on

    return runner.main()


if __name__ == "__main__":
    sys.exit(main())
