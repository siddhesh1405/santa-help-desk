"""Browser smoke test with synthetic data; run with `uv run --with playwright python ...`.

Requires Chromium installed by Playwright, or CHROME_EXECUTABLE pointing to a local Chrome.
This verifies UI behavior; it does not claim to exercise Atlas or a live LLM.
"""

import asyncio
import os
from pathlib import Path
import socket
import sys
import threading
import time

import uvicorn
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_app import make_settings
from conftest import FakeBrain
from test_demo_history import SyntheticGenerator
from santa_line.main import create_app
from santa_line.storage import MemoryRepository


async def seed():
    repo = MemoryRepository()
    await repo.upsert_person("test-phone", "Fictional Priya")
    await repo.set_memory_consent("test-phone", "Fictional Priya", True)
    for text in ["Enjoys hiking", "Enjoys bird photography", "Enjoys cycling"]:
        await repo.remember_fact("test-phone", "Fictional Priya", text, source="workshop_fiction")
    await repo.record_gift("test-phone", "Fictional Priya", "Camera", 2024, "received", "workshop_fiction")
    return repo


def main():
    repo = asyncio.run(seed())
    app = create_app(make_settings(enable_memory=True, workshop_demo=True, admin_token="browser-test-token"),
                     repo=repo, brain=FakeBrain())
    generator = SyntheticGenerator()
    generator.bad_source = True  # Exercise extraction failure, then retry the same dialogue.
    app.state.demo_service.generator = generator
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(.05)
        assert server.started
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROME_EXECUTABLE") or None)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{port}/memories")
            page.locator("#token").fill("browser-test-token")
            page.locator("#login button").click()
            page.locator("#people").select_option("0")
            expect(page.locator("#count")).to_have_text("3")
            assert "Camera" in page.locator("#gifts").inner_text()
            page.locator("#query").fill("hiking")
            page.locator("#search-button").click()
            expect(page.locator("#search-status")).to_contain_text("KEYWORD")
            assert "Enjoys hiking" in page.locator("#results").inner_text()
            assert "No Atlas embeddings" in page.locator("#map-status").inner_text()
            page.locator("#generate-button").click()
            expect(page.locator("#conversations .bubble")).to_have_count(12)
            expect(page.locator("#generation-status")).to_contain_text("caller-message source")
            expect(page.locator("#retry-generation")).to_be_enabled()
            expect(page.locator("#count")).to_have_text("3")  # Invalid extraction saved no facts.
            generator.bad_source = False
            page.locator("#retry-generation").click()
            expect(page.locator("#count")).to_have_text("6", timeout=15000)
            expect(page.locator("#retry-generation")).to_be_hidden()
            assert generator.history_calls == 1 and generator.extraction_calls == 2
            page.locator("#facts .source-link").first.click()
            expect(page.locator(".bubble.caller.source-selected")).to_have_count(1)
            assert "I enjoy" in page.locator(".source-selected").inner_text()
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.locator("#clear-generated").click()
            expect(page.locator("#count")).to_have_text("3", timeout=15000)
            expect(page.locator("#conversations .bubble")).to_have_count(0)
            assert "Camera" in page.locator("#gifts").inner_text()  # Caller-reported gift remains.
            page.locator("#logout").click()
            assert page.locator("#workspace").is_hidden()
            assert page.locator("#facts").inner_text() == ""
            assert page.evaluate("localStorage.length") == 0
            assert errors == [], errors
            browser.close()
        print("Explorer browser smoke passed: login, query, generated chat, extraction retry, source links, selective reset, mobile layout, logout.")
    finally:
        server.should_exit = True
        thread.join(timeout=10)


if __name__ == "__main__":
    main()
