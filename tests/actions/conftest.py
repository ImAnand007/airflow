import pytest

from runtime import capabilities


@pytest.fixture(autouse=True)
def clean_learned_capabilities():
    """Each test starts with nothing learned about an app and leaves nothing behind."""
    capabilities.forget_failures()
    yield
    capabilities.forget_failures()
