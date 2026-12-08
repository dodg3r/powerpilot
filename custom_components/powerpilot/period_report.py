"""The report on demand (pure, v0.87.0).

By the monthly report card: pick a period (this month, last month or any
dates) and download it as CSV (opens in Excel / Numbers / Sheets) or as a
page to print or save as PDF. It holds, for the period and per day:

- saved: the home battery (the day log's ``saving_actual``) and each device
  in the ``SavingsLedger`` (EV chargers, heat pumps; Shadow apart);
- the grid: bought and sold, kWh and money (the day log's hours);
- solar: produced, used at home, sold and their worth (never counted as
  PowerPilot's saving);
- the battery: charged and discharged kWh (the hours' energy flows).

Only the day log's days (365) and the ledger's (400) have data.
"""
from __future__ import annotations

from datetime import date, timedelta
import html
import math

from .energy_flow import hour_flows
from .month_report import KIND_HEAT_PUMP, SavingsLedger, summarize_days

PERIOD_THIS_MONTH = "this_month"
PERIOD_LAST_MONTH = "last_month"
PERIOD_CUSTOM = "custom"
PERIODS = (PERIOD_THIS_MONTH, PERIOD_LAST_MONTH, PERIOD_CUSTOM)
MAX_DAYS = 366
FORMATS = ("csv", "html")

TEXTS = {
    "en": {
        "title": "PowerPilot report",
        "period": "Period",
        "made": "Made",
        "saved": "Saved",
        "total_saved": "Saved in all",
        "battery": "Home battery",
        "estimate": "estimate",
        "shadow": "would have saved (Shadow, not in the total)",
        "solar_value": "Solar worth (not PowerPilot's saving)",
        "grid": "Grid",
        "bought": "Bought",
        "sold": "Sold",
        "net": "Net cost",
        "avg_price": "Average price paid",
        "solar": "Solar",
        "produced": "Produced",
        "self_use": "Used at home",
        "exported": "Sold",
        "charged": "Charged",
        "discharged": "Discharged",
        "per_day": "Per day",
        "date": "Date",
        "item": "Item",
        "value": "Value",
        "unit": "Unit",
        "no_data": "No data for this period.",
        "since": "Data from {date}",
    },
    "sv": {
        "title": "PowerPilot-rapport",
        "period": "Period",
        "made": "Skapad",
        "saved": "Sparat",
        "total_saved": "Sparat totalt",
        "battery": "Hembatteri",
        "estimate": "uppskattning",
        "shadow": "skulle ha sparat (Skugga, ej i totalen)",
        "solar_value": "Solelens värde (inte PowerPilots besparing)",
        "grid": "Elnät",
        "bought": "Köpt",
        "sold": "Sålt",
        "net": "Nettokostnad",
        "avg_price": "Snittpris betalt",
        "solar": "Sol",
        "produced": "Producerat",
        "self_use": "Använt hemma",
        "exported": "Sålt",
        "charged": "Laddat",
        "discharged": "Urladdat",
        "per_day": "Per dag",
        "date": "Datum",
        "item": "Post",
        "value": "Värde",
        "unit": "Enhet",
        "no_data": "Inga data för perioden.",
        "since": "Data från {date}",
    },
}


def texts(lang: str | None) -> dict:
    return TEXTS["sv"] if str(lang or "").lower().startswith("sv") else TEXTS["en"]


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return float(value)


def period_bounds(
    kind: str, today: date, start: date | None = None, end: date | None = None
) -> tuple[date, date]:
    """The first and last day of the period (raises ``ValueError``). A
    custom period ends at today at the latest and spans ``MAX_DAYS``."""
    if kind == PERIOD_THIS_MONTH:
        return today.replace(day=1), today
    if kind == PERIOD_LAST_MONTH:
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    if kind != PERIOD_CUSTOM or start is None or end is None:
        raise ValueError("period")
    if end < start:
        start, end = end, start
    end = min(end, today)
    if start > end:
        raise ValueError("future")
    if (end - start).days + 1 > MAX_DAYS:
        raise ValueError("too_long")
    return start, end


