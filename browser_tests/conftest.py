"""The page and the dashboard cards in real browsers.

``pytest browser_tests`` with ``browser_tests/requirements.txt`` installed.
Chromium by default; ``POWERPILOT_BROWSERS=chromium,webkit`` adds the engine
of Safari and the iPhone / iPad app. The houses come from the real integration:
``tests/test_whole_house.py`` is run once first (or their folder is given in
``POWERPILOT_HOUSE_DIR``). ``CHROMIUM_PATH``: another Chromium than
Playwright's own. A failed test leaves a picture in ``browser_tests/failed``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright
import pytest

HERE = Path(__file__).parent
REPO = HERE.parent
FRONTEND = REPO / "custom_components" / "powerpilot" / "frontend"
SITE = "http://home.test"
BROWSERS = os.environ.get("POWERPILOT_BROWSERS", "chromium").split(",")
PHONE, DESKTOP = 390, 1100
SETTLE_MS = 150

HTML = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body { margin: 0; --primary-text-color: #222; --secondary-text-color: #666;
  --card-background-color: #fff; --divider-color: #ddd; --primary-color: #03a9f4; }</style>
<script>customElements.define("ha-icon", class extends HTMLElement {});</script>
<script src="/home.js"></script></head><body><div id="home"></div></body></html>"""


@pytest.fixture(scope="session")
def houses(tmp_path_factory) -> dict:
    folder = os.environ.get("POWERPILOT_HOUSE_DIR")
    if not folder:
        folder = tmp_path_factory.mktemp("houses")
        subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--no-cov", "tests/test_whole_house.py"],
            cwd=REPO, check=True, env={**os.environ, "POWERPILOT_HOUSE_DIR": str(folder)},
        )
    return {f.stem: json.loads(f.read_text("utf-8")) for f in Path(folder).glob("*.json")}


@pytest.fixture(scope="session")
def playwright():
    with sync_playwright() as started:
        yield started


@pytest.fixture(scope="session", params=BROWSERS)
def browser(playwright, request):
    path = os.environ.get("CHROMIUM_PATH") if request.param == "chromium" else None
    started = getattr(playwright, request.param).launch(executable_path=path)
    yield started
    started.close()


class Shown:
    """One open window with the page or cards in it."""

    def __init__(self, page, problems) -> None:
        self.page = page
        self._problems = problems

    def settle(self) -> None:
        self.page.wait_for_timeout(SETTLE_MS)

    def problems(self) -> list[str]:
        found = [*self._problems, *self.page.evaluate("Home.problems")]
        found += [f"on the page: {x}" for x in self.page.evaluate("badText()")]
        return found

    def check(self) -> None:
        self.settle()
        assert self.problems() == []

    def calls(self) -> list:
        return self.page.evaluate("home.calls")

    def tab(self, name: str) -> None:
        self.page.locator(f'[data-tab="{name}"]').click()

    def device(self, slug: str) -> None:
        self.tab("devices")
        self.page.locator("[data-device-select]").select_option(slug)


@pytest.fixture
def show(browser, houses, request):
    """``show(...)`` opens a window with the page, or with ``cards``."""
    contexts = []

    def open_(cards=None, *, house="whole", width=DESKTOP, language="sv", dark=True,
              admin=True, view="advanced", user_data=None, change=None, touch=False) -> Shown:
        data = json.loads(json.dumps(houses[house]))
        if change is not None:
            change(data["states"])
        context = browser.new_context(
            viewport={"width": width, "height": 900}, timezone_id=data["time_zone"],
            locale=language, has_touch=touch, reduced_motion="reduce",
        )
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(10_000)
        problems: list[str] = []
        page.on("pageerror", lambda err: problems.append(f"error: {err}"))
        page.on("console", lambda msg: problems.append(f"console: {msg.text}")
                if msg.type == "error" else None)

        def serve(route):
            path = re.sub(r"\?.*", "", route.request.url.removeprefix(SITE))
            if path in ("/", "/powerpilot"):
                route.fulfill(body=HTML, content_type="text/html")
            elif path == "/home.js":
                route.fulfill(path=HERE / "home.js", content_type="text/javascript")
            elif path.startswith("/powerpilot_static/"):
                route.fulfill(path=FRONTEND / path.removeprefix("/powerpilot_static/"),
                              content_type="text/javascript")
            elif path == "/favicon.ico":
                route.fulfill(status=204)
            else:
                problems.append(f"asked for {route.request.url}")
                route.abort()

        page.route("**/*", serve)
        page.clock.install(time=data["now"])
        page.goto(SITE)
        page.evaluate(
            """async ([house, options, cards]) => {
              window.home = new Home(house, options);
              const file = cards ? "powerpilot-cards" : "powerpilot-panel";
              await import(`/powerpilot_static/${file}.js?v=test`);
              for (const [tag, config] of cards || [["powerpilot-panel", null]]) {
                const element = document.createElement(tag);
                if (config) element.setConfig(config);
                window.home.show(element);
              }
            }""",
            [data, {"language": language, "dark": dark, "admin": admin, "view": view,
                    "userData": user_data}, cards],
        )
        shown = Shown(page, problems)
        shown.settle()
        return shown

    yield open_
    failed = getattr(request.node, "failed", False)
    for number, context in enumerate(contexts):
        if failed:
            folder = HERE / "failed"
            folder.mkdir(exist_ok=True)
            name = re.sub(r"[^\w-]+", "_", request.node.name)
            context.pages[0].screenshot(path=folder / f"{name}-{number}.png", full_page=True)
        context.close()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    if call.when == "call" and outcome.get_result().failed:
        item.failed = True
