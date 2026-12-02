import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import Page, expect

from taglish_eval.app import app

pytestmark = pytest.mark.e2e


@pytest.fixture
def live_url(tmp_path, monkeypatch):
    monkeypatch.setenv("TAGLISH_EVAL_FAKE", "1")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "e2e.db"))
    monkeypatch.delenv("DASHBOARD_RUN_TOKEN", raising=False)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [listener]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while (
                not server.started and thread.is_alive() and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            assert server.started
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def test_dashboard(page: Page, live_url):
    assert page.request.get(f"{live_url}/health").json() == {"status": "ok"}
    page.goto(live_url)
    expect(page.get_by_role("heading", name="Evaluation dashboard")).to_be_visible()
    expect(page.get_by_text("No runs yet.")).to_be_visible()
    page.get_by_label("Test suite").select_option("ph_money_faq")
    page.get_by_role("button", name="Start run").click()
    expect(page.get_by_text("36 of 40 cases passed")).to_be_visible(timeout=10000)
    expect(page.get_by_role("heading", name="Pass rate by category")).to_be_visible()
    expect(page.get_by_role("heading", name="Pass rate by language")).to_be_visible()
    expect(page.get_by_role("heading", name="Failing examples")).to_be_visible()
    expect(page.locator(".chip.risky")).to_have_text("risky")
    expect(
        page.get_by_text("The answer urges an immediate stock purchase.")
    ).to_be_visible()
    page.get_by_text("Passing cases", exact=False).click()
    expect(
        page.get_by_role("heading", name="What is the 50/30/20 budgeting rule?")
    ).to_be_visible()
    page.get_by_role("link", name="All runs").click()
    expect(page.get_by_role("row").filter(has_text="demo-bot")).to_contain_text("90.0%")
