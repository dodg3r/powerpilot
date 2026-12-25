"""Electricity prices: buy and sell price per kWh (read only).

The price sensor's prices (usually spot prices without VAT) are turned into
the buy price and the sell price per kWh from the parts set under
Configure -> Electricity price (v0.40.0, ``PriceSettings``; before: (price + addition)
x (1 + VAT / 100)). The math is pure; reading the sensor is
done by ``price_source``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import math


def price_level(price: float, prices: list[float]) -> str:
    """low / normal / high: the cheapest and dearest third of the known hours."""
    if len(prices) < 3:
        return "normal"
    ordered = sorted(prices)
    third = len(ordered) // 3
    if price <= ordered[third - 1]:
        return "low"
    if price >= ordered[-third]:
        return "high"
    return "normal"


@dataclass
class PriceSnapshot:
    """The hours the chart shows, from the current hour on."""

    current: float | None = None
    unit: str | None = None
    source: str = "not_mapped"
    hours: list[dict] = field(default_factory=list)  # {start, price, level}
    # The hours of the last day before the current one (v0.54.0), so the
    # price chart can show today from midnight: {start, price[, sell]}.
    earlier: list[dict] = field(default_factory=list)
    minimum: float | None = None
    maximum: float | None = None
    average: float | None = None
    sell_current: float | None = None  # what a sold kWh earns now (v0.40.0)
    spot_current: float | None = None
    # Quarter-hour prices (v0.65.0, ``quarter_series``), None with hourly
    # prices only; and the buy price of the quarter now.
    quarters: dict | None = None
    quarter_current: float | None = None
    # The price now against the whole calendar day 00-24 (v0.84.0, the
    # colour of the price now): the hour's level among the day's hours and
    # the quarter's among the day's quarters. The hours' own ``level``
    # (cheapest third ahead) is unchanged.
    level: str | None = None
    quarter_level: str | None = None
    # The same two for the spot price now among the day's spot prices
    # (v0.127.0), for where the page shows the spot price.
    spot_level: str | None = None
    spot_quarter_level: str | None = None


def build_snapshot(
    prices: dict[datetime, float],
    current_hour: datetime,
    unit: str | None,
    source: str,
    sell: dict[datetime, float] | None = None,
    spot: dict[datetime, float] | None = None,
) -> PriceSnapshot:
    """Hours from the current one to the last known price. ``prices`` are
    the buy prices; ``sell`` / ``spot`` (v0.40.0) go along per hour."""
    sell = sell or {}
    spot = spot or {}
    upcoming = sorted(
        (start, price) for start, price in prices.items() if start >= current_hour
    )
    values = [price for _, price in upcoming]
    snapshot = PriceSnapshot(unit=unit, source=source)
    snapshot.current = prices.get(current_hour)
    snapshot.sell_current = sell.get(current_hour)
    snapshot.spot_current = spot.get(current_hour)
    if values:
        snapshot.minimum = min(values)
        snapshot.maximum = max(values)
        snapshot.average = round(sum(values) / len(values), 4)
    snapshot.hours = [
        {
            "start": start.isoformat(),
            "price": price,
            "level": price_level(price, values),
            **({"sell": sell[start]} if start in sell else {}),
            **({"spot": round(spot[start], 4)} if spot.get(start) is not None else {}),
        }
        for start, price in upcoming
    ]
    snapshot.earlier = earlier_hours(prices, current_hour, sell, spot)
    snapshot.level = day_level(prices, current_hour)
    snapshot.spot_level = day_level(spot, current_hour)
    return snapshot


def day_level(prices: dict[datetime, float], at: datetime) -> str | None:
    """low / normal / high for the price at ``at`` among the prices of its
    calendar day 00-24 (v0.84.0), with ``at`` and the keys in local time;
    None without a price at ``at``. Hours or quarters alike."""
    if at not in prices:
        return None
    day = at.date()
    values = [price for start, price in prices.items() if start.date() == day]
    return price_level(prices[at], values)


def add_quarters(
    snapshot: PriceSnapshot,
    buy: dict[datetime, float] | None,
    sell: dict[datetime, float] | None,
    now: datetime,
    spot: dict[datetime, float] | None = None,
) -> PriceSnapshot:
    """The quarter-hour prices on the snapshot (v0.65.0): the series from
    local midnight of ``now``'s day and the buy price of the quarter now;
    ``spot`` (v0.94.0) the quarters' spot prices for the spot price chart."""
    snapshot.quarters = quarter_series(buy or {}, sell or {}, now, spot)
    if buy:
        at = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)
        snapshot.quarter_current = buy.get(at)
        snapshot.quarter_level = day_level(buy, at)
        snapshot.spot_quarter_level = day_level(spot or {}, at)
    return snapshot


