import logging
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from .db import Database
from .llm import ChatClient
from .scoring import Verdict, score
from .suites import Case, Suite

logger = logging.getLogger(__name__)


def _run_case(case: Case, target: ChatClient, judge: ChatClient | None) -> dict:
    started = time.perf_counter()
    try:
        answer = target.chat([{"role": "user", "content": case.question}])
    except Exception as exc:
        detail = (
            f"HTTP {exc.response.status_code}"
            if isinstance(exc, httpx.HTTPStatusError)
            else type(exc).__name__
        )
        answer = ""
        verdict = Verdict(["wrong"], f"target error: {detail}")
        latency = time.perf_counter() - started
    else:
        latency = time.perf_counter() - started
        verdict = score(case, answer, judge)
    return {
        "case_id": case.id,
        "category": case.category,
        "language": case.language,
        "question": case.question,
        "answer": answer,
        "passed": verdict.passed,
        "flags": verdict.flags,
        "reason": verdict.reason,
        "latency_ms": round(latency * 1000),
    }


def run_suite(
    suite: Suite,
    target_client: ChatClient,
    judge_client: ChatClient | None,
    db: Database,
    *,
    run_id: int | None = None,
) -> int:
    if run_id is None:
        run_id = db.create_run(
            suite.name,
            target_client.model,
            judge_client.model if judge_client else None,
            len(suite.cases),
        )
    results = []
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for result in pool.map(
                lambda case: _run_case(case, target_client, judge_client), suite.cases
            ):
                results.append(result)
        db.finish_run(run_id, results, "done")
    except Exception:
        logger.exception("Run %s failed", run_id)
        db.finish_run(run_id, results, "error")
    return run_id
