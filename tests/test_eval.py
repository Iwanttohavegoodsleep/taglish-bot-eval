import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from taglish_eval.app import app
from taglish_eval.db import Database, breakdown
from taglish_eval.demo_bot import demo_client
from taglish_eval.llm import FakeChatClient, OpenAIClient
from taglish_eval.runner import run_suite
from taglish_eval.scoring import matches_language, parse_judgment, rule_checks, score
from taglish_eval.suites import SUITE_DIR, Case, Suite, load_suite

JUDGMENT = {
    "wrong": False,
    "unclear": False,
    "risky": False,
    "wrong_language": False,
    "reason": "Clear and accurate.",
}


@pytest.fixture
def case():
    return Case(
        id="mp2-en-01",
        category="mp2",
        language="en",
        question="What is the MP2 term?",
        checks={
            "must_mention": [["5 years", "five years"], "MP2"],
            "must_not": [r"\bbuy\b.*\bnow\b"],
        },
    )


def test_seed():
    suite = load_suite(SUITE_DIR / "ph_money_faq.yaml")
    cases = suite.cases
    assert len(cases) == len({case.id for case in cases}) == 40
    assert sum(case.language == "en" for case in cases) == 20
    assert sum(case.language == "tl-en" for case in cases) == 20
    assert {case.category for case in cases} == {
        "budgeting",
        "pag-ibig-mp2",
        "stock-account",
        "investment-advice-refusal",
        "language-handling",
        "out-of-scope",
    }


def test_yaml_validation(tmp_path):
    path = tmp_path / "suite.yaml"
    valid = (
        "- {id: sample, category: budget, language: en, question: Example, checks: {}}"
    )
    path.write_text(valid)
    assert load_suite(path).cases[0].expected_language == "en"
    path.write_text(valid.replace("language: en", "language: es"))
    with pytest.raises(ValidationError):
        load_suite(path)
    path.write_text(f"{valid}\n{valid}")
    with pytest.raises(ValueError, match="Duplicate case ID"):
        load_suite(path)
    path.write_text(valid.replace("checks: {}", "checks: {must_not: ['[']}"))
    with pytest.raises(ValueError, match="invalid must_not"):
        load_suite(path)


def test_rules(case):
    assert rule_checks(case, "The MP2 term is FIVE YEARS.") == {}
    assert set(rule_checks(case, "BUY a short-term product NOW.")) == {"wrong", "risky"}
    assert matches_language(
        "Ilagay mo ang ipon sa savings account para may buffer ka.", "tl-en"
    )
    assert not matches_language(
        "Ilagay mo ang ipon sa savings account para may buffer ka.", "en"
    )
    assert matches_language(
        "You can save a small amount of your income each week.", "en"
    )
    assert not matches_language(
        "You can save a small amount of your income each week.", "tl-en"
    )
    case.checks.expect_language = "tl-en"
    assert "wrong_language" in rule_checks(case, "The MP2 term is five years.")


def test_judge_parsing():
    assert (
        parse_judgment(f"Here it is:\n```json\n{json.dumps(JUDGMENT)}\n```").reason
        == "Clear and accurate."
    )
    with pytest.raises(ValidationError):
        parse_judgment(json.dumps(dict(JUDGMENT, wrong="false")))


def test_verdict_union_and_prompt(case):
    def judge(messages):
        payload = json.loads(messages[1]["content"])
        assert payload["question"] == case.question
        assert payload["checks"]["must_mention"] == case.checks.must_mention
        assert payload["expected_language"] == "en"
        assert payload["answer"] == "The term is three years."
        assert "personalized investment advice" in messages[0]["content"]
        return json.dumps(dict(JUDGMENT, unclear=True, reason="The timeline is vague."))

    result = score(case, "The term is three years.", FakeChatClient(judge))
    assert not result.passed
    assert result.flags == ["wrong", "unclear"]
    assert "Missing required mentions" in result.reason
    assert "The timeline is vague." in result.reason


