"""Entity names in Home Assistant's language (v0.28.0). Pure Python.

PowerPilot's entities are named in English in the code; with Home Assistant
set to Swedish they get Swedish names. The name is picked when the entity is
set up (the entity ids stay English), so it works on every Home Assistant
version. The states of selects and sensors are translated through the
``entity`` section of the translation files.
"""
from __future__ import annotations

DAYS_SV = {
    "Monday": "Måndag",
    "Tuesday": "Tisdag",
    "Wednesday": "Onsdag",
    "Thursday": "Torsdag",
    "Friday": "Fredag",
    "Saturday": "Lördag",
    "Sunday": "Söndag",
}

NAMES_SV = {
    # PowerPilot itself
    "House": "Huset",
    "Electricity price": "Elpris",
    "Sell price": "Säljpris",
    "Battery plan": "Batteriplan",
    "Main fuse": "Huvudsäkring",
    "House picture": "Husbild",
    "House picture price": "Husbildens pris",
    "Price chart resolution": "Prisgrafens upplösning",
    "Price chart ceiling": "Prisgrafens tak",
    "Price chart green line": "Prisgrafens gröna linje",
    "Price chart price": "Prisgrafens pris",
    "Price chart spot ceiling": "Prisgrafens tak för spotpris",
    "Price chart spot green line": "Prisgrafens gröna linje för spotpris",
    "Battery mode": "Batteriläge",
    "Battery covers EV charging": "Batteriet täcker elbilsladdning",
    "Debug log to file": "Felsökningslogg till fil",
    "Simple view for non-admin users": "Enkelt läge för användare utan admin",
    "Min battery level": "Lägsta batterinivå",
    "Max battery cycles per day": "Max battericykler per dygn",
    "Min price spread": "Minsta prisskillnad",
    "Battery strategy": "Batteristrategi",
    "Inverter profile": "Växelriktarprofil",
    "Main mode": "Huvudläge",
    "Reserve for own use": "Reserv för egen användning",
    "Battery wear cost": "Batteriets slitagekostnad",
    "Cycles today": "Cykler i dag",
    # Notifications
    "Phone notification: charging started / stopped": "Mobilnotis: laddning startad / stoppad",
    "Phone notification: car ready": "Mobilnotis: bilen klar",
    "Phone notification: target at risk": "Mobilnotis: målet i fara",
    "Phone notification: plug in the car": "Mobilnotis: koppla in bilen",
    "Phone notification: main fuse stop": "Mobilnotis: stopp vid huvudsäkringen",
    "Phone notification: main fuse phase above the limit": "Mobilnotis: fas över gränsen vid huvudsäkringen",
    "Phone notification: monthly report": "Mobilnotis: månadsrapport",
    "Phone notification: something is wrong (health)": "Mobilnotis: något är fel (hälsa)",
    "Quiet nights": "Tyst på natten",
    "Quiet nights from": "Tyst på natten från",
    "Quiet nights until": "Tyst på natten till",
    "Quiet nights: main fuse notifications still sound": "Tyst på natten: huvudsäkringens notiser låter ändå",
    "Phone notification: prices missing": "Mobilnotis: priser saknas",
    "Phone notification: battery plan changes": "Mobilnotis: batteriplanen ändras",
    "Phone notification: battery not following the plan": "Mobilnotis: batteriet följer inte planen",
    "Phone notification: battery charging / discharging": "Mobilnotis: batteriet laddar / laddar ur",
    "Phone notification: heat pump Eco not set": "Mobilnotis: värmepumpens Eco gick inte att sätta",
    "Phone notification: heat pump not turned off": "Mobilnotis: värmepumpen gick inte att stänga av",
    "Phone notification: charger not responding": "Mobilnotis: laddaren svarar inte",
    "Live activity: EV charging": "Live-aktivitet: elbilsladdning",
    "Live activity: also while waiting for the charge plan": "Live-aktivitet: även när bilen väntar på laddplanen",
    "Live activity: battery selling or charging from the grid": "Live-aktivitet: batteriet säljer eller laddar från nätet",
    "Live activity: heat pump Eco hours": "Live-aktivitet: värmepumpens Eco-timmar",
    "Live activity: only when the phone is home": "Live-aktivitet: bara när telefonen är hemma",
    # Every device
    "Status": "Status",
    "Power": "Effekt",
    "Energy today": "Energi i dag",
    "Mode": "Läge",
    # Heat pumps
    "Schedule": "Schema",
    "Schedule mode": "Schemaläge",
    "Control type": "Styrning",
    "Run hours per day": "Drifttimmar per dygn",
    "Only when price is below": "Bara när priset är under",
    "Run price limit": "Prisgräns för drift",
    "Max outdoor temperature": "Högsta utetemperatur",
    "Only below outdoor temperature": "Bara under utetemperatur",
    "Eco on expensive hours": "Eco vid dyra timmar",
    "Max Eco hours per day": "Högst Eco-timmar per dygn",
    "Less use during Eco": "Mindre förbrukning under Eco",
    "Extra use after Eco": "Extra förbrukning efter Eco",
    "Hours the extra use spreads over": "Timmar den extra förbrukningen sprids över",
    "Learn from the heat pump": "Lär av värmepumpen",
    "Fewer Eco hours when cold": "Färre Eco-timmar när det är kallt",
    "No Eco below outdoor temperature": "Ingen Eco under utetemperatur",
    "start": "start",
    "stop": "stopp",
    # EV chargers
    "Charge plan": "Laddplan",
    "Charged today": "Laddat i dag",
    "Saved this month": "Sparat denna månad",
    "Correct the solar forecast": "Rätta solprognosen",
    "Charging profile": "Laddprofil",
    "Plan charging per": "Planera laddning per",
    "Car": "Bil",
    "Charge plan max current": "Laddplanens maxström",
    "Skip night before sunny day": "Hoppa över natten före en solig dag",
    "Force charging current": "Ström för tvingad laddning",
    "Force charging target": "Mål för tvingad laddning",
    "Solar start threshold": "Startgräns för sol",
    "Home battery first up to": "Hemmabatteriet först upp till",
    "Keep weekly charging": "Behåll veckoladdning",
    "Stop charging": "Stoppa laddning",
    "Force charging": "Tvinga laddning",
    "Solar max current": "Maxström för sol",
    "Solar drop delay": "Fördröjning vid minskad sol",
    "Fast response to sudden load": "Snabb reaktion på plötslig last",
    "Grid import threshold": "Gräns för nätköp",
    "Charge plan for tomorrow": "Laddplan till i morgon",
    "Tomorrow plan target": "Mål för laddplan till i morgon",
    "Tomorrow plan ready time": "Klartid för laddplan till i morgon",
    "target": "mål",
    "car ready": "bilen klar",
    "ready time": "klartid",
    # Cars
    "Priority": "Prioritet",
}


def localize(name: str | None, language: str | None) -> str | None:
    """The entity name in ``language`` (Swedish or English).

    A weekday name in front ("Monday ready time") is translated on its own,
    and so is the rest.
    """
    if not name or not (language or "").lower().startswith("sv"):
        return name
    if name in NAMES_SV:
        return NAMES_SV[name]
    day, _, rest = name.partition(" ")
    if day in DAYS_SV:
        if not rest:
            return DAYS_SV[day]
        return f"{DAYS_SV[day]} {NAMES_SV.get(rest, rest)}"
    if name in DAYS_SV:
        return DAYS_SV[name]
    return name


def localize_entities(entities: list, language: str | None) -> None:
    """Give every entity its name in ``language`` (before it is added)."""
    for entity in entities:
        name = getattr(entity, "_attr_name", None)
        if isinstance(name, str):
            entity._attr_name = localize(name, language)
