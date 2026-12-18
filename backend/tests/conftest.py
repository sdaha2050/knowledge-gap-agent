import os
import sys
from pathlib import Path

# Must be set before the app is imported.
os.environ["AGENT_DELAY_MS"] = "0"
os.environ["SIM_AUTOSTART"] = "0"
os.environ.pop("ANTHROPIC_API_KEY", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        c.post("/api/reset")
        yield c
