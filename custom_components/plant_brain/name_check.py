"""Online check of a botanical name against the GBIF taxonomic backbone.

Only the name is sent (no location, no account). When GBIF cannot be reached the
plant is still set up; the name is marked as not checked.
"""
from __future__ import annotations

import logging

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import GBIF_MATCH_URL, GBIF_TIMEOUT_S
from .taxonomy import BotanicalName, NameCheck, interpret_gbif

_LOGGER = logging.getLogger(__name__)


async def async_check_name(hass: HomeAssistant, name: BotanicalName) -> NameCheck:
    params = {"scientificName": name.query_name, "kingdom": "Plantae"}
    try:
        async with async_get_clientsession(hass).get(
                GBIF_MATCH_URL, params=params, timeout=aiohttp.ClientTimeout(total=GBIF_TIMEOUT_S)) as resp:
            resp.raise_for_status()
            payload = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        _LOGGER.debug("Name check for %s not possible: %s", name.query_name, err)
        payload = None
    return interpret_gbif(payload, name)
