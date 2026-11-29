"""The sidebar panel: the scripts the browser loads, the icon and the place in the sidebar."""

from __future__ import annotations

from pathlib import Path

from aiohttp import web
from homeassistant.components import frontend
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.translation import async_get_translations

from .const import (
    DOMAIN,
    FRONTEND_URL,
    ICONSET_URL,
    PANEL_COMPONENT,
    PANEL_ICON,
    PANEL_MODULE_URL,
    PANEL_URL_PATH,
    TITLE,
)

FRONTEND_DIR = Path(__file__).parent / "frontend"
SCRIPTS = ("panel.js", "iconset.js")


class PanelScriptView(HomeAssistantView):
    """Serve the panel's scripts so that browsers revalidate them and pick up a deployment without restart."""

    url = FRONTEND_URL + "/{filename}"
    name = f"{DOMAIN}:frontend"
    requires_auth = False

    async def get(self, request: web.Request, filename: str) -> web.StreamResponse:
        """Return a bundled script."""
        if filename not in SCRIPTS:
            raise web.HTTPNotFound
        script = FRONTEND_DIR / filename
        if not await request.app[KEY_HASS].async_add_executor_job(script.is_file):
            raise web.HTTPNotFound
        return web.FileResponse(script, headers={"Cache-Control": "no-cache"})


@callback
def async_register_frontend(hass: HomeAssistant) -> None:
    """Serve the scripts and load the icon set with every frontend, so the sidebar can show the icon."""
    hass.http.register_view(PanelScriptView())
    frontend.add_extra_js_url(hass, ICONSET_URL)


async def async_panel_title(hass: HomeAssistant) -> str:
    """The integration's name in Home Assistant's language, from the title of its setup.

    Home Assistant loads the translation of the exact language and fills the rest in English, so a language with a
    region of its own, such as `de-CH`, takes the name of its base language before English.
    """
    key = f"component.{DOMAIN}.config.step.user.title"
    language = hass.config.language or "en"
    for code in dict.fromkeys((language, language.split("-")[0])):
        title = (await async_get_translations(hass, code, "config", {DOMAIN})).get(key)
        if title and title != TITLE:
            return title
    return TITLE


@callback
def async_register_panel(
    hass: HomeAssistant,
    *,
    require_admin: bool,
    show_in_sidebar: bool = True,
    title: str,
    icon: str | None = None,
) -> None:
    """Register the panel; hidden from the sidebar it stays reachable under its path.

    `panel_custom.async_register_panel` cannot hide a panel from the sidebar, so this registers the same
    custom panel with the frontend directly.
    """
    frontend.async_register_built_in_panel(
        hass,
        component_name="custom",
        sidebar_title=title,
        sidebar_icon=icon or PANEL_ICON,
        frontend_url_path=PANEL_URL_PATH,
        config={
            "_panel_custom": {
                "name": PANEL_COMPONENT,
                "module_url": PANEL_MODULE_URL,
                "embed_iframe": False,
                "trust_external": False,
            }
        },
        require_admin=require_admin,
        show_in_sidebar=show_in_sidebar,
    )


@callback
def async_remove_panel(hass: HomeAssistant) -> None:
    """Take the panel out of the sidebar."""
    frontend.async_remove_panel(hass, PANEL_URL_PATH)
