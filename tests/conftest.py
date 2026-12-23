import os

# Must be set BEFORE the app is imported so it uses a throwaway DB.
os.environ["DATABASE_URL"] = "sqlite:///./test_tickets.db"
os.environ["ADMIN_EMAIL"] = "admin@example.com"
os.environ["ADMIN_PASSWORD"] = "Test-Admin-Pass-1"
os.environ["SECRET_KEY"] = "test-only-secret-key-0123456789abcdef"
os.environ["SMTP_HOST"] = ""  # never send real mail from tests
os.environ["LLM_API_KEY"] = ""  # force rule-based AI in tests
os.environ["RATE_LIMIT_PER_MINUTE"] = "1000"

import pytest
from fastapi.testclient import TestClient

if os.path.exists("test_tickets.db"):
    os.remove("test_tickets.db")

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # triggers lifespan (creates tables, seeds admin)
        yield c
