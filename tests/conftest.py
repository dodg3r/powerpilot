"""Global fixtures for PowerPilot tests."""
import pytest

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations defined in the test dir."""
    yield


@pytest.fixture(autouse=True)
def refresh_every_change(monkeypatch):
    """Most tests set a state and look at the result at once: the hub
    refreshes on every change there. ``test_refresh_gate.py`` tests the
    gate itself (v0.55.0)."""
    monkeypatch.setattr("custom_components.powerpilot.hub.REFRESH_MIN_SECONDS", 0.0)
    yield
