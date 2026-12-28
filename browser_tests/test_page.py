"""The PowerPilot page: every tab draws, every control does what it says."""
from __future__ import annotations

import pytest

from .conftest import DESKTOP, PHONE

DEVICES = ("pump", "charger", "car", "battery", "solar")
SETUP = ("general", "notices", "maintenance")


def _every_place(shown):
    """Go to every tab, device and settings group; yields where it is."""
    shown.tab("overview")
    yield "overview"
    for slug in DEVICES:
        shown.device(slug)
        yield slug
    shown.tab("reports")
    yield "reports"
    shown.page.locator('[data-month-view="year"]').click()
    yield "reports, year"
    shown.tab("settings")
    for group in SETUP:
        shown.page.locator(f'[data-setup-group="{group}"]').click()
        yield f"settings, {group}"
    for slug in shown.page.locator("[data-setup-device]").evaluate_all(
        "nodes => nodes.map((n) => n.dataset.setupDevice)"
    ):
        shown.page.locator(f'[data-setup-device="{slug}"]').click()
        yield f"settings, {slug}"


@pytest.mark.parametrize("language", ["sv", "en"])
@pytest.mark.parametrize("width", [DESKTOP, PHONE])
def test_every_place_draws(show, width, language):
    shown = show(width=width, language=language, dark=language == "sv")
    places = 0
    for place in _every_place(shown):
        places += 1
        # The explanations too.
        shown.page.evaluate("everything().filter((n) => n.matches('.xp-btn')).forEach((n) => n.click())")
        shown.settle()
        assert shown.problems() == [], place
        assert shown.page.evaluate("tooWide()") == [], place
        assert shown.page.locator(".content .card, .content .hero").count(), place
    assert places >= 14


@pytest.mark.parametrize("width", [DESKTOP, PHONE])
def test_simple_view(show, width):
    shown = show(width=width, view="simple", admin=False)
    shown.check()
    assert shown.page.locator("[data-tab]").evaluate_all(
        "nodes => nodes.map((n) => n.dataset.tab)") == ["overview", "settings"]
    assert shown.page.evaluate("tooWide()") == []
    shown.tab("settings")
    shown.page.locator('[data-view="advanced"]').click()
    shown.check()
    assert shown.page.evaluate("home.userData.powerpilot_view") == "advanced"
    assert shown.page.locator('[data-tab="reports"]').count() == 1


def test_simple_view_locked(show):
    def lock(states):
        states["switch.powerpilot_simple_view_lock"]["state"] = "on"

    shown = show(view="advanced", admin=False, change=lock)
    shown.check()
    assert shown.page.locator('[data-tab="settings"]').count() == 0
    assert shown.page.locator("[data-auto-toggle]").count() == 0


@pytest.mark.parametrize("width", [DESKTOP, PHONE])
def test_a_small_house(show, width):
    """Prices and a heat pump: nothing needs solar, a battery or a grid meter."""
    shown = show(house="small", width=width)
    shown.check()
    assert shown.page.evaluate("tooWide()") == []
    for tab in ("device:pump", "reports", "settings"):
        shown.tab(tab)
        shown.check()


@pytest.mark.parametrize("change", ["iso", "quarter", "spot", "inverter", "force"])
def test_other_choices(show, change):
    def apply(states):
        def pick(entity_id, value):
            states[entity_id]["state"] = value

        if change == "iso":
            pick("select.powerpilot_house_style", "iso")
        elif change == "quarter":
            pick("select.powerpilot_price_resolution", "quarter")
            pick("select.powerpilot_charger_plan_step", "quarter")
        elif change == "spot":
            pick("select.powerpilot_price_chart_basis", "spot")
            pick("select.powerpilot_house_price_basis", "spot")
        elif change == "inverter":
            pick("select.powerpilot_battery_strategy", "inverter")
            pick("sensor.powerpilot_battery_plan", "unknown")
        else:
            pick("switch.powerpilot_charger_boost", "on")

    shown = show(change=apply)
    for place in _every_place(shown):
        shown.settle()
        assert shown.problems() == [], place


