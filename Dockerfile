FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY src ./src
COPY suites ./suites
RUN uv sync --locked --no-dev --no-editable
ENV PATH="/app/.venv/bin:${PATH}"
EXPOSE 8000
CMD ["taglish-eval", "serve"]