def _energy(records: list[dict]) -> dict:
    """Bought / sold, solar and the battery over some hours."""
    out = {
        "bought_kwh": 0.0, "bought_cost": 0.0, "sold_kwh": 0.0, "sold_value": 0.0,
        "solar_kwh": 0.0, "charged_kwh": 0.0, "discharged_kwh": 0.0,
    }
    seen = {"grid": False, "solar": False, "battery": False}
    for record in records:
        if not isinstance(record, dict):
            continue
        for key, field in (
            ("bought_kwh", "import_kwh"), ("bought_cost", "import_cost"),
            ("sold_kwh", "export_kwh"), ("sold_value", "export_value"),
        ):
            value = _number(record.get(field))
            if value is not None:
                out[key] += value
                seen["grid"] = True
        solar = _number(record.get("solar_kwh"))
        if solar is not None:
            out["solar_kwh"] += solar
            seen["solar"] = True
        flows, _kind = hour_flows(record)
        if flows is not None and (record.get("battery_kwh") is not None or any(
            record.get(f"flow_{k}") is not None for k in ("solar_battery", "grid_battery", "battery_load", "battery_grid")
        )):
            out["charged_kwh"] += flows["solar_battery"] + flows["grid_battery"]
            out["discharged_kwh"] += flows["battery_load"] + flows["battery_grid"]
            seen["battery"] = True
    rounded = {k: round(v, 2) for k, v in out.items()}
    return {"values": rounded, "seen": seen}


def period_summary(
    start: date,
    end: date,
    day_records: dict[date, list[dict]],
    ledger: SavingsLedger,
    names: dict[str, str] | None = None,
    has_battery: bool = True,
    has_solar: bool = True,
) -> dict:
    """The report for ``start``..``end`` (both included)."""
    days = []
    day = start
    while day <= end:
        days.append(day)
        day += timedelta(days=1)
    got = summarize_days(days, day_records, ledger, names, has_battery, has_solar)
    all_records = [r for d in got["per_day"] for r in d["records"]]
    energy = _energy(all_records)
    values, seen = energy["values"], energy["seen"]
    worth = got["worth"]
    rows = []
    for item in got["per_day"]:
        e = _energy(item["records"])
        v = e["values"] if e["seen"]["grid"] or e["seen"]["solar"] else None
        rows.append({
            "date": item["date"],
            "total": item["total"],
            "battery": item["battery"],
            "devices": item["devices"],
            "bought_kwh": v["bought_kwh"] if v and e["seen"]["grid"] else None,
            "bought_cost": v["bought_cost"] if v and e["seen"]["grid"] else None,
            "sold_kwh": v["sold_kwh"] if v and e["seen"]["grid"] else None,
            "sold_value": v["sold_value"] if v and e["seen"]["grid"] else None,
            "solar_kwh": v["solar_kwh"] if v and e["seen"]["solar"] else None,
        })
    grid = None
    if seen["grid"]:
        grid = {
            "bought_kwh": values["bought_kwh"], "bought_cost": values["bought_cost"],
            "sold_kwh": values["sold_kwh"], "sold_value": values["sold_value"],
            "net_cost": round(values["bought_cost"] - values["sold_value"], 2),
            "avg_price": round(values["bought_cost"] / values["bought_kwh"], 3)
            if values["bought_kwh"] > 0 else None,
        }
    solar = None
    if has_solar and (seen["solar"] or worth is not None):
        s = (worth or {}).get("solar") or {}
        solar = {
            "produced_kwh": values["solar_kwh"],
            "self_use_kwh": s.get("self_use_kwh"),
            "export_kwh": s.get("export_kwh"),
            "value": got["solar_value"],
        }
    battery = None
    if has_battery and (seen["battery"] or got["battery"] is not None):
        battery = {
            "saving": got["battery"],
            "charged_kwh": values["charged_kwh"] if seen["battery"] else None,
            "discharged_kwh": values["discharged_kwh"] if seen["battery"] else None,
        }
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "total": got["total"],
        "battery": battery,
        "devices": got["devices"],
        "grid": grid,
        "solar": solar,
        "days": rows,
        "since": got["since"],
    }


