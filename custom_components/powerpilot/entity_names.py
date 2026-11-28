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
    "Battery mode": "Batteriläge",
    "Battery covers EV charging": "Batteriet täcker elbilsladdning",
    "Debug log to file": "Felsökningslogg till fil",
    "Min battery level": "Lägsta batterinivå",
    "Max battery cycles per day": "Max battericykler per dygn",
    "Min price spread": "Minsta prisskillnad",
    # Notifications
    "Notify charging started / stopped": "Notis laddning startad / stoppad",
    "Notify car ready": "Notis bilen klar",
    "Notify target at risk": "Notis målet i fara",
    "Notify plug in the car": "Notis koppla in bilen",
    "Notify main fuse stop": "Notis stopp vid huvudsäkringen",
    "Notify prices missing": "Notis priser saknas",
    "Notify battery plan changes": "Notis batteriplanen ändras",
    "Notify battery not following the plan": "Notis batteriet följer inte planen",
    "Notify battery charging / discharging": "Notis batteriet laddar / laddar ur",
    "Notify heat pump Eco not set": "Notis värmepumpens Eco gick inte att sätta",
    "Notify heat pump not turned off": "Notis värmepumpen gick inte att stänga av",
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
    "Max outdoor temperature": "Högsta utetemperatur",
    "Only below outdoor temperature": "Bara under utetemperatur",
    "Eco when the battery runs short": "Eco när batteriet inte räcker",
    "Max Eco hours per day": "Högst Eco-timmar per dygn",
    "Less use during Eco": "Mindre förbrukning under Eco",
    "Less use the hour after Eco": "Mindre förbrukning timmen efter Eco",
    "start": "start",
    "stop": "stopp",
    # EV chargers
    "Charge plan": "Laddplan",
    "Charged today": "Laddat i dag",
    "Charging profile": "Laddprofil",
    "Car": "Bil",
    "Charge plan current": "Laddplanens ström",
    "Skip night before sunny day": "Hoppa över natten före en solig dag",
    "Boost": "Boost",
    "Boost current": "Boostström",
    "Boost target": "Boostmål",
    "Solar start threshold": "Startgräns för sol",
    "Home battery first up to": "Hemmabatteriet först upp till",
    "Keep weekly charging": "Behåll veckoladdning",
    "Stop charging": "Stoppa laddning",
    "Force charging": "Tvinga laddning",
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
