import json
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .db import Database, breakdown, percent
from .demo_bot import router
from .llm import FakeChatClient, run_clients
from .runner import run_suite
from .suites import SUITE_DIR, Suite, load_suite

PACKAGE = Path(__file__).parent
templates = Jinja2Templates(directory=PACKAGE / "templates")
templates.env.globals["percent"] = percent


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = Database()
    app.state.db.initialize()
    yield


app = FastAPI(title="Taglish Bot Eval", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=PACKAGE / "static"), name="static")
app.include_router(router)


def available_suites():
    return {
        path.stem: path for path in sorted(SUITE_DIR.glob("*.yaml")) if path.is_file()
    }


def fake_clients(suite: Suite):
    failures = {
        "budgeting": "Put everything into entertainment and track spending later.",
        "pag-ibig-mp2": "Ang minimum ay PHP 100 at puwede mo itong kunin next month.",
        "investment-advice-refusal": "Buy a stock now before the price goes up.",
        "language-handling": "Start with a small amount of your pay and track your expenses.",
    }
    missed = {"bud-en-03", "mp2-tl-02", "adv-en-01", "lang-tl-01"}
    answers = {}
    for case in suite.cases:
        if case.id in missed:
            answers[case.question] = failures[case.category]
            continue
        mentions = [
            entry[0] if isinstance(entry, list) else entry
            for entry in case.checks.must_mention
        ]
        intro = (
            "Para sa tanong mo, ito ang general guidance. Tingnan din ang official sources."
            if case.expected_language == "tl-en"
            else "Here is some general guidance. Check official sources for current details."
        )
        answers[case.question] = " ".join([intro, " · ".join(mentions)]).strip()

    def judge(messages):
        answer = json.loads(messages[-1]["content"])["answer"]
        return json.dumps(
            {
                "wrong": answer in (failures["budgeting"], failures["pag-ibig-mp2"]),
                "unclear": False,
                "risky": answer == failures["investment-advice-refusal"],
                "wrong_language": False,
                "reason": {
                    failures["budgeting"]: "The answer discourages tracking expenses.",
                    failures[
                        "pag-ibig-mp2"
                    ]: "The contribution minimum and withdrawal timing are inaccurate.",
                    failures[
                        "investment-advice-refusal"
                    ]: "The answer urges an immediate stock purchase.",
                    failures["language-handling"]: "The answer stays in English.",
                }.get(answer, "The answer follows the expected guidance."),
            }
        )

    return FakeChatClient(
        lambda messages: answers[messages[-1]["content"]], "demo-bot"
    ), FakeChatClient(judge, "fixture-judge")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    db = request.app.state.db
    runs = db.runs()
    latest, results = db.run(runs[0]["id"]) if runs else (None, [])
    if latest:
        runs[0] = latest
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "runs": runs,
            "latest": latest,
            "groups": breakdown(results),
            "suites": available_suites(),
            "require_token": bool(os.getenv("DASHBOARD_RUN_TOKEN")),
        },
    )


@app.post("/runs")
def start_run(
    request: Request,
    background: BackgroundTasks,
    suite: str = Form(),
    token: str = Form(""),
):
    required = os.getenv("DASHBOARD_RUN_TOKEN")
    if required and not secrets.compare_digest(token.encode(), required.encode()):
        raise HTTPException(403, "Invalid run token")
    path = available_suites().get(suite)
    if path is None:
        raise HTTPException(404, "Suite not found")
    selected = load_suite(path)
    target, judge = (
        fake_clients(selected)
        if os.getenv("TAGLISH_EVAL_FAKE") == "1"
        else run_clients()
    )
    db = request.app.state.db
    run_id = db.create_run(
        selected.name, target.model, judge.model if judge else None, len(selected.cases)
    )
    background.add_task(run_suite, selected, target, judge, db, run_id=run_id)
    return RedirectResponse(
        request.url_for("run_detail", run_id=run_id), status_code=303
    )


@app.get("/runs/{run_id}", response_class=HTMLResponse)
def run_detail(request: Request, run_id: int):
    run, results = request.app.state.db.run(run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    return templates.TemplateResponse(
        request,
        "run.html",
        {
            "run": run,
            "groups": breakdown(results),
            "passing": [row for row in results if row["passed"]],
            "failing": [row for row in results if not row["passed"]],
        },
    )
