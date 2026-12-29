import os

import pytest

# Playwright's sync API runs an event loop, which Django mistakes for async code.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")


@pytest.fixture
def new_phone(new_context, live_server):
    """Open the app in a separate phone-sized browser session."""

    def open_page():
        context = new_context(base_url=live_server.url, viewport={"width": 390, "height": 844})
        context.set_default_timeout(10_000)
        return context.new_page()

    return open_page
