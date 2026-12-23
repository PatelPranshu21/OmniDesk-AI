import pytest

from app.middleware.security import auth_rate_limiter


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    auth_rate_limiter._hits.clear()