def test_powerpilot_starts_again(show):
    """Everything is unavailable for a moment, whatever the page shows."""
    shown = show()
    for place in _every_place(shown):
        shown.page.evaluate("""() => {
          window.before = home.states;
          home.states = Object.fromEntries(Object.entries(home.states).map(([id, s]) => [id,
            id.includes(".powerpilot_") ? { ...s, state: "unavailable", attributes: { restored: true }, last_updated: "x" } : s]));
          const tell = () => home.shown.forEach((element) => { element.hass = home.hass(); });
          tell();
          home.states = window.before;
          tell();
        }""")
        shown.settle()
        assert shown.problems() == [], place


def test_no_powerpilot_yet(show):
    shown = show(change=lambda states: states.clear())
    shown.check()


PRESS_ALL = """async (selector) => {
  // Presses the controls one by one; the page draws again after each.
  const all = () => everything().filter((n) => n.matches(selector) && !n.disabled);
  const count = all().length;
  for (let i = 0; i < count; i += 1) {
    const node = all()[i];
    if (!node) continue;
    node.click();
    await new Promise((done) => setTimeout(done, 0));
  }
  return count;
}"""


def test_every_control_only_sets_powerpilots_own_settings(show):
    """The page never calls a device: every button is pressed, and the
    stand-in for Home Assistant refuses anything but PowerPilot's own
    settings with a value they can have."""
    shown = show()
    pressed = 0
    controls = ("[data-toggle], [data-select-entity], [data-step], [data-time-step], "
                "[data-auto-toggle], [data-all-ready], [data-mode], [data-learn-apply]")
    for place in _every_place(shown):
        pressed += shown.page.evaluate(PRESS_ALL, controls)
        shown.settle()
        assert shown.problems() == [], place
    calls = shown.calls()
    assert pressed > 150
    assert len({entity for _, entity, _ in calls}) > 50


def test_force_charging(show):
    shown = show()
    shown.device("charger")
    force = shown.page.locator('[data-toggle="switch.powerpilot_charger_boost"]').first
    force.click()
    shown.check()
    assert shown.calls() == [["switch.turn_on", "switch.powerpilot_charger_boost", None]]


def test_a_time_in_the_weekly_planner(show):
    """− / + go a quarter at a time, also over midnight's edge."""
    shown = show()
    shown.device("charger")
    entity = "select.powerpilot_charger_monday_ready_time"
    shown.page.locator(f'[data-time-step="{entity}"][data-dir="1"]:visible').click()
    shown.page.wait_for_function("home.calls.length")
    shown.check()
    assert shown.calls() == [["select.select_option", entity, "07:15"]]


def test_a_value_leads_to_its_setting(show):
    """A tap on a value that is a setting opens and shows that setting."""
    shown = show()
    shown.device("pump")
    links = shown.page.locator("[data-goto]")
    for number in range(links.count()):
        target = links.nth(number).get_attribute("data-goto").split("|")[1]
        links.nth(number).click()
        shown.settle()
        assert shown.page.locator(f'[data-anchor="{target}"]').count(), target
        shown.device("pump")
    shown.check()


def test_price_chart_days(show):
    """Yesterday and tomorrow, and back with Now."""
    shown = show()
    tools = shown.page.locator(".price-tools").first
    assert shown.page.locator(".price-tools .day-now").count() == 0
    tools.locator('[data-tomorrow="1"]').click()
    shown.check()
    shown.page.locator(".price-tools .day-now").first.click()
    shown.settle()
    shown.page.locator('.price-tools [data-day-step="-1"]').first.click()
    shown.check()
    assert {"type": "powerpilot/day", "date": "2026-03-16"} in shown.page.evaluate("home.asked")
    shown.page.locator(".price-tools .day-now").first.click()
    shown.check()
    assert shown.page.locator(".price-tools .day-now").count() == 0


