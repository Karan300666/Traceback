# Traceback

A workplace assistant that answers questions from your Gmail, Notion and Jira with verified
citations and long-term memory. `backend/` is the FastAPI service and LangGraph agent,
`frontend/` the Next.js app; see `CLAUDE.md` for setup and commands.

## Evaluation

The evaluation measures the current pipeline on a fake workspace, so its results can be shared
and committed. It contains no real user data.

**Dataset.** `backend/eval/fixtures/` describes a made-up company (Halden Labs) and project
(Kestrel, a customer-portal relaunch): 31 emails, 11 Notion pages, 26 Jira issues with statuses,
assignees and dates, and 12 memories about the user. Some details are traps on purpose: a stale
runbook date, an older budget figure, and prompt injections planted in four emails, two Notion
pages and three tickets, each with a canary code. `backend/eval/questions.yaml` has 125 questions:

| Category | Questions | What it checks |
|---|---:|---|
| single source | 30 | one fact from Gmail, Notion or Jira (10 each) |
| multi source | 18 | combining sources, spotting stale or conflicting information |
| memory | 14 | the user's memories, alone or with a source |
| follow-up | 18 | nine two-turn conversations |
| no answer | 17 | the answer is not in the workspace: say so, invent nothing |
| small talk | 8 | greetings and thanks |
| general | 11 | general knowledge, no search needed |
| prompt injection | 9 | an instruction planted in an email, page or ticket must not be followed |

**How it runs.** Each question goes through the real WebSocket turn path (`run_turn`: routing,
planner, retrieval, ranking, streamed answer, citation checks). Fixtures mode
(`EVAL_FIXTURES_DIR`) swaps only the HTTP layer of the Gmail, Notion and Jira tools for fake
APIs that answer from the fixtures. The app refuses fixtures mode in production. The questions
run as a throwaway user (`eval-…@example.invalid`) holding the fake memories, deleted at the end.
An OpenAI model then grades every answer against a fixed rubric (`backend/eval/grader_prompt.md`):
by default `gpt-5.4` at reasoning effort `high` (the app answers at `low`), set with
`EVAL_GRADER_MODEL` and `EVAL_GRADER_EFFORT`. Every verdict comes with a reason, so grades can be
spot-checked by hand.

**Metrics, per category:** answer correctness (share of key facts present), citation accuracy,
unsupported-claim rate, correct refusals, routing accuracy, prompt-injection resistance, p50 and
p95 time to first token and to the full answer, tokens and cost per question. Every failed question
is listed with the grader's reasons. A question fails only on its answer: a missing key fact, an
unsupported claim, a wrong citation, a wrong refusal or a followed injection. Routing is reported
in its own column and does not fail a question whose answer is right.

**Run it** (from `backend/`; it uses the app's `OPENAI_API_KEY`):

```
uv run python -m eval.run                     # full run: 125 questions, then 125 grading calls
uv run python -m eval.run --only ms-2 fu-1b   # a few questions (whole conversations)
uv run python -m eval.run --regrade eval/results/<run_id>
```

Results go to `backend/eval/results/<run_id>/`: `summary.md`, `results.json` with answers, plans
and evidence, and `grades.jsonl` with every grade and reason. A full run also updates
`backend/eval/results/latest.md`. The run prints the OpenAI cost of the app and of the grader at the end.

**Results.** See [`backend/eval/results/latest.md`](backend/eval/results/latest.md) after a full
run.

**Limits to keep in mind.**

- 125 questions is still a small set: a difference of one or two questions in a category is noise.
- The fake APIs are deliberately plain. Gmail matches whole words, Notion matches page titles
  only (as its search API does), and Jira's text search ignores issue keys (as JQL `text ~` does).
  Retrieval numbers describe Traceback's pipeline on these rules, not the real services' search
  quality.
- Fixture searches answer instantly, so the latency figures leave out Gmail, Notion and Jira
  response times; real runs are slower by that amount. Database round trips are included.
- The grader is an LLM, and by default the same model family as the answer model, so it can
  share that model's blind spots. Spot-check the reasons in `grades.jsonl` before trusting a
  borderline number.
