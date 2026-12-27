"""Notifications to the Home Assistant mobile app (pure, v0.22.0).

(Not called notify.py: that name is a notify platform to Home Assistant.)

Like EV Smart Charger's notifications, for what is worth knowing when away
from the page. Each kind can be turned off
(``switch.powerpilot_notify_<event>``); the phones are picked under
Configure -> Notifications. ``Notifier.check`` looks at what the hub saw
this round and returns the notices to send; it remembers what it already
said, so nothing is sent twice and nothing is sent for the state found at
start.

- ``charging``: an EV charger started or stopped charging (held for 60 s,
  at most every 10 min per charger).
- ``target_reached``: the car reached its target before its ready time.
- ``target_risk``: the planned hours before the ready time can not give the
  car what it misses (at least 1 kWh short), once per ready time.
- ``plug_in``: from 20:00, the car is needed by a ready time within a day,
  misses energy and is not plugged in (chargers with a status sensor),
  once per day.
- ``hard_trip``: a phase went above the hard limit and the chargers were
  stopped (at most every 10 min). Since v0.75.0 only when a charger PowerPilot
  controls was charging (load balancing set to adjust); names the phase and
  its current.
- ``fuse_overload`` (v0.75.0): a phase went above the hard limit but no
  charger was stopped: none was charging, or the ones charging are not
  PowerPilot's to lower (Read / Shadow, or load balancing display only).
  Load balancing could not bring the phase down. Shares the 10 min gap with
  ``hard_trip``.
- ``prices_missing``: from 15:00 tomorrow's prices are still missing, once
  per day.
- ``battery_plan`` (v0.26.0): the battery plan's decision for now changed
  (Shadow), held 2 min, at most every 10 min (a change held back is sent
  when the gap is over, if it still holds). Says what the battery does now
  and when the plan changes next, so it can be checked by hand.
- ``battery_mismatch`` (v0.26.0): the battery has not done what the plan
  wants for 10 min, once per plan decision.
- ``battery_state`` (v0.26.0, off by default): the battery itself started
  charging / discharging / went idle, held 2 min, at most every 10 min.
- ``heat_pump_eco`` (v0.37.0): Control sent Eco to a heat pump and the Eco
  entity did not follow after the retries (``Notifier.eco_failed``, sent by
  the hub when ``EcoControl.failed`` is set).
- ``charger_no_response`` (v0.63.0): Control pressed an EV charger's start
  or stop button three times and the charger's status / power did not
  follow (``Notifier.charger_failed``, sent by the hub when
  ``ChargerMemory.failed`` is set).
- ``monthly_report`` (v0.85.0): on the 1st from 08:00, what PowerPilot saved
  last month in all and per device, and what the solar was worth
  (``Notifier.monthly_report``, sent by the hub, once per month).
- ``heat_pump_power`` (v0.39.0): Control turned a heat pump off outside its
  run hours and the on / off entity did not follow after the retries
  (``Notifier.power_failed``).

- ``health`` (v0.118.0): the health card turned red (``health.HealthWatch``),
  with what is wrong; once per fault, again only when it was gone and came
  back (``Notifier.health``, sent by the hub).

``RecentNotices`` (v0.27.0) keeps the latest notices of the kinds that are
on, newest first, so a missed one can be read again on the page.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

EVENT_CHARGING = "charging"
EVENT_TARGET_REACHED = "target_reached"
EVENT_TARGET_RISK = "target_risk"
EVENT_PLUG_IN = "plug_in"
EVENT_HARD_TRIP = "hard_trip"
EVENT_PRICES_MISSING = "prices_missing"
EVENT_BATTERY_PLAN = "battery_plan"
EVENT_BATTERY_MISMATCH = "battery_mismatch"
EVENT_BATTERY_STATE = "battery_state"
EVENT_HEAT_PUMP_ECO = "heat_pump_eco"
EVENT_HEAT_PUMP_POWER = "heat_pump_power"
EVENT_CHARGER_NO_RESPONSE = "charger_no_response"
EVENT_FUSE_OVERLOAD = "fuse_overload"
EVENT_MONTHLY_REPORT = "monthly_report"
EVENT_HEALTH = "health"
EVENTS = (
    EVENT_CHARGING, EVENT_TARGET_REACHED, EVENT_TARGET_RISK,
    EVENT_PLUG_IN, EVENT_HARD_TRIP, EVENT_PRICES_MISSING,
    EVENT_BATTERY_PLAN, EVENT_BATTERY_MISMATCH, EVENT_BATTERY_STATE,
    EVENT_HEAT_PUMP_ECO, EVENT_HEAT_PUMP_POWER, EVENT_CHARGER_NO_RESPONSE,
    EVENT_FUSE_OVERLOAD, EVENT_MONTHLY_REPORT, EVENT_HEALTH,
)
# Kinds that start switched off (the battery itself flips often on its own).
EVENTS_OFF_BY_DEFAULT = (EVENT_BATTERY_STATE,)

CHARGING_HOLD_S = 60.0
CHARGING_GAP_S = 600.0
HARD_TRIP_GAP_S = 600.0
RISK_MIN_KWH = 1.0
PLUG_IN_HOUR = 20
PRICES_HOUR = 15
BATTERY_HOLD_S = 120.0
BATTERY_GAP_S = 600.0
MISMATCH_S = 600.0
BATTERY_ACTIVE_W = 100.0       # below this the battery counts as idle

# What the battery itself does, from its power (+ = charging).
STATE_CHARGING = "charging"
STATE_DISCHARGING = "discharging"
STATE_IDLE = "idle"

# The plan's actions (planner.py) and the states that follow them.
_PLAN_OK = {
    "charge": (STATE_CHARGING,),
    "solar": (STATE_CHARGING, STATE_IDLE),   # the sun may give less than forecast
    "discharge": (STATE_DISCHARGING,),
    "sell": (STATE_DISCHARGING,),   # v0.43.0: selling to the grid
    "idle": (STATE_IDLE,),
}

ACTIONS = {
    "en": {"charge": "charge from the grid", "solar": "charge from solar",
           "discharge": "cover the house", "sell": "sell to the grid", "idle": "rest"},
    "sv": {"charge": "ladda från nätet", "solar": "ladda från solen",
           "discharge": "täcka huset", "sell": "sälja till nätet", "idle": "vila"},
}
REASONS = {
    "en": {"cheap_hour": "cheap hour", "solar_surplus": "solar surplus",
           "expensive_hour": "expensive hour", "hold": "saving for pricier hours",
           "battery_low": "battery at its lowest level", "battery_full": "battery full",
           "cycle_limit": "the day's cycles are used up",
           "sell_hour": "selling pays more than keeping it"},
    "sv": {"cheap_hour": "billig timme", "solar_surplus": "solöverskott",
           "expensive_hour": "dyr timme", "hold": "sparas till dyrare timmar",
           "battery_low": "batteriet på lägsta nivån", "battery_full": "batteriet fullt",
           "cycle_limit": "dagens cykler är förbrukade",
           "sell_hour": "det lönar sig mer att sälja än att spara"},
}
STATES = {
    "en": {STATE_CHARGING: "charging", STATE_DISCHARGING: "discharging", STATE_IDLE: "idle"},
    "sv": {STATE_CHARGING: "laddar", STATE_DISCHARGING: "laddar ur", STATE_IDLE: "vilar"},
}

# The red findings of ``health.check`` in a notice; the page says more.
HEALTH_TEXTS = {
    "en": {
        "entity_missing": "{name} is missing in Home Assistant.",
        "entity_unavailable": "The price sensor {name} does not answer.",
        "prices_missing": "There is no price for the hour now.",
        "phase_frozen": "The main fuse's reading stands still ({phases}).",
        "no_power_entity": "{device}: no on / off entity is picked.",
        "no_eco_entity": "{device}: no Eco entity is picked.",
        "wrong_unit": "{name} has the wrong unit ({unit}, needs {needs}).",
        "failing": "{area} keeps failing.",
    },
    "sv": {
        "entity_missing": "{name} saknas i Home Assistant.",
        "entity_unavailable": "Prissensorn {name} svarar inte.",
        "prices_missing": "Det finns inget pris för timmen nu.",
        "phase_frozen": "Huvudsäkringens mätvärde står still ({phases}).",
        "no_power_entity": "{device}: ingen på/av-entitet är vald.",
        "no_eco_entity": "{device}: ingen Eco-entitet är vald.",
        "wrong_unit": "{name} har fel enhet ({unit}, behöver {needs}).",
        "failing": "{area} fallerar.",
    },
}
# The parts of PowerPilot that can keep failing (``problems.py``), named as
# on the page (``text.js`` health.areas).
HEALTH_AREAS = {
    "en": {
        "prices": "Reading the prices",
        "grid_meters": "Reading the grid's energy meters",
        "energy_meters": "Reading the solar and battery meters",
        "meter_watch": "Watching the energy meters",
        "solar": "Solar surplus",
        "schedule": "The schedule of {device}",
        "cars": "Car selection",
        "ev": "EV charging",
        "ev_sessions": "Charging sessions",
        "battery_plan": "The battery plan",
        "eco": "Heat pump Eco",
        "eco_estimate": "Eco's estimate",
        "day_log": "The day log",
        "notices": "Notices",
        "solar_learning": "Solar learning",
        "savings": "Booking the savings",
        "month_notice": "The monthly report notice",
        "backfill": "Correcting hours from the statistics",
        "solar_history": "Solar learning from the history",
        "logbook": "Writing to the logbook",
        "notify": "Sending to {service}",
        "live": "Live activities on {service}",
        "live_activities": "Live activities",
        "eco_learning": "Learning from the heat pump",
        "health_notice": "The health notification",
    },
    "sv": {
        "prices": "Prisläsningen",
        "grid_meters": "Läsningen av nätets energimätare",
        "energy_meters": "Läsningen av sol- och batterimätarna",
        "meter_watch": "Bevakningen av energimätarna",
        "solar": "Solöverskottet",
        "schedule": "Schemat för {device}",
        "cars": "Bilvalet",
        "ev": "Elbilsladdningen",
        "ev_sessions": "Laddsessionerna",
        "battery_plan": "Batteriplanen",
        "eco": "Värmepumpens Eco",
        "eco_estimate": "Eco-uppskattningen",
        "day_log": "Dagloggen",
        "notices": "Notiserna",
        "solar_learning": "Solinlärningen",
        "savings": "Bokföringen av besparingar",
        "month_notice": "Månadsrapportens notis",
        "backfill": "Rättningen av timmar från statistiken",
        "solar_history": "Solinlärningen från historiken",
        "logbook": "Skrivningen till loggboken",
        "notify": "Utskicket till {service}",
        "live": "Live-aktiviteterna på {service}",
        "live_activities": "Live-aktiviteterna",
        "eco_learning": "Inlärningen från värmepumpen",
        "health_notice": "Hälsonotisen",
    },
}

TEXTS = {
    "en": {
        "started": ("{name}: charging started", "Charging started at {kw} kW."),
        "stopped": ("{name}: charging stopped", "Charged {kwh} kWh today."),
        EVENT_TARGET_REACHED: ("{name}: car ready", "{car} reached {target} % before {ready}."),
        "target_finished": ("{name}: charging complete", "{car} is fully charged: it takes no more power."),
        EVENT_TARGET_RISK: ("{name}: target at risk",
                            "{car} may not reach {target} % by {ready}: about {short} kWh short."),
        EVENT_PLUG_IN: ("{name}: plug in the car", "{car} needs {kwh} kWh by {ready} and is not plugged in."),
        EVENT_HARD_TRIP: ("Main fuse: chargers stopped",
                          "{phase} reached {current} A, above the hard limit ({amps} A). The chargers were stopped."),
        EVENT_FUSE_OVERLOAD: ("Main fuse: phase above the limit",
                              "{phase} reached {current} A, above the hard limit ({amps} A). "
                              "No charger was charging, so load balancing had nothing to lower. "
                              "Something else in the house is drawing a lot on that phase."),
        "fuse_overload_read": ("Main fuse: phase above the limit",
                               "{phase} reached {current} A, above the hard limit ({amps} A). "
                               "Load balancing could not lower it: the chargers charging now are not "
                               "controlled by PowerPilot (Read / Shadow, or load balancing display only)."),
        EVENT_PRICES_MISSING: ("Prices missing", "Tomorrow's electricity prices have not arrived yet."),
        EVENT_BATTERY_PLAN: ("Battery: {action}", "The plan wants the battery to {action} now ({reason}{price}). {now} {check}{next}"),
        EVENT_BATTERY_MISMATCH: ("Battery: not following the plan",
                                 "Since {since}, the battery has been {state}{power}{soc}, but the plan wants it to {action}."),
        EVENT_BATTERY_STATE: ("Battery: {state}", "The battery is {state}{power}{soc}."),
        EVENT_HEAT_PUMP_ECO: ("{name}: Eco could not be set",
                              "PowerPilot tried {tries} times to set {entity} to Eco, but it did not change. Check the heat pump's integration."),
        EVENT_HEAT_PUMP_POWER: ("{name}: could not be turned off",
                                "PowerPilot tried {tries} times to turn off {entity} outside the run hours, but it did not change. Check the heat pump's integration."),
        "heat_pump_eco_back": ("{name}: still in Eco",
                               "PowerPilot tried {tries} times to take {entity} out of Eco after the Eco hours, but it did not change. Check the heat pump's integration."),
        "charger_no_start": ("{name}: charging did not start",
                             "PowerPilot pressed start {tries} times, but the charger's status and power did not show charging. It is not pressed again until the charger's status changes. Check the charger and the car."),
        "charger_no_stop": ("{name}: charging did not stop",
                            "PowerPilot pressed stop {tries} times, but the charger's status and power still show charging. It is not pressed again until the charger's status changes. Check the charger."),
        "heat_pump_power_back": ("{name}: could not be turned on",
                                 "PowerPilot tried {tries} times to turn {entity} on again for a run hour, but it did not change. Check the heat pump."),
        EVENT_MONTHLY_REPORT: ("{month}: PowerPilot saved {total} kr", "{parts}"),
        EVENT_HEALTH: ("Something is wrong", "{what} Read more in PowerPilot under Settings → Maintenance."),
        "month_nothing": "Nothing to count yet.",
        "month_battery": "Home battery {kr} kr",
        "month_shadow": "{name} would have saved {kr} kr (Shadow)",
        "month_estimate": " (estimate)",
        "month_solar": "The solar energy was worth {kr} kr.",
        "now": "The battery is {state}{power}{soc}.",
        "match": "That matches.",
        "nomatch": "Check that it follows the plan.",
        "next": " Next change at {at}: {action}.",
        "windows": " It does so {windows}.",
        "price": ", {price} kr/kWh",
    },
    "sv": {
        "started": ("{name}: laddningen startade", "Laddningen startade med {kw} kW."),
        "stopped": ("{name}: laddningen stoppade", "Laddat {kwh} kWh i dag."),
        EVENT_TARGET_REACHED: ("{name}: bilen är klar", "{car} nådde {target} % före {ready}."),
        "target_finished": ("{name}: laddningen är klar", "{car} är fulladdad och tar inte emot mer ström."),
        EVENT_TARGET_RISK: ("{name}: målet kanske inte nås i tid",
                            "{car} kanske inte når {target} % till {ready}: det fattas ungefär {short} kWh."),
        EVENT_PLUG_IN: ("{name}: koppla in bilen", "{car} behöver {kwh} kWh till {ready} och är inte inkopplad."),
        EVENT_HARD_TRIP: ("Huvudsäkring: laddarna stoppade",
                          "{phase} nådde {current} A, över den hårda gränsen ({amps} A). Laddarna stoppades."),
        EVENT_FUSE_OVERLOAD: ("Huvudsäkring: fas över gränsen",
                              "{phase} nådde {current} A, över den hårda gränsen ({amps} A). "
                              "Ingen laddare laddade, så lastbalanseringen hade inget att sänka. "
                              "Något annat i huset drar mycket på den fasen."),
        "fuse_overload_read": ("Huvudsäkring: fas över gränsen",
                               "{phase} nådde {current} A, över den hårda gränsen ({amps} A). "
                               "Lastbalanseringen kunde inte sänka effekten: laddarna som laddar nu "
                               "styrs inte av PowerPilot (Läsa / Skugga, eller lastbalansering som bara visar)."),
        EVENT_PRICES_MISSING: ("Priser saknas", "Morgondagens elpriser har inte kommit än."),
        EVENT_BATTERY_PLAN: ("Batteri: {action}", "Planen vill att batteriet ska {action} nu ({reason}{price}). {now} {check}{next}"),
        EVENT_BATTERY_MISMATCH: ("Batteri: följer inte planen",
                                 "Sedan {since} {state} batteriet{power}{soc}, men planen vill att det ska {action}."),
        EVENT_BATTERY_STATE: ("Batteri: {state}", "Batteriet {state}{power}{soc}."),
        EVENT_HEAT_PUMP_ECO: ("{name}: Eco gick inte att sätta",
                              "PowerPilot försökte {tries} gånger ställa {entity} på Eco, men den ändrades inte. Kontrollera värmepumpens integration."),
        EVENT_HEAT_PUMP_POWER: ("{name}: gick inte att stänga av",
                                "PowerPilot försökte {tries} gånger stänga av {entity} utanför drifttimmarna, men den ändrades inte. Kontrollera värmepumpens integration."),
        "heat_pump_eco_back": ("{name}: står kvar i Eco",
                               "PowerPilot försökte {tries} gånger ta {entity} ur Eco efter Eco-timmarna, men den ändrades inte. Kontrollera värmepumpens integration."),
        "charger_no_start": ("{name}: laddningen startade inte",
                             "PowerPilot tryckte på start {tries} gånger, men laddarens status och effekt visade ingen laddning. Den trycks inte igen förrän laddarens status ändras. Kontrollera laddaren och bilen."),
        "charger_no_stop": ("{name}: laddningen stoppade inte",
                            "PowerPilot tryckte på stopp {tries} gånger, men laddarens status och effekt visar fortfarande laddning. Den trycks inte igen förrän laddarens status ändras. Kontrollera laddaren."),
        "heat_pump_power_back": ("{name}: gick inte att slå på",
                                 "PowerPilot försökte {tries} gånger slå på {entity} igen till en drifttimme, men den ändrades inte. Kontrollera värmepumpen."),
        EVENT_MONTHLY_REPORT: ("{month}: PowerPilot sparade {total} kr", "{parts}"),
        EVENT_HEALTH: ("Något är fel", "{what} Läs mer i PowerPilot under Inställningar → Underhåll."),
        "month_nothing": "Inget att räkna än.",
        "month_battery": "Hembatteri {kr} kr",
        "month_shadow": "{name} hade sparat {kr} kr (Skugga)",
        "month_estimate": " (uppskattat)",
        "month_solar": "Solelen var värd {kr} kr.",
        "now": "Batteriet {state}{power}{soc}.",
        "match": "Det stämmer.",
        "nomatch": "Kontrollera att batteriet följer planen.",
        "next": " Nästa ändring kl. {at}: {action}.",
        "windows": " Det sker kl. {windows}.",
        "price": ", {price} kr/kWh",
    },
}


@dataclass
class ChargerView:
    """What the hub saw for one charger this round."""

    slug: str
    name: str
    charging: bool
    power_w: float | None = None
    charged_today_kwh: float | None = None
    car: str | None = None
    target: float | None = None
    deadline: datetime | None = None       # the ready time, local
    reached: bool = False                  # target reached for this deadline
    finished: bool = False                 # full by the charger's word, not by a level
    needed_kwh: float | None = None
    planned_kwh: float | None = None       # what the planned hours give
    connected: bool = True
    has_status: bool = False               # connected is only known then


@dataclass
class BatteryView:
    """What the hub saw for the home battery this round."""

    power_w: float | None = None           # + = charging
    soc: float | None = None
    action: str | None = None              # the plan's decision now (Shadow), else None
    reason: str | None = None
    price: float | None = None             # this hour's total price
    next_action: str | None = None         # the plan's next different decision
    next_at: datetime | None = None        # local
    # v0.67.0: ``action`` is the hour's decision; an hour planned on quarter
    # prices moves only in some quarters (``windows``, local) and rests in
    # the others (``quarter_action`` is the decision for the quarter now).
    quarter_action: str | None = None
    windows: list = field(default_factory=list)


def battery_state(power_w: float | None) -> str | None:
    if power_w is None:
        return None
    if power_w > BATTERY_ACTIVE_W:
        return STATE_CHARGING
    if power_w < -BATTERY_ACTIVE_W:
        return STATE_DISCHARGING
    return STATE_IDLE


def follows_plan(action: str | None, state: str | None) -> bool | None:
    """Does the battery do what the plan wants? None when unknown."""
    if action not in _PLAN_OK or state is None:
        return None
    return state in _PLAN_OK[action]


@dataclass
class HouseView:
    """What the hub saw this round."""

    now: datetime                          # local
    mono: float                            # monotonic seconds
    chargers: list[ChargerView] = field(default_factory=list)
    hard_trip: bool = False
    hard_limit_a: float | None = None
    # v0.75.0: the phase above the hard limit (1-3) and its current, whether
    # load balancing stopped a charger (Control, adjust, a charger charging)
    # and whether any charger was charging at all.
    trip_phase: int | None = None
    trip_current_a: float | None = None
    trip_stopped: bool = False
    trip_charging: bool = False
    has_price_sensor: bool = False
    tomorrow_prices: bool = True
    battery: BatteryView | None = None


@dataclass
class Notice:
    event: str
    title: str
    message: str


RECENT_KEPT = 30


class RecentNotices:
    """The latest notices, newest first, kept over a restart (v0.27.0)."""

    def __init__(self, kept: int = RECENT_KEPT) -> None:
        self.kept = kept
        self.items: list[dict] = []

    def add(
        self, when: datetime, notice: Notice, sent: bool, phone_off: bool = False
    ) -> None:
        """``phone_off`` (v0.43.0): not sent because its kind is turned off
        for the phones; it is kept here all the same."""
        self.items.insert(0, {
            "time": when.isoformat(),
            "event": notice.event,
            "title": notice.title,
            "message": notice.message,
            "sent": bool(sent),
            "phone_off": bool(phone_off),
        })
        del self.items[self.kept:]

    def dump(self) -> list[dict]:
        return [dict(item) for item in self.items]

    def load(self, data) -> None:
        """Put stored notices back; broken rows are left out."""
        if not isinstance(data, list):
            return
        items = []
        for row in data:
            if not isinstance(row, dict):
                continue
            try:
                datetime.fromisoformat(str(row.get("time")))
            except ValueError:
                continue
            if not row.get("title"):
                continue
            items.append({
                "time": str(row["time"]),
                "event": str(row.get("event") or ""),
                "title": str(row["title"]),
                "message": str(row.get("message") or ""),
                "sent": bool(row.get("sent")),
                "phone_off": bool(row.get("phone_off")),
            })
        self.items = items[: self.kept]


def _fmt(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "–"
    return f"{value:.{digits}f}"


@dataclass
class _ChargerMemory:
    said: bool | None = None               # the charging state last told (or found)
    pending: bool | None = None
    pending_since: float | None = None
    last_sent: float | None = None
    reached_for: datetime | None = None
    risk_for: datetime | None = None
    plug_in_day: date | None = None
    seen: bool = False                     # past the first round


@dataclass
class _Held:
    """A value told only once it has held for a while, with a gap between
    two notices. A change held back by the gap is told after it."""

    said: object = None
    found: bool = False
    pending: object = None
    pending_since: float | None = None
    last_sent: float | None = None

    def step(self, value, mono: float, hold: float, gap: float) -> bool:
        if not self.found:
            self.found, self.said = True, value
            return False
        if value == self.said:
            self.pending, self.pending_since = None, None
            return False
        if self.pending != value or self.pending_since is None:
            self.pending, self.pending_since = value, mono
        if mono - self.pending_since < hold:
            return False
        if self.last_sent is not None and mono - self.last_sent < gap:
            return False
        self.said, self.pending, self.pending_since = value, None, None
        self.last_sent = mono
        return True


MONTHS = {
    "en": ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"),
    "sv": ("Januari", "Februari", "Mars", "April", "Maj", "Juni", "Juli",
           "Augusti", "September", "Oktober", "November", "December"),
}


class Notifier:
    def __init__(self, language: str | None = "en") -> None:
        self.lang = "sv" if (language or "").lower().startswith("sv") else "en"
        self.texts = TEXTS[self.lang]
        self._plan = _Held()
        self._state = _Held()
        self._mismatch_since: float | None = None
        self._mismatch_at: datetime | None = None
        self._mismatch_told = False
        self._mismatch_action: str | None = None
        self._chargers: dict[str, _ChargerMemory] = {}
        self._trip = False
        self._trip_sent: float | None = None
        self._prices_day: date | None = None

    def _notice(self, event: str, key: str, **values) -> Notice:
        title, message = self.texts[key]
        message = " ".join(message.format(**values).split())
        return Notice(event, title.format(**values), message)

    def _num(self, value: float | None, digits: int = 1) -> str:
        text = _fmt(value, digits)
        return text.replace(".", ",") if self.lang == "sv" else text

    def _trip_notice(self, view: HouseView) -> Notice:
        """The hard limit was passed (v0.75.0): "chargers stopped" only when
        a charger was stopped, else the phase above the limit."""
        if view.trip_stopped:
            event, key = EVENT_HARD_TRIP, EVENT_HARD_TRIP
        elif view.trip_charging:
            event, key = EVENT_FUSE_OVERLOAD, "fuse_overload_read"
        else:
            event, key = EVENT_FUSE_OVERLOAD, EVENT_FUSE_OVERLOAD
        phase = f"L{view.trip_phase}" if view.trip_phase else (
            "En fas" if self.lang == "sv" else "A phase")
        return self._notice(event, key, phase=phase,
                            current=self._num(view.trip_current_a),
                            amps=self._num(view.hard_limit_a, 0))

    def eco_failed(self, name: str, entity: str, tries: int) -> Notice:
        """Control could not set a heat pump to Eco (v0.37.0)."""
        return self._notice(EVENT_HEAT_PUMP_ECO, EVENT_HEAT_PUMP_ECO,
                            name=name, entity=entity, tries=tries)

    def health(self, findings: list[dict], names: dict[str, str]) -> Notice:
        """The health turned red (v0.118.0): each fault in a sentence.
        ``names``: the devices' names by slug and the entities' by id."""
        texts, areas = HEALTH_TEXTS[self.lang], HEALTH_AREAS[self.lang]
        lines = []
        for f in findings:
            key, _, rest = str(f.get("area") or "").partition(":")
            area = areas.get(key, key).format(device=names.get(rest, rest), service=f"notify.{rest}")
            text = texts.get(f["code"], f["code"])
            lines.append(text.format(
                name=names.get(f.get("entity"), f.get("entity")),
                device=names.get(f.get("device"), f.get("device")),
                phases=", ".join(f.get("phases") or []), area=area,
                unit=f.get("unit"), needs=f.get("needs"),
            ))
        return self._notice(EVENT_HEALTH, EVENT_HEALTH, what=" ".join(lines))

    def monthly_report(self, report: dict) -> Notice:
        """Last month's savings (v0.85.0), ``month_report.month_summary``."""
        t = self.texts
        names = MONTHS[self.lang]
        try:
            year, month = (int(p) for p in report["month"].split("-"))
            label = f"{names[month - 1]} {year}"
        except (KeyError, TypeError, ValueError, IndexError):
            label = str(report.get("month"))
        kr = lambda v: self._num(v, 0)  # noqa: E731
        parts = []
        if report.get("battery") is not None:
            parts.append(t["month_battery"].format(kr=kr(report["battery"])))
        shadow = []
        for d in report.get("devices") or []:
            estimate = t["month_estimate"] if d.get("kind") == "heat_pump" else ""
            if abs(d.get("saving") or 0) >= 0.5:
                parts.append(f"{d['name']} {kr(d['saving'])} kr{estimate}")
            if abs(d.get("shadow") or 0) >= 0.5:
                shadow.append(t["month_shadow"].format(name=d["name"], kr=kr(d["shadow"])))
        text = ", ".join(parts) + "." if parts else t["month_nothing"]
        if shadow:
            text += " " + ". ".join(shadow) + "."
        if report.get("solar_value") is not None:
            text += " " + t["month_solar"].format(kr=kr(report["solar_value"]))
        return Notice(
            EVENT_MONTHLY_REPORT,
            t[EVENT_MONTHLY_REPORT][0].format(month=label, total=kr(report.get("total") or 0)),
            text,
        )

    def charger_failed(self, name: str, start: bool, tries: int) -> Notice:
        """Control's start / stop button got no answer (v0.63.0)."""
        return self._notice(EVENT_CHARGER_NO_RESPONSE,
                            "charger_no_start" if start else "charger_no_stop",
                            name=name, tries=tries)

    def eco_back_failed(self, name: str, entity: str, tries: int) -> Notice:
        """Control could not take a heat pump out of Eco (v0.41.1)."""
        return self._notice(EVENT_HEAT_PUMP_ECO, "heat_pump_eco_back",
                            name=name, entity=entity, tries=tries)

    def power_back_failed(self, name: str, entity: str, tries: int) -> Notice:
        """Control could not turn a heat pump on again (v0.41.1)."""
        return self._notice(EVENT_HEAT_PUMP_POWER, "heat_pump_power_back",
                            name=name, entity=entity, tries=tries)

    def power_failed(self, name: str, entity: str, tries: int) -> Notice:
        """Control could not turn a heat pump off (v0.39.0)."""
        return self._notice(EVENT_HEAT_PUMP_POWER, EVENT_HEAT_PUMP_POWER,
                            name=name, entity=entity, tries=tries)

    def check(self, view: HouseView) -> list[Notice]:
        out: list[Notice] = []
        for charger in view.chargers:
            out += self._charger(charger, view)
        # The hard limit: on the step up, not while it lasts.
        if view.hard_trip and not self._trip and (
            self._trip_sent is None or view.mono - self._trip_sent >= HARD_TRIP_GAP_S
        ):
            out.append(self._trip_notice(view))
            self._trip_sent = view.mono
        self._trip = view.hard_trip
        # Tomorrow's prices, once a day from 15:00.
        today = view.now.date()
        if (
            view.has_price_sensor and not view.tomorrow_prices
            and view.now.hour >= PRICES_HOUR and self._prices_day != today
        ):
            out.append(self._notice(EVENT_PRICES_MISSING, EVENT_PRICES_MISSING))
            self._prices_day = today
        if view.battery is not None:
            out += self._battery(view.battery, view)
        return out

    def _battery(self, b: BatteryView, view: HouseView) -> list[Notice]:
        out: list[Notice] = []
        state = battery_state(b.power_w)
        actions, states = ACTIONS[self.lang], STATES[self.lang]
        power = f" {abs(b.power_w) / 1000:.1f} kW" if state in (STATE_CHARGING, STATE_DISCHARGING) else ""
        soc = f", {b.soc:.0f} %" if b.soc is not None else ""
        state_text = states.get(state, "–")
        action = b.action if b.action in _PLAN_OK else None
        # The plan's decision for now (only while it plans).
        if self._plan.step(action, view.mono, BATTERY_HOLD_S, BATTERY_GAP_S) and action:
            ok = follows_plan(action, state)
            nxt = ""
            if b.next_action in _PLAN_OK and b.next_at is not None:
                nxt = self.texts["next"].format(at=b.next_at.strftime("%H:%M"),
                                                action=actions[b.next_action])
            price = self.texts["price"].format(price=f"{b.price:.2f}") if b.price is not None else ""
            when = ""
            if b.windows and action != "idle":
                when = self.texts["windows"].format(windows=", ".join(
                    f"{a.strftime('%H:%M')}–{z.strftime('%H:%M')}" for a, z in b.windows
                ))
            out.append(self._notice(
                EVENT_BATTERY_PLAN, EVENT_BATTERY_PLAN, action=actions[action],
                reason=REASONS[self.lang].get(b.reason or "", b.reason or "–"), price=price,
                now=self.texts["now"].format(state=state_text, power=power, soc=soc),
                check=((self.texts["match"] if ok else (self.texts["nomatch"] if ok is False else "")) + when).strip(),
                next=nxt,
            ))
        # Not following the plan for 10 min: once per plan decision.
        if action != self._mismatch_action:
            self._mismatch_action, self._mismatch_told = action, False
            self._mismatch_since, self._mismatch_at = None, None
        # v0.67.0: resting in a quarter the hour does not use is following
        # the plan too, and so is moving the hour's way in it.
        quarter = b.quarter_action if b.quarter_action in _PLAN_OK else None
        if follows_plan(action, state) is False and follows_plan(quarter, state) is not True:
            if self._mismatch_since is None:
                self._mismatch_since, self._mismatch_at = view.mono, view.now
            elif not self._mismatch_told and view.mono - self._mismatch_since >= MISMATCH_S:
                self._mismatch_told = True
                out.append(self._notice(
                    EVENT_BATTERY_MISMATCH, EVENT_BATTERY_MISMATCH, action=actions[action],
                    since=(self._mismatch_at or view.now).strftime("%H:%M"),
                    state=state_text, power=power, soc=soc,
                ))
        else:
            self._mismatch_since, self._mismatch_at = None, None
        # What the battery itself does.
        if self._state.step(state, view.mono, BATTERY_HOLD_S, BATTERY_GAP_S) and state:
            out.append(self._notice(EVENT_BATTERY_STATE, EVENT_BATTERY_STATE,
                                    state=state_text, power=power, soc=soc))
        return out

    def _charger(self, c: ChargerView, view: HouseView) -> list[Notice]:
        m = self._chargers.setdefault(c.slug, _ChargerMemory())
        out: list[Notice] = []
        ready = c.deadline.strftime("%H:%M") if c.deadline else "–"
        car = c.car or c.name
        target = _fmt(c.target, 0)
        # Started / stopped: held for a minute, the first state found is not told.
        if m.said is None:
            m.said = c.charging
        elif c.charging != m.said:
            if m.pending != c.charging:
                m.pending, m.pending_since = c.charging, view.mono
            elif view.mono - (m.pending_since or view.mono) >= CHARGING_HOLD_S:
                m.said, m.pending, m.pending_since = c.charging, None, None
                if m.last_sent is None or view.mono - m.last_sent >= CHARGING_GAP_S:
                    m.last_sent = view.mono
                    if c.charging:
                        out.append(self._notice(EVENT_CHARGING, "started", name=c.name,
                                                kw=_fmt((c.power_w or 0) / 1000)))
                    else:
                        out.append(self._notice(EVENT_CHARGING, "stopped", name=c.name,
                                                kwh=_fmt(c.charged_today_kwh)))
        else:
            m.pending, m.pending_since = None, None
        if c.deadline is None:
            return out
        # Target reached: once per ready time (the state found at start counts as told).
        first = not m.seen
        m.seen = True
        if not c.reached and not c.connected and (c.needed_kwh or 0) >= RISK_MIN_KWH:
            m.reached_for = None        # it has driven: told again when it is charged
        if c.reached and m.reached_for != c.deadline:
            m.reached_for = c.deadline
            if not first:
                text = "target_finished" if c.finished else EVENT_TARGET_REACHED
                out.append(self._notice(EVENT_TARGET_REACHED, text,
                                        name=c.name, car=car, target=target, ready=ready))
        # Target at risk: once per ready time.
        short = None
        if c.needed_kwh is not None and c.planned_kwh is not None:
            short = c.needed_kwh - c.planned_kwh
        if (
            not c.reached and short is not None and short >= RISK_MIN_KWH
            and m.risk_for != c.deadline
        ):
            m.risk_for = c.deadline
            out.append(self._notice(EVENT_TARGET_RISK, EVENT_TARGET_RISK, name=c.name, car=car,
                                    target=target, ready=ready, short=_fmt(short)))
        # Plug in: from 20:00 when the car is needed within a day.
        today = view.now.date()
        hours_left = (c.deadline - view.now).total_seconds() / 3600
        if (
            c.has_status and not c.connected and (c.needed_kwh or 0) > 0
            and 0 < hours_left <= 24 and view.now.hour >= PLUG_IN_HOUR
            and m.plug_in_day != today
        ):
            m.plug_in_day = today
            out.append(self._notice(EVENT_PLUG_IN, EVENT_PLUG_IN, name=c.name, car=car,
                                    kwh=_fmt(c.needed_kwh), ready=ready))
        return out