def test_reading_the_price_chart_never_moves_it(show):
    """The text above the chart keeps its height whatever it says."""
    shown = show(width=PHONE)
    result = shown.page.evaluate("""() => {
      const cols = everything().filter((n) => n.matches("[data-idx]"));
      const chart = cols[0].closest(".np-chart");
      const texts = new Set(); const tops = new Set();
      const readout = everything().find((n) => n.matches("[data-readout]"));
      for (const col of cols) {
        col.click();
        texts.add(readout.textContent);
        tops.add(chart.getBoundingClientRect().top);
      }
      return { texts: texts.size, tops: tops.size };
    }""")
    assert result["texts"] >= 20
    assert result["tops"] == 1


def test_new_values_never_move_the_page(show):
    """Scrolled down, a redraw leaves the page where it is (it jumped to the
    top on an iPad once)."""
    shown = show(width=820)
    page = shown.page
    page.evaluate("window.scrollTo(0, 900)")
    before = page.evaluate("window.scrollY")
    assert before == 900
    for load in (1500, 2600, 900):
        page.clock.fast_forward(6000)
        page.evaluate("""(w) => home.set("sensor.powerpilot_house", w, { house_w: w })""", load)
        shown.settle()
        assert page.evaluate("window.scrollY") == before
    shown.check()


def test_live_values_show_at_once(show):
    shown = show()
    house = shown.page.locator('[data-live-card="house"]')
    assert "7,8" not in house.inner_text()
    shown.page.evaluate("""() => home.live.forEach((send) => send({ ...home.house.live, house_w: 7770 }))""")
    shown.check()
    assert "7,8" in house.inner_text()


def test_own_overview(show):
    """The edit mode: a card away, another one in, kept for the user."""
    shown = show()
    page = shown.page
    page.locator("[data-ov-edit]").first.click()
    rows = page.locator("[data-ov-row]").count()
    page.locator("[data-ov-remove]").first.click()
    page.locator("[data-ov-add]").first.click()
    shown.check()
    assert page.locator("[data-ov-row]").count() == rows
    page.locator("[data-ov-edit]").first.click()
    shown.check()
    assert len(page.evaluate("home.userData.powerpilot_overview")) == rows


def test_dropdown_stays_open_while_values_change(show):
    """An open list is not replaced under the user's finger."""
    shown = show()
    shown.tab("devices")
    shown.page.evaluate("""() => {
      window.picker = everything().find((n) => n.matches("[data-device-select]"));
      window.picker.focus();
    }""")
    shown.page.clock.fast_forward(6000)
    shown.page.evaluate("""home.set("sensor.powerpilot_house", 1234)""")
    shown.settle()
    assert shown.page.evaluate("window.picker.isConnected")


@pytest.mark.parametrize("language, zeros", [("sv", ["0,0", "0,00", "−0,01"]),
                                             ("en", ["0.0", "0.00", "-0.01"])])
def test_zero_has_no_minus_sign(show, language, zeros):
    """v0.129.0: a charger's counter a hair under zero."""
    shown = show(language=language)
    assert shown.page.evaluate("""() => {
      const page = document.createElement("powerpilot-panel");
      page._hass = { language: LANG };
      return [page._num(-0.04, 1), page._num(-0, 2), page._num(-0.006, 2)];
    }""".replace("LANG", repr(language))) == zeros


def test_a_selling_phase_shows_zero(show):
    """v0.130.0: the main fuse row and card show 0 A, never a minus."""
    texts = show(language="en").page.evaluate("""() => {
      const page = document.createElement("powerpilot-panel");
      const phase = (n, a) => ({ phase: n, grid_a: a, charger_a: 0 });
      page._hass = { language: "en", states: { "sensor.powerpilot_main_fuse": { state: "0", attributes: {
        fuse_a: 20, valid: true, phases: [phase(1, -10), phase(2, -3.2), phase(3, null)] } } } };
      page._view = "advanced";
      const box = document.createElement("div");
      const read = (html, what) => {
        box.innerHTML = html;
        return [...box.querySelectorAll(what)].map((b) => b.textContent);
      };
      const t = page._t();
      return [read(page._fuseRow(t, true), ".phase b"), read(page._loadBalanceCard(t), ".tile b")];
    }""")
    assert texts == [["0.0 A", "0.0 A", "–"]] * 2