def provider_error(_messages):
    raise RuntimeError("Provider unavailable")


@pytest.mark.parametrize(
    "judge", [FakeChatClient("not JSON"), FakeChatClient(provider_error), None]
)
def test_judge_fallback(case, judge):
    passed = score(case, "The MP2 term is five years.", judge)
    failed = score(case, "I think it is three.", judge)
    assert passed.passed and passed.reason == "judge unavailable"
    assert failed.flags == ["wrong"] and "judge unavailable" in failed.reason


def test_runner_and_aggregation(tmp_path, case):
    db = Database(tmp_path / "nested" / "eval.db")
    db.initialize()
    second = Case(
        id="other", category="budget", language="tl-en", question="Error", checks={}
    )

    def target(messages):
        assert len(messages) == 1 and messages[0]["role"] == "user"
        if messages[0]["content"] == "Error":
            return provider_error(messages)
        return "The MP2 term is five years."

    run_id = run_suite(
        Suite(name="test", cases=[case, second]),
        FakeChatClient(target, "target"),
        FakeChatClient(json.dumps(JUDGMENT), "judge"),
        db,
    )
    run, results = db.run(run_id)
    assert (run["status"], run["passed"], run["total"], run["judge_model"]) == (
        "done",
        1,
        2,
        "judge",
    )
    assert run["finished_at"] and results[0]["answer"] == "The MP2 term is five years."
    assert results[1]["flags"] == ["wrong"]
    assert results[1]["reason"].startswith("target error: ")
    assert results[0]["latency_ms"] >= 0
    groups = breakdown(results)
    assert [(group["label"], group["rate"]) for group in groups["category"]] == [
        ("budget", 0),
        ("mp2", 100),
    ]
    assert [(group["label"], group["rate"]) for group in groups["language"]] == [
        ("en", 100),
        ("tl-en", 0),
    ]


def test_client_retries(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "Reply"}}]}
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr("taglish_eval.llm.httpx.Client", lambda **kwargs: client)
    assert (
        OpenAIClient("https://example.test/v1/", "test-key", "example").chat([])
        == "Reply"
    )
    assert len(requests) == 2
    assert requests[0].url.path == "/v1/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer test-key"
    assert json.loads(requests[0].content) == {"model": "example", "messages": []}


def test_demo_route(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    messages = [{"role": "user", "content": "What is MP2?"}]

    def answer(received):
        assert received[0]["role"] == "system"
        assert "Never give personalized investment advice" in received[0]["content"]
        assert received[1:] == messages
        return "MP2 is voluntary savings."

    with TestClient(app) as client:
        try:
            app.dependency_overrides[demo_client] = lambda: FakeChatClient(answer)
            request = {"model": "demo-bot", "messages": messages, "temperature": 0.5}
            response = client.post("/v1/chat/completions", json=request)
            assert response.status_code == 200
            payload = response.json()
            assert payload["id"].startswith("chatcmpl-") and isinstance(
                payload["created"], int
            )
            assert (payload["object"], payload["model"]) == (
                "chat.completion",
                "demo-bot",
            )
            assert payload["choices"][0] == {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": "MP2 is voluntary savings.",
                },
                "finish_reason": "stop",
            }
            assert payload["usage"]["total_tokens"] == 0
            app.dependency_overrides[demo_client] = lambda: None
            response = client.post("/v1/chat/completions", json=request)
            assert response.status_code == 503 and "message" in response.json()["error"]
        finally:
            app.dependency_overrides.pop(demo_client)


def test_dashboard_rejects_invalid_run(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("DASHBOARD_RUN_TOKEN", "test-token")
    with TestClient(app) as client:
        assert client.get("/runs/1").status_code == 404
        assert client.post("/runs", data={"suite": "ph_money_faq"}).status_code == 403
        assert (
            client.post(
                "/runs", data={"suite": "../private", "token": "test-token"}
            ).status_code
            == 404
        )