def _fmt(value, digits: int, comma: bool) -> str:
    if value is None:
        return ""
    text = f"{float(value):.{digits}f}"
    return text.replace(".", ",") if comma else text


def _lines(summary: dict, t: dict, unit: str) -> list[tuple[str, str, float | None, int, str]]:
    """The summary as (section, item, value, digits, unit)."""
    out: list[tuple[str, str, float | None, int, str]] = []
    out.append((t["saved"], t["total_saved"], summary.get("total"), 2, unit))
    battery = summary.get("battery")
    if battery and battery.get("saving") is not None:
        out.append((t["saved"], t["battery"], battery["saving"], 2, unit))
    for d in summary.get("devices") or []:
        name = d["name"] + (f" ({t['estimate']})" if d["kind"] == KIND_HEAT_PUMP else "")
        out.append((t["saved"], name, d["saving"], 2, unit))
        if abs(d.get("shadow") or 0.0) >= 0.005:
            out.append((t["saved"], f"{d['name']}: {t['shadow']}", d["shadow"], 2, unit))
    solar = summary.get("solar")
    if solar and solar.get("value") is not None:
        out.append((t["saved"], t["solar_value"], solar["value"], 2, unit))
    grid = summary.get("grid")
    if grid:
        out += [
            (t["grid"], t["bought"], grid["bought_kwh"], 2, "kWh"),
            (t["grid"], t["bought"], grid["bought_cost"], 2, unit),
            (t["grid"], t["sold"], grid["sold_kwh"], 2, "kWh"),
            (t["grid"], t["sold"], grid["sold_value"], 2, unit),
            (t["grid"], t["net"], grid["net_cost"], 2, unit),
        ]
        if grid.get("avg_price") is not None:
            out.append((t["grid"], t["avg_price"], grid["avg_price"], 3, f"{unit}/kWh"))
    if solar:
        out.append((t["solar"], t["produced"], solar.get("produced_kwh"), 2, "kWh"))
        if solar.get("self_use_kwh") is not None:
            out.append((t["solar"], t["self_use"], solar["self_use_kwh"], 2, "kWh"))
            out.append((t["solar"], t["exported"], solar["export_kwh"], 2, "kWh"))
    if battery and battery.get("charged_kwh") is not None:
        out.append((t["battery"], t["charged"], battery["charged_kwh"], 2, "kWh"))
        out.append((t["battery"], t["discharged"], battery["discharged_kwh"], 2, "kWh"))
    return out


def _day_columns(summary: dict, t: dict, unit: str) -> list[tuple[str, callable, int]]:
    cols: list[tuple[str, callable, int]] = [(t["date"], lambda r: r["date"], -1)]
    cols.append((f"{t['total_saved']} ({unit})", lambda r: r["total"], 2))
    if summary.get("battery") and summary["battery"].get("saving") is not None:
        cols.append((f"{t['battery']} ({unit})", lambda r: r["battery"], 2))
    for d in summary.get("devices") or []:
        slug = d["slug"]
        cols.append((f"{d['name']} ({unit})", lambda r, s=slug: r["devices"].get(s), 2))
    if summary.get("grid"):
        cols += [
            (f"{t['bought']} (kWh)", lambda r: r["bought_kwh"], 2),
            (f"{t['bought']} ({unit})", lambda r: r["bought_cost"], 2),
            (f"{t['sold']} (kWh)", lambda r: r["sold_kwh"], 2),
            (f"{t['sold']} ({unit})", lambda r: r["sold_value"], 2),
        ]
    if summary.get("solar"):
        cols.append((f"{t['solar']} (kWh)", lambda r: r["solar_kwh"], 2))
    return cols


def _csv_cell(text: str, sep: str) -> str:
    text = str(text)
    if any(c in text for c in (sep, '"', "\n", "\r")):
        return '"' + text.replace('"', '""') + '"'
    return text


