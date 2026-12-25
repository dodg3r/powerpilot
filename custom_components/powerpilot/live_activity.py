"""Live activities on the phone's lock screen (pure, v0.101.0).

An iPhone Live Activity or an Android live update (an ongoing notification
with a progress bar) that the Home Assistant mobile app keeps up to date
while something goes on. PowerPilot sends a normal ``notify.mobile_app_*``
call with ``live_update`` and a fixed ``tag``; the same tag again updates
the card, ``clear_notification`` with the tag ends it. iPhone needs iOS 17.2
and Home Assistant 2026.7 or later; iOS ends a card after at most 8 hours
and throttles frequent updates.

What is shown (each behind a ``switch.powerpilot_live_<case>``):

- ``live_charging`` (on): an EV charger charges, one card per charger, from
  the start until the car is full or unplugged.
- ``live_charging_waiting`` (off): the card starts already when the car is
  plugged in and waits for its charge plan, and says when charging begins.
- ``live_battery`` (on): the home battery sells to the grid or charges from
  the grid. It only shows what the battery does; PowerPilot never commands
  the battery.
- ``live_heat_pump_eco`` (off): a heat pump in Control is in Eco set by
  PowerPilot.
- ``live_only_home`` (on): a card starts only while the phone is at home
  (its ``device_tracker``); a card already shown follows to the end.

The cards go to the phones picked for the notifications. Like EV Smart
Charger's, a card is pushed only when something worth it changes: what it
shows (kind, target, ready time, plan) at most every 30 s, the level in 5 %
steps or new numbers at most every 5 min. A card that ends is held a short
while (the car may pause), and a new one for the same tag waits 2 min.
No "cheap / expensive" words: the prices are numbers only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

LIVE_CHARGING = "live_charging"
LIVE_CHARGING_WAITING = "live_charging_waiting"
LIVE_BATTERY = "live_battery"
LIVE_HEAT_PUMP_ECO = "live_heat_pump_eco"
LIVE_ONLY_HOME = "live_only_home"
LIVE_SETTINGS = {
    LIVE_CHARGING: True,
    LIVE_CHARGING_WAITING: False,
    LIVE_BATTERY: True,
    LIVE_HEAT_PUMP_ECO: False,
    LIVE_ONLY_HOME: True,
}

KIND_CHARGING = "charging"
KIND_WAITING = "waiting"
KIND_BATTERY_SELL = "battery_sell"
KIND_BATTERY_GRID = "battery_grid"
KIND_ECO = "eco"

TAG_PREFIX = "powerpilot_"
BATTERY_TAG = f"{TAG_PREFIX}battery"

MIN_TRANSITION_S = 30.0      # what the card shows changed
MIN_UPDATE_S = 300.0         # new numbers / level only this often
SOC_STEP = 5.0               # level steps that are worth a push
RESTART_COOLDOWN_S = 120.0   # after a card ended, before a new one
END_GRACE_S = 90.0           # a charger pausing keeps its card this long
BATTERY_END_GRACE_S = 180.0  # the battery's power swings more
BATTERY_START_W = 300.0      # selling / grid charging from this power
BATTERY_STOP_W = 100.0       # ... and until it falls below this

COLORS = {
    KIND_CHARGING: "#4CAF50",
    KIND_WAITING: "#3B82F6",
    KIND_BATTERY_SELL: "#14B8A6",
    KIND_BATTERY_GRID: "#3B82F6",
    KIND_ECO: "#F59E0B",
}
ICONS = {
    KIND_CHARGING: "mdi:ev-station",
    KIND_WAITING: "mdi:ev-station",
    KIND_BATTERY_SELL: "mdi:home-battery",
    KIND_BATTERY_GRID: "mdi:home-battery",
    KIND_ECO: "mdi:heat-pump",
}
BACKGROUND = "#101820"
TEXT_COLOR = "#FFFFFF"
PANEL_URL = "/powerpilot"

TEXTS = {
    "en": {
        "charging": "{name} charging",
        "waiting": "{name} waiting for the charge plan",
        "plugged": "Plugged in",
        "ready": "ready {time}",
        "plan": "Charge plan {window}",
        "starts": "Charges {window}",
        "battery_sell": "Battery selling",
        "battery_grid": "Battery charging from the grid",
        "to_grid": "{kw} to the grid",
        "plan_until": "As planned until {time}",
        "eco": "{name} in Eco",
        "eco_window": "Eco {window} as planned",
        "kwh_price": "{price} kr/kWh",
    },
    "sv": {
        "charging": "{name} laddar",
        "waiting": "{name} väntar på laddplanen",
        "plugged": "Inkopplad",
        "ready": "klar {time}",
        "plan": "Laddplan {window}",
        "starts": "Laddar {window}",
        "battery_sell": "Batteriet säljer",
        "battery_grid": "Batteriet laddar från nätet",
        "to_grid": "{kw} till nätet",
        "plan_until": "Enligt planen till {time}",
        "eco": "{name} kör Eco",
        "eco_window": "Eco {window} enligt planen",
        "kwh_price": "{price} kr/kWh",
    },
}


@dataclass
class ChargerLive:
    """One EV charger as the live card sees it (local times)."""

    slug: str
    name: str
    charging: bool
    connected: bool
    car: str | None = None
    power_w: float | None = None
    soc: float | None = None
    target: float | None = None
    deadline: datetime | None = None
    planned: list[datetime] = field(default_factory=list)
    price: float | None = None
    step_min: int = 60               # what ``planned`` counts in (v0.128.0)


@dataclass
class BatteryLive:
    """The house and the battery plan's hours ahead (+ battery = charging,
    + grid = import)."""

    battery_w: float | None
    grid_w: float | None
    solar_w: float | None = None
    house_w: float | None = None
    soc: float | None = None
    plan_action: str | None = None      # the plan's action this hour
    plan_until: datetime | None = None  # when that action ends
    buy_price: float | None = None
    sell_price: float | None = None


@dataclass
class EcoLive:
    slug: str
    name: str
    on: bool                         # Eco set by PowerPilot (Control) and seen
    hours: list[datetime] = field(default_factory=list)   # the Eco hours
    now: datetime | None = None
    price: float | None = None


@dataclass
class Card:
    tag: str
    kind: str
    title: str
    message: str
    critical: str
    signature: tuple
    progress: int | None = None
    when: datetime | None = None
    soc: float | None = None
    grace_s: float = END_GRACE_S


@dataclass
class Push:
    tag: str
    action: str                      # start / update / clear
    card: Card | None = None


def _num(value: float, decimals: int, lang: str) -> str:
    text = f"{value:.{decimals}f}"
    return text.replace(".", ",") if lang == "sv" else text


def _hm(moment: datetime) -> str:
    return f"{moment.hour:02d}:{moment.minute:02d}"


def _window(
    starts: list[datetime], now: datetime | None = None, step_min: int = 60
) -> str | None:
    """The first run of whole hours ahead, e.g. ``01–05``, or of quarters
    (``step_min`` 15), e.g. ``01:15–04:30``."""
    step = timedelta(minutes=step_min)
    hours = sorted(s for s in starts if now is None or s + step > now)
    if not hours:
        return None
    first = end = hours[0]
    for start in hours[1:]:
        if start != end + step:
            break
        end = start
    end += step
    if first.minute or end.minute:
        return f"{_hm(first)}–{_hm(end)}"
    return f"{first.hour:02d}–{end.hour:02d}"


def _pct(value: float | None) -> int | None:
    if value is None:
        return None
    return int(round(max(0.0, min(100.0, value))))


def charger_card(c: ChargerLive, now: datetime, settings: dict, lang: str) -> Card | None:
    t = TEXTS.get(lang, TEXTS["en"])
    name = c.car or c.name
    soc = _pct(c.soc)
    target = _pct(c.target)
    level = None
    if soc is not None:
        level = f"{soc} %" + (f" → {target} %" if target is not None else "")
    ready = t["ready"].format(time=_hm(c.deadline)) if c.deadline else None
    window = _window(c.planned, now, c.step_min)
    tag = f"{TAG_PREFIX}{c.slug}"
    if c.charging and settings.get(LIVE_CHARGING):
        kw = f"{_num(c.power_w / 1000, 1, lang)} kW" if c.power_w else None
        parts = [p for p in (kw, level, ready) if p]
        if window:
            parts.append(t["plan"].format(window=window))
        if c.price is not None:
            parts.append(t["kwh_price"].format(price=_num(c.price, 2, lang)))
        return Card(
            tag=tag, kind=KIND_CHARGING, title=t["charging"].format(name=name),
            message=" · ".join(parts) or t["charging"].format(name=name),
            critical=f"{soc} %" if soc is not None else (kw or ""),
            signature=(KIND_CHARGING, target, c.deadline, window),
            progress=soc, when=c.deadline, soc=c.soc,
        )
    waiting = c.connected and not c.charging and window is not None
    if waiting and settings.get(LIVE_CHARGING) and settings.get(LIVE_CHARGING_WAITING):
        first = min(s for s in c.planned if s + timedelta(minutes=c.step_min) > now)
        parts = [p for p in (t["plugged"], level, ready) if p]
        parts.append(t["starts"].format(window=window))
        return Card(
            tag=tag, kind=KIND_WAITING, title=t["waiting"].format(name=name),
            message=" · ".join(parts), critical=_hm(first),
            signature=(KIND_WAITING, target, c.deadline, window),
            progress=soc, when=first if first > now else None, soc=c.soc,
        )
    return None


def battery_flow(b: BatteryLive) -> tuple[float, float]:
    """(sold from the battery, charged from the grid) in W. The house takes
    the solar first; the battery's export is what is sold beyond the solar
    left after the house, its grid charging what the solar left does not
    cover (``energy_flow.split``)."""
    if b.battery_w is None or b.grid_w is None:
        return 0.0, 0.0
    solar_left = max(0.0, (b.solar_w or 0.0) - (b.house_w or 0.0))
    if b.battery_w < 0:
        export = max(0.0, -b.grid_w)
        return min(-b.battery_w, max(0.0, export - solar_left)), 0.0
    if b.battery_w > 0 and b.grid_w > 0:
        return 0.0, min(b.grid_w, max(0.0, b.battery_w - solar_left))
    return 0.0, 0.0


def battery_card(b: BatteryLive, settings: dict, lang: str, showing: str | None = None) -> Card | None:
    """The battery's card; ``showing`` is the kind on screen now, which holds
    down to ``BATTERY_STOP_W``."""
    if not settings.get(LIVE_BATTERY):
        return None
    t = TEXTS.get(lang, TEXTS["en"])
    sold, from_grid = battery_flow(b)

    def on(kind: str, watts: float) -> bool:
        return watts >= (BATTERY_STOP_W if showing == kind else BATTERY_START_W)

    soc = _pct(b.soc)
    if on(KIND_BATTERY_SELL, sold):
        kind, watts, price, plan = KIND_BATTERY_SELL, sold, b.sell_price, ("sell",)
        parts = [t["to_grid"].format(kw=f"{_num(sold / 1000, 1, lang)} kW")]
    elif on(KIND_BATTERY_GRID, from_grid):
        kind, watts, price, plan = KIND_BATTERY_GRID, from_grid, b.buy_price, ("charge",)
        parts = [f"{_num(from_grid / 1000, 1, lang)} kW"]
    else:
        return None
    if price is not None:
        parts.append(t["kwh_price"].format(price=_num(price, 2, lang)))
    until = b.plan_until if b.plan_action in plan else None
    if until is not None:
        parts.append(t["plan_until"].format(time=_hm(until)))
    return Card(
        tag=BATTERY_TAG, kind=kind, title=t[kind], message=" · ".join(parts),
        critical=f"{soc} %" if soc is not None else f"{_num(watts / 1000, 1, lang)} kW",
        signature=(kind, until), progress=soc, when=until, soc=b.soc,
        grace_s=BATTERY_END_GRACE_S,
    )


def eco_card(e: EcoLive, settings: dict, lang: str) -> Card | None:
    if not (e.on and settings.get(LIVE_HEAT_PUMP_ECO)):
        return None
    t = TEXTS.get(lang, TEXTS["en"])
    window = _window(e.hours, e.now)
    until = None
    if e.now is not None:
        hours = set(e.hours)
        end = e.now.replace(minute=0, second=0, microsecond=0)
        if end in hours:
            while end + timedelta(hours=1) in hours:
                end += timedelta(hours=1)
            until = end + timedelta(hours=1)
    parts = [t["eco_window"].format(window=window)] if window else []
    if e.price is not None:
        parts.append(t["kwh_price"].format(price=_num(e.price, 2, lang)))
    return Card(
        tag=f"{TAG_PREFIX}eco_{e.slug}", kind=KIND_ECO, title=t["eco"].format(name=e.name),
        message=" · ".join(parts) or "Eco", critical="Eco",
        signature=(KIND_ECO, until), when=until,
    )


def cards(
    now: datetime,
    chargers: list[ChargerLive],
    battery: BatteryLive | None,
    pumps: list[EcoLive],
    settings: dict,
    lang: str,
    showing: dict[str, str] | None = None,
) -> list[Card]:
    """Every card that should be on the phones now."""
    out = [c for c in (charger_card(x, now, settings, lang) for x in chargers) if c]
    if battery is not None:
        card = battery_card(battery, settings, lang, (showing or {}).get(BATTERY_TAG))
        if card:
            out.append(card)
    out += [c for c in (eco_card(x, settings, lang) for x in pumps) if c]
    return out


@dataclass
class _Open:
    card: Card
    pushed: float
    gone_since: float | None = None


class LivePhone:
    """What one phone shows, and what to push to it next."""

    def __init__(self) -> None:
        self.open: dict[str, _Open] = {}
        self.ended: dict[str, float] = {}

    def showing(self) -> dict[str, str]:
        return {tag: o.card.kind for tag, o in self.open.items()}

    def step(
        self, wanted: list[Card], mono: float, home: bool | None, only_home: bool,
        hold_start: bool = False,
    ) -> list[Push]:
        """``hold_start`` (v0.118.0): start no new card now (a quiet night on
        a phone where a start always sounds); those shown go on."""
        pushes: list[Push] = []
        by_tag = {c.tag: c for c in wanted}
        for tag, o in list(self.open.items()):
            if tag in by_tag:
                o.gone_since = None
                continue
            if o.gone_since is None:
                o.gone_since = mono
            if mono - o.gone_since >= o.card.grace_s:
                del self.open[tag]
                self.ended[tag] = mono
                pushes.append(Push(tag, "clear"))
        for tag, card in by_tag.items():
            o = self.open.get(tag)
            if o is None:
                if hold_start or only_home and home is False:
                    continue
                ended = self.ended.get(tag)
                if ended is not None and mono - ended < RESTART_COOLDOWN_S:
                    continue
                self.open[tag] = _Open(card, mono)
                pushes.append(Push(tag, "start", card))
                continue
            since = mono - o.pushed
            changed = card.signature != o.card.signature
            if changed and since >= MIN_TRANSITION_S:
                pushed = True
            elif since >= MIN_UPDATE_S and (
                card.message != o.card.message or card.critical != o.card.critical
                or _soc_moved(o.card.soc, card.soc)
            ):
                pushed = True
            else:
                pushed = False
            if pushed:
                o.card, o.pushed = card, mono
                pushes.append(Push(tag, "update", card))
        return pushes

    def clear_all(self, mono: float) -> list[Push]:
        pushes = [Push(tag, "clear") for tag in self.open]
        for tag in self.open:
            self.ended[tag] = mono
        self.open.clear()
        return pushes


def _soc_moved(before: float | None, now: float | None) -> bool:
    if before is None or now is None:
        return before != now
    return abs(now - before) >= SOC_STEP


def payload(push: Push, extra: dict | None = None) -> dict:
    """The ``notify.mobile_app_*`` service data for a push; ``extra``: more
    for its ``data`` (``quiet.silent_data``)."""
    if push.action == "clear" or push.card is None:
        return {"message": "clear_notification", "data": {"tag": push.tag}}
    card = push.card
    color = COLORS.get(card.kind, "#4CAF50")
    data: dict = {
        "tag": card.tag,
        "live_update": True,
        "critical_text": card.critical,
        "notification_icon": ICONS.get(card.kind, "mdi:flash"),
        "notification_icon_color": color,
        "color": color,
        "background_color": BACKGROUND,
        "text_color": TEXT_COLOR,
        "url": PANEL_URL,
        "clickAction": PANEL_URL,
        "alert_once": True,
        "sticky": True,
    }
    if card.progress is not None:
        data.update({
            "progress": card.progress,
            "progress_max": 100,
            "progress_bar_color": color,
            "progress_bar_direction": "decreasing" if card.kind == KIND_BATTERY_SELL else "increasing",
        })
    if card.when is not None:
        data["chronometer"] = True
        data["when"] = int(card.when.timestamp())
    if push.action == "update":
        data["silent"] = True
    data.update(extra or {})
    return {"title": card.title, "message": card.message, "data": data}


def tracker_of(service: str) -> str:
    """The phone's ``device_tracker`` from its notify service."""
    return "device_tracker." + service.removeprefix("notify.").removeprefix("mobile_app_")
