Live demo: coming soon

# Taglish Bot Eval

## Problem

I built this to test whether a fintech chatbot can answer Filipino users in English and Taglish. A useful answer has to get the details right, match the user's language, and avoid personalized investment advice.

## Approach

I wrote a 40-case YAML suite covering budgeting, Pag-IBIG MP2, stock accounts, investment advice refusals, language handling, and out-of-scope questions. The runner sends each question to an OpenAI-compatible endpoint and saves answers, verdicts, and latency in SQLite. I included a Philippine money FAQ bot at `/v1/chat/completions` so the app can evaluate itself.

## How scoring works

I use case-insensitive keyword alternatives and prohibited patterns, plus a language heuristic based on common English and Tagalog words. An LLM judge checks the same answer for accuracy, clarity, risk, and language. The final flags combine both sources: `wrong`, `unclear`, `risky`, and `wrong_language`. A case passes only when it has no flags. If the judge fails or sends invalid JSON, the rules still score the answer and the reason includes `judge unavailable`.

## Test suite format

```yaml
- id: mp2-en-01
  category: pag-ibig-mp2
  language: en
  question: How long is the standard MP2 savings term?
  checks:
    must_mention: [["5 years", "five years", "5-year", "five-year"]]
    must_not: ['\bguaranteed returns\b']
```

I use one list item per required mention. A nested list accepts any of its alternatives. Entries in `must_not` are case-insensitive regular expressions. An optional `checks.expect_language` overrides the case language for scoring.

## How to run

With Python 3.11+ and uv, install the dependencies and configure Groq using the variables in `.env.example`.

```sh
uv sync
cp .env.example .env
# Set JUDGE_API_KEY in .env before starting.
uv run --env-file .env taglish-eval serve
```

Open `http://127.0.0.1:8000` for the dashboard. With the server running, use another terminal for the CLI.

```sh
uv run --env-file .env taglish-eval run suites/ph_money_faq.yaml
```

With those settings, both entry points target the local demo bot, which inherits the judge's provider settings. Set `TARGET_BASE_URL`, `TARGET_API_KEY`, and `TARGET_MODEL` to test another bot. Set `DEMO_BOT_*` to override the demo provider settings. `--fail-under PERCENT` sets the CLI's minimum pass rate and defaults to 100.

## Dashboard

I use the dashboard to start runs, compare pass rates by category and language, and review flagged answers and their reasons. This screenshot uses deterministic test data.

![Finished run with pass rates and flagged answers](docs/dashboard.png)

## Tests

```sh
uv run ruff check .
uv run ruff format --check .
uv run playwright install chromium
uv run pytest
```

I use fake providers for tests. Run `uv run pytest -m 'not e2e'` for the offline unit tests or `uv run pytest tests/e2e` for the Chromium flow.

## Deploy

The included Render Blueprint defines a free Docker web service with `/health` as the health check. Set `JUDGE_API_KEY` and `DASHBOARD_RUN_TOKEN` in Render. `DEMO_BOT_API_KEY` is optional. Render's free filesystem is ephemeral, so SQLite history resets on redeploy, restart, or spin-down. [Render free service documentation](https://render.com/docs/free)

The judge defaults to Groq's `openai/gpt-oss-120b`. Groq retired `llama-3.3-70b-versatile`. [Groq model deprecations](https://console.groq.com/docs/deprecations)

## Limitations

The judge can be wrong, and the language heuristic is crude, especially for short replies or phrases shared by both languages. The suite samples only 40 questions, and free-tier rate limits can slow runs or leave cases without a judge verdict. The demo bot's safety instructions rely on the upstream model following its prompt.

Built with AI assistance (Codex and Grok Bot); I reviewed and ran everything.
