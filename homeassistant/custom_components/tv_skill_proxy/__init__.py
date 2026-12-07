"""Forward Alexa skill requests from a Home Assistant webhook to go-alexa-api.

A webhook automation cannot return a response body, and Alexa needs one, so
this integration passes the request through and hands the reply back.
"""

import logging

import aiohttp
from aiohttp import web
import voluptuous as vol

from homeassistant.components import webhook
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

_LOGGER = logging.getLogger(__name__)

DOMAIN = "tv_skill_proxy"

# Alexa gives up after about 8 seconds.
TIMEOUT = aiohttp.ClientTimeout(total=6)

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Required("base_url"): cv.url,
                vol.Required("hooks"): vol.All(
                    cv.ensure_list,
                    [
                        vol.Schema(
                            {
                                vol.Required("webhook_id"): cv.string,
                                vol.Required("path"): cv.string,
                            }
                        )
                    ],
                ),
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)

UNREACHABLE = {
    "version": "1.0",
    "response": {
        "outputSpeech": {
            "type": "PlainText",
            "text": "I'm sorry, I could not reach the TV server.",
        },
        "shouldEndSession": True,
    },
}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register one webhook for each configured skill endpoint."""
    base_url = config[DOMAIN]["base_url"].rstrip("/")

    for hook in config[DOMAIN]["hooks"]:
        path = hook["path"]
        webhook.async_register(
            hass,
            DOMAIN,
            f"TV skill {path}",
            hook["webhook_id"],
            _forward_to(base_url + path),
            local_only=False,
            allowed_methods=["POST"],
        )

    return True


def _forward_to(url: str):
    """Return a webhook handler that POSTs the request body to url."""

    async def handle(
        hass: HomeAssistant, webhook_id: str, request: web.Request
    ) -> web.Response:
        # Cloud requests are mock objects, which support text() but not read().
        body = await request.text()

        try:
            async with async_get_clientsession(hass).post(
                url,
                data=body.encode(),
                headers={"Content-Type": "application/json"},
                timeout=TIMEOUT,
            ) as response:
                return web.Response(
                    status=response.status,
                    text=await response.text(),
                    content_type="application/json",
                )
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.error("Could not reach %s: %r", url, err)
            return web.json_response(UNREACHABLE)

    return handle
