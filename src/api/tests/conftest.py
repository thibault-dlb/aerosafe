import os
from collections.abc import AsyncGenerator

import httpx
import pytest

# Settings a deployment tunes in its .env. Inside the API container they are in the
# environment, so the tests would read the deployment's values (a collection turned on,
# an OpenSky account) instead of the defaults they check. They are removed before the
# application is imported, because each settings group is read once, at import. The
# database settings stay: the integration tests need them.
DEPLOYMENT_SETTING_PREFIXES = ("ADSBFI_", "ANOMALY_", "AUTH_", "COLLECTION_", "OPENSKY_", "RULES_")

for _name in list(os.environ):
    if _name.startswith(DEPLOYMENT_SETTING_PREFIXES):
        del os.environ[_name]

from main import app  # noqa: E402 - imported once the deployment settings are removed


@pytest.fixture
async def client() -> AsyncGenerator[httpx.AsyncClient, None]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client