def report_csv(summary: dict, lang: str | None, unit: str, made: str) -> str:
    """The report as CSV: ``;`` between cells and a decimal comma in
    Swedish (what Excel expects there), ``,`` and a point in English; the
    summary first, then one row per day."""
    t = texts(lang)
    comma = t is TEXTS["sv"]
    sep = ";" if comma else ","

    def row(cells) -> str:
        return sep.join(_csv_cell(c, sep) for c in cells)

    lines = [
        row([t["title"]]),
        row([t["period"], f"{summary['start']} – {summary['end']}"]),
        row([t["made"], made]),
        "",
        row(["", t["item"], t["value"], t["unit"]]),
    ]
    for section, item, value, digits, u in _lines(summary, t, unit):
        lines.append(row([section, item, _fmt(value, digits, comma), u]))
    lines += ["", row([t["per_day"]])]
    cols = _day_columns(summary, t, unit)
    lines.append(row([c[0] for c in cols]))
    for r in summary.get("days") or []:
        lines.append(row([
            (get(r) if digits < 0 else _fmt(get(r), digits, comma)) for _name, get, digits in cols
        ]))
    return "﻿" + "\r\n".join(lines) + "\r\n"


def report_html(summary: dict, lang: str | None, unit: str, made: str) -> str:
    """The report as a page to print or save as PDF (the browser's own
    print dialog)."""
    t = texts(lang)
    comma = t is TEXTS["sv"]
    esc = html.escape
    parts = [
        "<!DOCTYPE html>",
        f'<html lang="{"sv" if comma else "en"}"><head><meta charset="utf-8">',
        f"<title>{esc(t['title'])} {esc(summary['start'])} – {esc(summary['end'])}</title>",
        "<style>body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#1d2433;"
        "margin:32px;font-size:13px}h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:22px 0 6px}"
        "p.meta{color:#5a6475;margin:0 0 16px}table{border-collapse:collapse;width:100%}"
        "th,td{padding:4px 8px;border-bottom:1px solid #e3e7ee;text-align:right;white-space:nowrap}"
        "th:first-child,td:first-child{text-align:left;white-space:normal}th{color:#5a6475;font-weight:600}"
        "tr.total td{font-weight:700}@media print{body{margin:12mm}}</style></head><body>",
        f"<h1>{esc(t['title'])}</h1>",
        f'<p class="meta">{esc(t["period"])}: {esc(summary["start"])} – {esc(summary["end"])} · '
        f'{esc(t["made"])} {esc(made)}</p>',
    ]
    lines = _lines(summary, t, unit)
    if not summary.get("since"):
        parts.append(f"<p>{esc(t['no_data'])}</p>")
    section = None
    for sec, item, value, digits, u in lines:
        if sec != section:
            if section is not None:
                parts.append("</table>")
            parts.append(f"<h2>{esc(sec)}</h2><table>")
            section = sec
        cls = ' class="total"' if item == t["total_saved"] else ""
        parts.append(f"<tr{cls}><td>{esc(item)}</td><td>{esc(_fmt(value, digits, comma))} {esc(u)}</td></tr>")
    if section is not None:
        parts.append("</table>")
    cols = _day_columns(summary, t, unit)
    parts.append(f"<h2>{esc(t['per_day'])}</h2><table><tr>")
    parts.extend(f"<th>{esc(c[0])}</th>" for c in cols)
    parts.append("</tr>")
    for r in summary.get("days") or []:
        cells = [(get(r) if digits < 0 else _fmt(get(r), digits, comma)) for _n, get, digits in cols]
        parts.append("<tr>" + "".join(f"<td>{esc(str(c))}</td>" for c in cells) + "</tr>")
    # Opens the browser's print dialog (print or save as PDF).
    parts.append("</table><script>window.addEventListener('load',()=>setTimeout(()=>window.print(),300));</script>"
                 "</body></html>")
    return "".join(parts)
