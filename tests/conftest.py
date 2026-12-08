"""Shared fixtures."""

from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Keep the configuration and database of every test in its own directory."""
    return hass_tmp_config_dir


@pytest.fixture
def config_dir(hass: HomeAssistant) -> Path:
    """The configuration directory of the test."""
    return Path(hass.config.config_dir)
