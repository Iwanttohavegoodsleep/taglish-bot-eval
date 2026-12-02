# Taglish Bot Eval

- App and CLI live in `src/taglish_eval/`. YAML suites live in `suites/`.
- Unit tests live in `tests/`. Chromium tests live in `tests/e2e/`.
- Run `uv sync`, `uv run ruff check .`, and `uv run pytest`.
- Install Chromium with `uv run playwright install chromium` before running all tests.
- Use `uv run taglish-eval serve` and `uv run taglish-eval run suites/ph_money_faq.yaml`.
- Set `TAGLISH_EVAL_FAKE=1` for deterministic dashboard target and judge responses.
- Keep PRs small, use imperative commits, keep unit tests offline, and never commit keys.
