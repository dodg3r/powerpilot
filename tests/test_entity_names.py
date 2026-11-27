"""Tests for entity names in Home Assistant's language (entity_names.py, v0.28.0)."""
from __future__ import annotations

from custom_components.powerpilot.entity_names import localize, localize_entities


def test_english_stays():
    assert localize("Charge plan", "en") == "Charge plan"
    assert localize("Charge plan", None) == "Charge plan"


def test_swedish_names():
    assert localize("Charge plan", "sv") == "Laddplan"
    assert localize("Priority", "sv-SE") == "Prioritet"
    assert localize("Monday", "sv") == "Måndag"
    assert localize("Monday ready time", "sv") == "Måndag klar-tid"
    assert localize("Friday start", "sv") == "Fredag start"
    assert localize("Sunday target", "sv") == "Söndag mål"
    # Unknown names are kept.
    assert localize("Something new", "sv") == "Something new"
    assert localize(None, "sv") is None


def test_localize_entities():
    class Entity:
        _attr_name = "Main fuse"

    class Nameless:
        pass

    entity, nameless = Entity(), Nameless()
    localize_entities([entity, nameless], "sv")
    assert entity._attr_name == "Huvudsäkring"
    assert Entity._attr_name == "Main fuse"
    assert not hasattr(nameless, "_attr_name")