def quarter_series(
    buy: dict[datetime, float],
    sell: dict[datetime, float],
    now: datetime,
    spot: dict[datetime, float] | None = None,
) -> dict | None:
    """Quarter prices from local midnight of ``now``'s day to the last known
    one, compact so the sensor attribute stays small (v0.65.0):
    ``{"start": iso, "step": 15, "buy": [...], "sell": [...]}``, one value
    per 15 minutes of real time from ``start`` (None where unknown). None
    without quarters. ``spot`` (v0.94.0) adds ``"spot": [...]`` alike."""
    spot = spot or {}
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    keys = sorted(k for k in buy if k >= midnight)
    if not keys:
        return None
    by_instant = {k.timestamp(): k for k in keys}
    count = int((keys[-1].timestamp() - midnight.timestamp()) // 900) + 1
    out_buy: list[float | None] = []
    out_sell: list[float | None] = []
    out_spot: list[float | None] = []
    for i in range(count):
        key = by_instant.get(midnight.timestamp() + i * 900)
        out_buy.append(None if key is None else round(buy[key], 4))
        value = None if key is None else sell.get(key)
        out_sell.append(None if value is None else round(value, 4))
        value = None if key is None else spot.get(key)
        out_spot.append(None if value is None else round(value, 4))
    out = {"start": midnight.isoformat(), "step": 15, "buy": out_buy, "sell": out_sell}
    if any(v is not None for v in out_spot):
        out["spot"] = out_spot
    return out


def with_spot_prices(hours: list[dict] | None, settings) -> list[dict] | None:
    """A past day's hours (``powerpilot/day``) with ``spot_price`` (v0.94.0):
    the spot price worked back from the hour's buy price with today's price
    parts, for the spot price chart. The day log's own ``spot`` key is the
    sell price (kept for old logs), hence the other name."""
    for hour in hours or []:
        price = hour.get("price")
        start = hour.get("start")
        if price is None or not isinstance(start, str):
            continue
        try:
            local = datetime.fromisoformat(start)
            spot = settings.spot_from_buy(float(price), local)
        except (TypeError, ValueError):
            continue
        if spot is not None:
            hour["spot_price"] = round(spot, 4)
    return hours


def earlier_hours(
    prices: dict[datetime, float],
    current_hour: datetime,
    sell: dict[datetime, float] | None = None,
    spot: dict[datetime, float] | None = None,
) -> list[dict]:
    """The known hours of the 24 before the current one (v0.54.0), oldest
    first. The page keeps those of the local calendar day. ``spot``
    (v0.94.0): each hour's spot price for the spot price chart."""
    sell = sell or {}
    spot = spot or {}
    since = current_hour - timedelta(hours=24)
    return [
        {
            "start": start.isoformat(),
            "price": price,
            **({"sell": sell[start]} if start in sell else {}),
            **({"spot": round(spot[start], 4)} if spot.get(start) is not None else {}),
        }
        for start, price in sorted(prices.items())
        if since <= start < current_hour
    ]


# Nord Pool publishes tomorrow's prices around 12:45-13:00 (CET).
TOMORROW_FROM_MINUTE = 12 * 60 + 45


def price_read_due(
    last_read: datetime | None,
    prices: dict[datetime, float],
    now: datetime,
    retry_seconds: float,
) -> bool:
    """Whether a costly price read (the core Nord Pool service) is due
    (v0.55.0). The prices only change once a day, so they are read again
    only when something is missing:

    - nothing read yet, or the hour now has no price;
    - a new local day since the last read;
    - tomorrow's prices are missing from 12:45, at most every
      ``retry_seconds`` until they come.

    ``now`` and the price hours are local times.
    """
    if last_read is None:
        return True
    current_hour = now.replace(minute=0, second=0, microsecond=0)
    if current_hour not in prices:
        return True
    if last_read.date() != now.date():
        return True
    tomorrow = now.date() + timedelta(days=1)
    if any(start.date() == tomorrow for start in prices):
        return False
    if now.hour * 60 + now.minute < TOMORROW_FROM_MINUTE:
        return False
    return (now - last_read).total_seconds() >= retry_seconds


def prices_complete(prices: dict[datetime, float], now: datetime) -> bool:
    """Whether every price that should be out by now is known (v0.118.0):
    the hour now and, from 12:45, tomorrow. After a restart the prices are
    read again quickly until then. ``now`` and the hours are local times."""
    if now.replace(minute=0, second=0, microsecond=0) not in prices:
        return False
    tomorrow = now.date() + timedelta(days=1)
    return (
        any(start.date() == tomorrow for start in prices)
        or now.hour * 60 + now.minute < TOMORROW_FROM_MINUTE
    )


class PriceCache:
    """Buy and sell prices worked out once per price read (v0.55.0): the
    parts and the spot prices only change on a new read (Configure reloads
    the integration), so every refresh does not have to work them out
    again."""

    def __init__(self) -> None:
        self._key: tuple | None = None
        self.buy: dict[datetime, float] = {}
        self.sell: dict[datetime, float] = {}
        # The same per quarter hour (v0.65.0), empty with hourly prices.
        self.buy_quarters: dict[datetime, float] = {}
        self.sell_quarters: dict[datetime, float] = {}

    def get(self, version: int, settings, spot: dict, local=None, spot_quarters=None):
        """(buy, sell) for the spot prices of read ``version``; the quarter
        prices (``spot_quarters``, v0.65.0) are worked out alongside into
        ``buy_quarters`` / ``sell_quarters``."""
        key = (version, id(settings))
        if key != self._key:
            local = local or _identity
            self.buy = buy_prices(spot, settings, local)
            self.sell = sell_prices(spot, settings, local)
            self.buy_quarters = buy_prices(spot_quarters or {}, settings, local)
            self.sell_quarters = sell_prices(spot_quarters or {}, settings, local)
            self._key = key
        return self.buy, self.sell


def keep_known_prices(
    old: dict[datetime, float], new: dict[datetime, float], current_hour: datetime
) -> tuple[dict[datetime, float], bool]:
    """The prices to use after a read (v0.12.0).

    New prices win whenever there are any. An empty read (the price sensor
    is not ready yet, or briefly gone) keeps the known prices of today and
    later, so the chart and the plans do not go blank. Returns the prices
    and whether the old ones were kept.

    A source that lists only the prices from now on (1Komma5's
    ``forecast``, v0.95.0) would drop today's past hours at each read:
    today's known prices before the first new one are kept with the new
    ones (that is not counted as kept).

    Right after a restart the source may first answer with today only: known
    prices for a day after its last one (tomorrow's) are kept too, until the
    source gives that day itself (v0.118.0).
    """
    today = current_hour.date()
    if new:
        first, last_day = min(new), max(new).date()
        around = {
            start: price
            for start, price in old.items()
            if start.date() >= today and (start < first or start.date() > last_day)
        }
        return {**around, **new}, False
    kept = {start: price for start, price in old.items() if start.date() >= today}
    return kept, bool(kept)


def dump_known_prices(
    entity_id: str | None,
    hours: dict[datetime, float],
    quarters: dict[datetime, float],
    today: date,
) -> dict | None:
    """Today's and later raw prices for the history file (v0.110.0), so the
    chart's past hours survive a restart also with a source that lists only
    from now on. Each price is ``[epoch seconds, price]``. None without any."""

    def pack(prices: dict[datetime, float]) -> list[list]:
        return [
            [int(start.timestamp()), price]
            for start, price in sorted(prices.items())
            if start.date() >= today
        ]

    packed = pack(hours)
    if not entity_id or not packed:
        return None
    return {"entity": entity_id, "hours": packed, "quarters": pack(quarters)}


def load_known_prices(
    data, entity_id: str | None, today: date, from_epoch
) -> tuple[dict[datetime, float], dict[datetime, float]]:
    """(hours, quarters) back from ``dump_known_prices``: only today's and
    later, and only for the same price sensor (another one may have other
    prices). ``from_epoch`` gives the local time of an epoch second.
    Anything broken is left out."""
    if not isinstance(data, dict) or not entity_id or data.get("entity") != entity_id:
        return {}, {}

    def unpack(rows) -> dict[datetime, float]:
        out: dict[datetime, float] = {}
        for row in rows if isinstance(rows, list) else []:
            try:
                epoch, price = row
                start, value = from_epoch(float(epoch)), float(price)
            except (TypeError, ValueError, OverflowError, OSError):
                continue
            if math.isfinite(value) and start.date() >= today:
                out[start] = value
        return out

    return unpack(data.get("hours")), unpack(data.get("quarters"))


# ---------------------------------------------------------------------------
# Buy and sell prices from their parts (v0.40.0).
#
# The price sensor gives the spot price (Nord Pool: without VAT). What a kWh
# really costs to buy, and what a sold kWh really earns, is built from parts
# set under Configure -> Electricity price:
#
#   buy  = spot x (1 + VAT) + supplier markup + grid fee + energy tax
#   sell = spot + grid benefit + other sell addition
#
# The markup, grid fee and energy tax are entered with VAT (as on the bill);
# the sell parts carry no VAT (a private seller does not charge VAT). The
# grid fee (optionally) and the grid benefit depend on the grid company's
# high-load window: months, weekdays, hours and whether public holidays are
# low load.
# ---------------------------------------------------------------------------

WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
# Ellevio's high load (the default): weekdays 06-22, November to March,
# public holidays low load.
DEFAULT_PEAK_MONTHS = (11, 12, 1, 2, 3)
DEFAULT_PEAK_WEEKDAYS = (0, 1, 2, 3, 4)
DEFAULT_PEAK_START = 6
DEFAULT_PEAK_END = 22


def _easter(year: int) -> date:
    """Easter Sunday (the anonymous Gregorian algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def swedish_holidays(year: int) -> set[date]:
    """Swedish public holidays that fall on a weekday in some years, plus
    the eves the grid companies treat as holidays (Midsummer, Christmas and
    New Year's Eve). Saturdays and Sundays are low load anyway."""
    easter = _easter(year)
    midsummer_eve = next(
        date(year, 6, d) for d in range(19, 26) if date(year, 6, d).weekday() == 4
    )
    return {
        date(year, 1, 1),
        date(year, 1, 6),
        easter - timedelta(days=2),   # Good Friday
        easter + timedelta(days=1),   # Easter Monday
        date(year, 5, 1),
        easter + timedelta(days=39),  # Ascension Day
        date(year, 6, 6),
        midsummer_eve,
        date(year, 12, 24),
        date(year, 12, 25),
        date(year, 12, 26),
        date(year, 12, 31),
    }


@dataclass(frozen=True)
class PeakWindow:
    """The grid company's high-load hours. ``end`` is exclusive; an end at
    or before the start runs past midnight (the hour belongs to the day it
    starts on)."""

    months: frozenset = frozenset(DEFAULT_PEAK_MONTHS)
    weekdays: frozenset = frozenset(DEFAULT_PEAK_WEEKDAYS)
    start: int = DEFAULT_PEAK_START
    end: int = DEFAULT_PEAK_END
    holidays_low: bool = True

    def is_peak(self, local: datetime) -> bool:
        """Is the hour starting at ``local`` (local time) high load?"""
        if local.month not in self.months or local.weekday() not in self.weekdays:
            return False
        if self.holidays_low and local.date() in swedish_holidays(local.year):
            return False
        hour = local.hour
        if self.start == self.end:
            return True
        if self.start < self.end:
            return self.start <= hour < self.end
        return hour >= self.start or hour < self.end


@dataclass(frozen=True)
class PriceSettings:
    """The parts of the buy and sell prices, per kWh in the price sensor's
    currency. ``grid_fee_low`` None = the same grid fee every hour."""

    vat_percent: float = 0.0
    markup: float = 0.0        # supplier markup, incl. VAT
    grid_fee: float = 0.0      # grid transfer fee, incl. VAT (high load)
    grid_fee_low: float | None = None
    energy_tax: float = 0.0    # incl. VAT
    benefit_high: float = 0.0  # grid benefit for sold power, high load
    benefit_low: float = 0.0   # grid benefit for sold power, low load
    sell_addition: float = 0.0  # anything else per sold kWh (+ or -)
    window: PeakWindow = field(default_factory=PeakWindow)

    def _fixed_buy(self, local: datetime) -> float:
        peak = self.window.is_peak(local)
        fee = self.grid_fee if peak or self.grid_fee_low is None else self.grid_fee_low
        return self.markup + fee + self.energy_tax

    def buy(self, spot: float, local: datetime) -> float:
        return spot * (1 + self.vat_percent / 100) + self._fixed_buy(local)

    def sell(self, spot: float, local: datetime) -> float:
        benefit = self.benefit_high if self.window.is_peak(local) else self.benefit_low
        return spot + benefit + self.sell_addition

    def spot_from_buy(self, buy: float | None, local: datetime) -> float | None:
        """The spot price back from the buy price (past days' statistics)."""
        if buy is None:
            return None
        return (buy - self._fixed_buy(local)) / (1 + self.vat_percent / 100)

    def parts(self, local: datetime) -> dict:
        """The parts of the hour starting at ``local``, for the price sensor."""
        peak = self.window.is_peak(local)
        fee = self.grid_fee if peak or self.grid_fee_low is None else self.grid_fee_low
        return {
            "vat_percent": self.vat_percent,
            "markup": self.markup,
            "grid_fee": fee,
            "energy_tax": self.energy_tax,
            "grid_benefit": self.benefit_high if peak else self.benefit_low,
            "sell_addition": self.sell_addition,
            "high_load": peak,
        }


def _identity(when: datetime) -> datetime:
    return when


def buy_prices(
    raw: dict[datetime, float], settings: PriceSettings, to_local=_identity
) -> dict[datetime, float]:
    return {
        start: round(settings.buy(price, to_local(start)), 4)
        for start, price in raw.items()
    }


def sell_prices(
    raw: dict[datetime, float], settings: PriceSettings, to_local=_identity
) -> dict[datetime, float]:
    return {
        start: round(settings.sell(price, to_local(start)), 4)
        for start, price in raw.items()
    }


def _float(value, default: float | None = 0.0) -> float | None:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _hour_option(value, default: int) -> int:
    """"06:00" / 6 -> 6; "24:00" -> 24 (an end at midnight)."""
    if isinstance(value, str):
        value = value.split(":", 1)[0]
    try:
        hour = int(value)
    except (TypeError, ValueError):
        return default
    return hour if 0 <= hour <= 24 else default


def peak_window(
    months=None, weekdays=None, start=None, end=None, holidays_low=None
) -> PeakWindow:
    """A high-load window from stored settings (missing = Ellevio's)."""
    month_set = frozenset(
        int(m) for m in (months if months is not None else DEFAULT_PEAK_MONTHS)
        if str(m).isdigit() and 1 <= int(m) <= 12
    )
    day_set = frozenset(
        WEEKDAY_KEYS.index(d) if d in WEEKDAY_KEYS else int(d)
        for d in (weekdays if weekdays is not None else DEFAULT_PEAK_WEEKDAYS)
        if d in WEEKDAY_KEYS or (str(d).isdigit() and 0 <= int(d) <= 6)
    )
    start_h = _hour_option(start, DEFAULT_PEAK_START) % 24
    end_h = _hour_option(end, DEFAULT_PEAK_END) % 24
    return PeakWindow(
        months=month_set,
        weekdays=day_set,
        start=start_h,
        end=end_h,
        holidays_low=True if holidays_low is None else bool(holidays_low),
    )


def price_settings(config: dict) -> PriceSettings:
    """The price parts from the config entry.

    Before v0.40.0 there was one addition (without VAT) and the VAT, giving
    (spot + addition) x (1 + VAT). Until the prices are saved under
    Configure -> Electricity price the addition becomes the supplier markup with VAT,
    addition x (1 + VAT), which gives exactly the same buy price; the sell
    price stays the spot price.
    """
    vat = _float(config.get("price_vat"))
    if config.get("buy_markup") is None:
        addition = _float(config.get("price_addition"))
        return PriceSettings(vat_percent=vat, markup=addition * (1 + vat / 100))
    return PriceSettings(
        vat_percent=vat,
        markup=_float(config.get("buy_markup")),
        grid_fee=_float(config.get("buy_grid_fee")),
        grid_fee_low=_float(config.get("buy_grid_fee_low"), None),
        energy_tax=_float(config.get("buy_energy_tax")),
        benefit_high=_float(config.get("sell_grid_benefit_high")),
        benefit_low=_float(config.get("sell_grid_benefit_low")),
        sell_addition=_float(config.get("sell_addition")),
        window=peak_window(
            config.get("peak_months"),
            config.get("peak_weekdays"),
            config.get("peak_start"),
            config.get("peak_end"),
            config.get("peak_holidays_low"),
        ),
    )
