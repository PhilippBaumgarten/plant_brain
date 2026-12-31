"""Knowledge base cache (hass-wide) and species import."""
from __future__ import annotations

import json
from pathlib import Path

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, SPECIES_MAX_BYTES
from .knowledge import InvalidSpecies, load_species_files, validate_species

KB_KEY: HassKey[dict[str, dict]] = HassKey(f"{DOMAIN}_kb")


def ui_language(hass: HomeAssistant) -> str:
    """Language of Home Assistant without the region, like "de"."""
    return (hass.config.language or "en").split("-")[0]


def species_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(DOMAIN, "species"))


async def async_get_kb(hass: HomeAssistant, reload: bool = False) -> dict[str, dict]:
    if reload or KB_KEY not in hass.data:
        paths = [Path(__file__).parent / "knowledge", species_dir(hass)]
        hass.data[KB_KEY] = await hass.async_add_executor_job(load_species_files, paths)
    return hass.data[KB_KEY]


async def async_import_species(hass: HomeAssistant, url: str) -> str:
    """Download a species file (https only), validate it and store it."""
    if not url.lower().startswith("https://"):
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="https_only")
    session = async_get_clientsession(hass)
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            resp.raise_for_status()
            raw = b""
            async for chunk in resp.content.iter_chunked(SPECIES_MAX_BYTES):   # read(n) may return less
                raw += chunk
                if len(raw) > SPECIES_MAX_BYTES:
                    break
    except (aiohttp.ClientError, TimeoutError) as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="import_failed",
                                 translation_placeholders={"error": str(err)}) from err
    if len(raw) > SPECIES_MAX_BYTES:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="import_failed",
                                 translation_placeholders={"error": "file too large"})
    try:
        data = validate_species(json.loads(raw.decode("utf-8")))
    except (ValueError, InvalidSpecies) as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_species",
                                 translation_placeholders={"error": str(err)}) from err

    def _write() -> None:
        target = species_dir(hass)
        target.mkdir(parents=True, exist_ok=True)
        (target / f"{data['id']}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")

    await hass.async_add_executor_job(_write)
    await async_get_kb(hass, reload=True)
    return data["id"]
